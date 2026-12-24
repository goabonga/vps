// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useMemo, useState } from "react";

import { FAMILIES, describe, familyOf, kindsOf, nameOf } from "./allergens";
import { ApiError, openKitchen } from "./client";
import { currentSecret } from "./memory";
import { messageOf } from "./messages";
import { absolute, kitchenPath, publicPath } from "./route";
import { bySection } from "./sections";
import { formatDate, t } from "./texts";
import type { Menu, Sheet, SheetDish } from "./types";
import { CopyButton, Problem, QrCode, Waiting } from "./ui";

/** A published version, as a table or as labels. What was not published cannot be printed.
 *
 * The secret of the kitchen comes from the memory of the tab, not from the address: a browser
 * prints the address on the paper that goes on the wall. */
export function PrintView({
  apiUrl,
  menu: id,
  number,
}: {
  apiUrl: string;
  menu: string;
  number: number;
}) {
  const [secret] = useState(currentSecret);
  const [labels, setLabels] = useState(false);
  const [sheet, setSheet] = useState<{ sheet: Sheet; menu?: Menu; example: boolean }>();
  const [error, setError] = useState<unknown>(secret ? undefined : () => new ApiError("no_secret"));

  useEffect(() => {
    if (!secret) return;
    let left = false;
    const api = openKitchen(apiUrl, secret);
    Promise.all([api.sheet(id, number), api.read()])
      .then(([sheet, whole]) => {
        if (left) return;
        const menu = whole.menus.find((candidate) => candidate.id === id);
        setSheet({ sheet, menu, example: whole.kitchen.example });
      })
      .catch((problem: unknown) => {
        if (!left) setError(problem);
      });
    return () => {
      left = true;
    };
  }, [apiUrl, secret, id, number]);

  const text = useMemo(
    () => (sheet?.sheet.content.dishes ?? []).map((dish) => lineOf(dish)).join("\n"),
    [sheet],
  );

  if (error !== undefined) {
    return (
      <main className="print-tools">
        <Problem>{messageOf(error)}</Problem>
        <a className="button" href="#/">
          {t.home}
        </a>
      </main>
    );
  }
  if (!sheet) {
    return (
      <main className="print-tools">
        <Waiting />
      </main>
    );
  }
  const { menu, example } = sheet;
  const late = !sheet.sheet.replaced_at && menu && !menu.current;
  return (
    <main className={labels ? "print portrait" : "print landscape"}>
      <div className="print-tools">
        <p className="buttons">
          <a className="button" href={kitchenPath(secret, "menu", id)}>
            {t.back}
          </a>
          <button type="button" aria-pressed={!labels} onClick={() => setLabels(false)}>
            {t.table}
          </button>
          <button type="button" aria-pressed={labels} onClick={() => setLabels(true)}>
            {t.labels}
          </button>
          <button type="button" className="strong" onClick={() => window.print()}>
            {t.print}
          </button>
          <CopyButton text={text}>{t.copyText}</CopyButton>
        </p>
        {labels && <h1>{t.labels}</h1>}
        <p className="soft">{t.printHelp}</p>
        {late && <Problem>{t.paperOutdated}</Problem>}
      </div>
      {labels ? (
        <Labels sheet={sheet.sheet} example={example} />
      ) : (
        <Table sheet={sheet.sheet} code={menu?.code} example={example} />
      )}
    </main>
  );
}

function lineOf(dish: SheetDish): string {
  const contains = describe(Object.keys(dish.contains));
  const maybe = describe(Object.keys(dish.traces));
  const parts = [contains, maybe && t.tracesOf(maybe).toLowerCase()].filter(Boolean);
  return parts.length ? `${dish.name} (${parts.join("; ")})` : dish.name;
}

function Table({ sheet, code, example }: { sheet: Sheet; code?: string; example: boolean }) {
  const { content } = sheet;
  return (
    <article className="paper table">
      <header>
        <div>
          <p className="name">{content.kitchen}</p>
          <h1>{t.sheetTitle}</h1>
          <p>
            {content.menu}
            {content.event_date && `, ${formatDate(content.event_date)}`}
          </p>
          <p>
            {t.version(sheet.number, formatDate(sheet.published_at))}
            {sheet.replaced_at && (
              <strong className="replaced">{t.replacedOn(formatDate(sheet.replaced_at))}</strong>
            )}
            {example && <strong className="replaced">{t.example}</strong>}
          </p>
        </div>
        {code && !sheet.replaced_at && (
          <figure>
            <QrCode text={absolute(publicPath(code))} label={t.qrLabel(content.menu)} />
            <figcaption>{t.scan}</figcaption>
          </figure>
        )}
      </header>
      <p className="legend">
        <span className="full" aria-hidden="true" /> {t.legendContains}{" "}
        <span className="half" aria-hidden="true" /> {t.legendTraces}
      </p>
      <div className="scroll" tabIndex={0} role="region" aria-label={t.sheetTitle}>
        <table>
          <thead>
            <tr>
              <th scope="col">{t.dish}</th>
              {FAMILIES.map(({ code }) => (
                <th key={code} scope="col">
                  {nameOf(code)}
                </th>
              ))}
            </tr>
          </thead>
          {bySection(content.dishes).map(([section, dishes]) => (
            <tbody key={section}>
              {section && (
                <tr className="section">
                  <th scope="rowgroup" colSpan={FAMILIES.length + 1}>
                    {section}
                  </th>
                </tr>
              )}
              {dishes.map((dish) => (
                <tr key={dish.id}>
                  <th scope="row">{dish.name}</th>
                  {FAMILIES.map(({ code }) => (
                    <Cell key={code} dish={dish} family={code} />
                  ))}
                </tr>
              ))}
            </tbody>
          ))}
        </table>
      </div>
      <p className="note">{t.sheetNote}</p>
    </article>
  );
}

/** A full mark for an ingredient, a hollow one for a trace, and the kinds in words. */
function Cell({ dish, family }: { dish: SheetDish; family: string }) {
  const contains = Object.keys(dish.contains).filter((code) => familyOf(code) === family);
  const traces = Object.keys(dish.traces).filter((code) => familyOf(code) === family);
  return (
    <td>
      {contains.length > 0 && (
        <>
          <span className="full" role="img" aria-label={t.legendContains} />
          <small>{kindsOf(contains, family).join(", ")}</small>
        </>
      )}
      {traces.length > 0 && (
        <>
          <span className="half" role="img" aria-label={t.legendTraces} />
          <small>{kindsOf(traces, family).join(", ")}</small>
        </>
      )}
    </td>
  );
}

function Labels({ sheet, example }: { sheet: Sheet; example: boolean }) {
  const { content } = sheet;
  return (
    <ul className="paper labels">
      {content.dishes.map((dish) => {
        const contains = Object.keys(dish.contains);
        const traces = Object.keys(dish.traces);
        return (
          <li key={dish.id}>
            <h2>{dish.name}</h2>
            <p className="held">
              {contains.length ? (
                <>
                  {t.contains} <strong>{describe(contains)}</strong>
                </>
              ) : (
                t.noAllergenLabel
              )}
            </p>
            {traces.length > 0 && <p>{t.tracesOf(describe(traces))}</p>}
            <footer>
              {content.kitchen}, {t.version(sheet.number, formatDate(sheet.published_at))}
              {example && `, ${t.example}`}
              {sheet.replaced_at && `, ${t.replacedOn(formatDate(sheet.replaced_at))}`}
            </footer>
          </li>
        );
      })}
    </ul>
  );
}
