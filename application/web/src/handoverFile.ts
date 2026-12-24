// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/**
 * The file that a volunteer gives to the next one. It is a page that any browser opens without
 * this service, and it also holds the data that this service takes back.
 */
import type { Entry, Handover, Log } from "./client";
import { day, euros, whole } from "./format";
import { DUE, GUARANTEE, GUARANTEE_IN_FRENCH, KIND, PART, startOf } from "./words";

const DATA = "main-courante";

const ESCAPED: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

/** Every value in the page goes through here: the texts were typed by somebody. */
function html(strings: TemplateStringsArray, ...values: (string | Safe | Safe[])[]): Safe {
  const text = (value: string | Safe | Safe[]): string =>
    Array.isArray(value)
      ? value.map(text).join("")
      : typeof value === "string"
        ? value.replace(/[&<>"']/g, (character) => ESCAPED[character]!)
        : value.html;
  // The indentation of this source would triple the size of a full building.
  const [first, ...others] = strings.map((one) => one.replace(/\n\s+/g, "\n"));
  return { html: others.reduce((all, one, index) => all + text(values[index]!) + one, first!) };
}

interface Safe {
  html: string;
}

const STYLE = `body{font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;
color:#16212b}table{border-collapse:collapse;width:100%;margin:.5rem 0 1.5rem}caption{text-align:left;
font-weight:600}th,td{border-bottom:1px solid #b9c3cb;padding:.3rem .5rem;text-align:left;
vertical-align:top}td.n{text-align:right;font-variant-numeric:tabular-nums}h2{margin-top:2.5rem}
@media print{body{margin:0}table{break-inside:avoid}}`;

const months = (count: number) => `${count} ${count === 1 ? "month" : "months"}`;

function details(entry: Entry): string {
  switch (entry.kind) {
    case "work":
      return [
        `Accepted on ${day(entry.received_on)}.`,
        ...entry.guarantees_until.map(
          (one) => `${GUARANTEE[one.guarantee]}: before ${day(one.until)}.`,
        ),
        entry.damage_insurance && `Insurance: ${entry.damage_insurance}.`,
      ]
        .filter(Boolean)
        .join(" ");
    case "contract":
      return [
        `Since ${day(entry.starts_on)}.`,
        entry.ends_on && `First end on ${day(entry.ends_on)}.`,
        entry.renewal
          ? `Renews itself for ${months(entry.renewal)}, notice of ${months(entry.notice)}.`
          : "",
        entry.reference && `Reference: ${entry.reference}.`,
      ]
        .filter(Boolean)
        .join(" ");
    case "check":
      return `Every ${months(entry.every)}. Done: ${entry.done_on.map(day).join(", ") || "none noted"}.`;
    case "event":
      return `On ${day(entry.happened_on)}.`;
  }
}

export function buildFile(file: Handover, log: Log): string {
  const titles = new Map(log.entries.map((entry) => [entry.id, entry.title]));
  const entries = [...log.entries].sort((a, b) => startOf(a).localeCompare(startOf(b)));
  // Inside of a script, only "<" could end it.
  const data = JSON.stringify(file).replace(/</g, "\\u003c");
  return html`<!doctype html>
    <html lang="en">
      <head>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <meta
          http-equiv="Content-Security-Policy"
          content="default-src 'none'; style-src 'unsafe-inline'"
        />
        <title>Handover, ${file.name}</title>
        <style>
          ${{ html: STYLE }}
        </style>
      </head>
      <body>
        <main>
          <h1>${file.name}</h1>
          <p>
            Handover of ${day(file.exported_on)}, made with Main courante. This file can be read
            alone, in any browser. The service can also take it back, under “Take over from a
            predecessor”. It does not hold the papers, but tells where they are.
          </p>
          <h2>What falls due</h2>
          <table>
            <thead>
              <tr>
                <th>When</th>
                <th>What</th>
              </tr>
            </thead>
            <tbody>
              ${log.due.map(
                (item) =>
                  html`<tr>
                    <td>${item.on ? day(item.on) : "No trace"}</td>
                    <td>${DUE[item.what]}: ${titles.get(item.entry) ?? ""}</td>
                  </tr> `,
              )}
            </tbody>
          </table>
          <h2>The log</h2>
          <p>
            In the French law, the guarantees are called
            ${Object.values(GUARANTEE_IN_FRENCH).map(
              (name, index) => html`${index ? ", " : ""}<i lang="fr">${name}</i>`,
            )}.
          </p>
          <table>
            <thead>
              <tr>
                <th>What</th>
                <th>Where</th>
                <th>Dates</th>
                <th>Paper and note</th>
              </tr>
            </thead>
            <tbody>
              ${entries.map(
                (entry) =>
                  html`<tr>
                    <td>
                      <b>${entry.title}</b
                      ><br />${[KIND[entry.kind], entry.company].filter(Boolean).join(", ")}
                    </td>
                    <td>${PART[entry.part]}</td>
                    <td>${details(entry)}</td>
                    <td>${[entry.paper, entry.note].filter(Boolean).join(". ")}</td>
                  </tr> `,
              )}
            </tbody>
          </table>
          <h2>The lots and their shares</h2>
          <table>
            <thead>
              <tr>
                <th>Lot</th>
                ${file.shares.keys.map((key) => html`<th>${key.name}</th>`)}
              </tr>
            </thead>
            <tbody>
              ${file.shares.lots.map(
                (lot, index) =>
                  html`<tr>
                    <td>${lot.name}</td>
                    ${file.shares.keys.map((key) => html`<td class="n">${whole(key.shares[index] ?? 0)}</td>`)}
                  </tr> `,
              )}
              <tr>
                <td><b>Total of the co-ownership rules</b></td>
                ${file.shares.keys.map((key) => html`<td class="n"><b>${whole(key.total)}</b></td>`)}
              </tr>
            </tbody>
          </table>
          <h2>The expenses and how they are shared</h2>
          <p>
            Each lot owes the amount multiplied by its shares and divided by their total. Only the
            whole cents are kept; the missing ones go one by one to the largest remainders, and
            between equal remainders to the first of the list.
          </p>
          ${file.expenses.map(
            (expense) =>
              html`<table>
                <caption>
                  ${day(expense.spent_on)}, ${expense.label}: ${euros(expense.cents)} by
                  “${expense.key_name}”${expense.paper ? `, paper: ${expense.paper}` : ""}
                </caption>
                <tbody>
                  ${expense.parts.map(
                    (part) =>
                      html`<tr>
                        <td>${part.name}</td>
                        <td class="n">${whole(part.share)} shares</td>
                        <td class="n">${euros(part.cents)}</td>
                      </tr>`,
                  )}
                </tbody>
              </table> `,
          )}
          <script type="application/json" id="${DATA}">
            ${{ html: data }}
          </script>
        </main>
      </body>
    </html> `.html;
}

/** The data of a file, as text, and nothing when it has none. Nothing of the file runs. */
export function readFile(text: string): string {
  const inside = text.trimStart().startsWith("{")
    ? text
    : new DOMParser().parseFromString(text, "text/html").getElementById(DATA)?.textContent;
  try {
    const value = JSON.parse(inside ?? "") as { format?: unknown } | null;
    return value?.format === DATA ? inside! : "";
  } catch {
    return "";
  }
}

export function fileName(file: Handover): string {
  const name = file.name
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
  return `handover-${name || "building"}-${file.exported_on}.html`;
}
