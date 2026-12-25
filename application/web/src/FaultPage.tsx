// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import { announce } from "./announce";
import type { FaultDetail, NoteKind } from "./client";
import { criterion } from "./export";
import type { Shared } from "./SitePage";
import { count, day } from "./stitches";
import { Legend, Thread } from "./Thread";
import { useAction, useData } from "./hooks";
import { FaultTitle, Field, Link, Problem, Title, Waiting } from "./ui";
import { IMPACTS, PROOFS, REASONS, wordsOf } from "./who";

const KINDS: Record<NoteKind, string> = {
  comment: "Comment",
  claimed: "Said to be corrected",
  verified: "Checked by a person: corrected",
  still: "Seen by a person: still there",
  confirmed: "Confirmed as a fault",
  dismissed: "Set aside",
  reopened: "Taken up again",
};

const STATES: Record<FaultDetail["state"], string> = {
  open: "To correct",
  returned: "Back again after a correction",
  claimed: "Said to be corrected: the next report will tell",
  doubt: "The tool could not judge: a person has to look",
  fixed: "Corrected",
  dismissed: "Set aside",
};

/** What can be said of a fault, where it stands. */
function choices(fault: FaultDetail): [NoteKind, string][] {
  const comment: [NoteKind, string] = ["comment", "Only a comment"];
  const dismiss: [NoteKind, string] = ["dismissed", "It is not a fault, and here is why"];
  const verified: [NoteKind, string] = ["verified", "I checked it myself: it is corrected"];
  switch (fault.state) {
    case "dismissed":
      return [["reopened", "It has to be corrected after all"], comment];
    case "fixed":
      return [["still", "I looked at it myself: it is still there"], comment];
    case "doubt":
      return [["confirmed", "I looked: it is a fault"], dismiss, comment];
    case "claimed":
      return [verified, ["still", "It is still there after all"], dismiss, comment];
    default:
      return [["claimed", "I corrected it, to be checked"], verified, dismiss, comment];
  }
}

const NEEDS_TEXT: NoteKind[] = ["comment", "verified", "dismissed"];

function NoteForm({
  fault,
  done,
  client,
}: { fault: FaultDetail; done: () => void } & Pick<Shared, "client">) {
  const all = choices(fault);
  const [kind, setKind] = useState<NoteKind>(all[0]![0]);
  const [text, setText] = useState("");
  const [author, setAuthor] = useState("");
  const { busy, error, run } = useAction();
  const needed = NEEDS_TEXT.includes(kind);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      await client.send("POST", `/faults/${fault.number}/notes`, { kind, text, author });
      setText("");
      done();
      announce(`Noted: ${KINDS[kind]}.`);
    });
  };
  return (
    <form onSubmit={submit}>
      <fieldset>
        <legend>What do you want to say?</legend>
        {all.map(([value, words]) => (
          <label key={value} className="choice">
            <input
              type="radio"
              name="kind"
              value={value}
              checked={kind === value}
              onChange={() => setKind(value)}
            />
            {words}
          </label>
        ))}
      </fieldset>
      <Field
        id="text"
        label={needed ? "Explanation (required)" : "Explanation (optional)"}
        help="Whoever reads this in six months must understand: what you did, with which tool."
      >
        <textarea
          id="text"
          aria-describedby="text-help"
          rows={3}
          maxLength={500}
          required={needed}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
      </Field>
      <Field id="author" label="Your first name or initials (optional)">
        <input
          id="author"
          maxLength={60}
          value={author}
          autoComplete="off"
          onChange={(event) => setAuthor(event.target.value)}
        />
      </Field>
      <button type="submit" disabled={busy}>
        Save the note
      </button>
      <Problem>{error}</Problem>
    </form>
  );
}

function Pages({ fault }: { fault: FaultDetail }) {
  return (
    <ul className="pages">
      {fault.pages.map((page) => (
        <li key={page.path}>
          <h3>
            <span translate="no">{page.path}</span>
          </h3>
          <p>
            {page.proof
              ? `Corrected. ${PROOFS[page.proof]}`
              : fault.rule
                ? `${count(page.count, "occurrence")} in report ${page.report}.`
                : "Found on this page."}
          </p>
          {page.selector !== undefined && (
            <details>
              <summary>
                {page.proof ? "What was refused" : "One of the occurrences"}
                <span className="unseen"> on {page.path}</span>
              </summary>
              {/* Long lines scroll: they can be reached with the keyboard. */}
              <pre
                tabIndex={0}
                role="group"
                aria-label={`Extract of the code, ${page.path}`}
                translate="no"
              >
                {page.snippet || "(no extract)"}
              </pre>
              <p className="selector">
                Selector: <code translate="no">{page.selector || "none"}</code>
              </p>
            </details>
          )}
        </li>
      ))}
    </ul>
  );
}

function Looks({ fault, client, secret, owner, reload }: { fault: FaultDetail } & Shared) {
  const { busy, error, run } = useAction();
  const apart = (mark: number) =>
    run(async () => {
      const { number } = await client.send<{ number: number }>(
        "POST",
        `/faults/${fault.number}/apart`,
        { mark },
      );
      reload();
      announce(`It is now fault F-${number}.`);
      window.location.hash = `#${secret}/fault/${number}`;
    });
  return (
    <section aria-labelledby="looks">
      <h2 id="looks">How it was recognised</h2>
      <ol className="looks">
        {fault.marks.map((mark, index) => (
          <li key={mark.id}>
            <p>
              Report {mark.report}: <code translate="no">{mark.component}</code>.{" "}
              {mark.how === "new" && "First seen."}
              {mark.how === "person" && "A person said that it was the same."}
              {mark.how === "alike" && (
                <>
                  The code changed, and it was recognised by{" "}
                  {mark.reasons.map((reason) => REASONS[reason] ?? reason).join(", ")} ({mark.score}
                  % alike).
                </>
              )}
            </p>
            {owner && index > 0 && (
              <button
                type="button"
                className="quiet"
                disabled={busy}
                onClick={() => void apart(mark.id)}
              >
                It is not the same: take it apart
                <span className="unseen"> ({mark.component})</span>
              </button>
            )}
          </li>
        ))}
      </ol>
      <Problem>{error}</Problem>
    </section>
  );
}

export function FaultPage(shared: Shared & { number: number }) {
  const { site, client, secret, owner, reload, number } = shared;
  const loaded = useData<FaultDetail>(client, `/faults/${number}`);
  return (
    <Waiting loaded={loaded}>
      {(fault) => {
        const words = wordsOf(fault);
        return (
          <div className="page">
            <p>
              <Link to={{ name: "site", secret }}>All the faults</Link>
            </p>
            <Title page={`F-${fault.number}, ${words.title}`}>
              <FaultTitle fault={fault} />{" "}
              <span className="where">
                <span className="unseen">in </span>
                <code translate="no">{fault.component || "page"}</code>
              </span>
            </Title>
            {words.who && <p className="lead">{words.who}</p>}
            <p className="state">
              <b>{STATES[fault.state]}</b>
              {fault.state === "fixed" && fault.fixed_at && ` on ${day(fault.fixed_at)}`}.{" "}
              {fault.proof && PROOFS[fault.proof]}
              {fault.contradicted &&
                fault.state !== "fixed" &&
                " It had been said to be corrected, but it was seen again since."}
            </p>
            {fault.rule && (
              <>
                <Thread thread={fault.thread} reports={site.reports} />
                <Legend />
              </>
            )}
            <dl className="card">
              <div>
                <dt>Number</dt>
                <dd>F-{fault.number}</dd>
              </div>
              {fault.impact && (
                <div>
                  <dt>Severity{fault.rule ? ", as the tool says" : ""}</dt>
                  <dd>{IMPACTS[fault.impact]}</dd>
                </div>
              )}
              {fault.rule && (
                <div>
                  <dt>Rule</dt>
                  <dd>
                    <code translate="no">{fault.rule}</code>
                  </dd>
                </div>
              )}
              {fault.wcag.length > 0 && (
                <div>
                  <dt>
                    <abbr title="Web Content Accessibility Guidelines">WCAG</abbr> criterion
                  </dt>
                  <dd>{fault.wcag.join(", ")}</dd>
                </div>
              )}
              {fault.rgaa.map((one) => (
                <div key={one}>
                  <dt>RGAA criterion {one}, in our words</dt>
                  <dd>{criterion(one)}</dd>
                </div>
              ))}
            </dl>
            <section aria-labelledby="pages">
              <h2 id="pages">Where it is</h2>
              <Pages fault={fault} />
            </section>
            {fault.marks.length > 1 && <Looks {...shared} fault={fault} />}
            <section aria-labelledby="notes">
              <h2 id="notes">What was said</h2>
              {fault.notes.length > 0 ? (
                <ol className="notes">
                  {fault.notes.map((note, index) => (
                    <li key={index}>
                      <p>
                        <b>{KINDS[note.kind]}</b>, {day(note.at)}
                        {note.author && <>, by {note.author}</>}
                      </p>
                      {note.text && <p>{note.text}</p>}
                    </li>
                  ))}
                </ol>
              ) : (
                <p>Nothing yet.</p>
              )}
            </section>
            {owner && (
              <section aria-labelledby="say">
                <h2 id="say">Say where it stands</h2>
                <NoteForm
                  // The choices are not the same ones once its state has changed.
                  key={fault.state}
                  fault={fault}
                  client={client}
                  done={() => {
                    loaded.reload();
                    reload();
                  }}
                />
              </section>
            )}
          </div>
        );
      }}
    </Waiting>
  );
}
