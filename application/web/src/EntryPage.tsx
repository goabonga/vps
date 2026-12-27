// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import type { Client, Entry, Guarantee, NewEntry, Part } from "./client";
import { PARTS } from "./client";
import { day, today } from "./format";
import { link } from "./route";
import { Confirm, Field, Problem } from "./ui";
import { useAction } from "./useData";
import { GUARANTEE, GUARANTEE_IN_FRENCH, KIND, PART } from "./words";

/** Everything that the form may hold, whatever the kind. */
const EMPTY = {
  kind: "work" as NewEntry["kind"],
  part: "roof" as Part,
  title: "",
  company: "",
  paper: "",
  note: "",
  received_on: "",
  guarantees: ["completion", "equipment", "ten_year"] as Guarantee[],
  damage_insurance: "",
  reference: "",
  starts_on: "",
  ends_on: "",
  renewal: "0",
  notice: "0",
  every: "12",
  done_on: [] as string[],
  happened_on: "",
};
type Values = typeof EMPTY;

/** Checks whose rhythm an official page gives. */
const CHECKS = [
  {
    part: "lift" as Part,
    title: "Technical inspection of the lift",
    every: "60",
    label: "Lift, technical inspection every 5 years",
    source: "https://www.service-public.gouv.fr/particuliers/vosdroits/F10538",
  },
  {
    part: "doors" as Part,
    title: "Visit of the garage door",
    every: "6",
    label: "Automatic garage door, two visits a year",
    source: "https://www.inc-conso.fr/sites/default/files/conseil_615_t5-portes_auto_garage.pdf",
  },
];

function valuesOf(entry?: Entry): Values {
  if (!entry) {
    return EMPTY;
  }
  const values = { ...EMPTY, ...entry } as unknown as Values;
  if (entry.kind === "contract") {
    values.ends_on = entry.ends_on ?? "";
    values.renewal = String(entry.renewal);
    values.notice = String(entry.notice);
  }
  if (entry.kind === "check") {
    values.every = String(entry.every);
  }
  return values;
}

function entryOf(values: Values): NewEntry {
  const { part, title, company, paper, note } = values;
  const line = { part, title, company, paper, note };
  switch (values.kind) {
    case "work": {
      const { received_on, guarantees, damage_insurance } = values;
      return { kind: "work", ...line, received_on, guarantees, damage_insurance };
    }
    case "contract":
      return {
        kind: "contract",
        ...line,
        reference: values.reference,
        starts_on: values.starts_on,
        ends_on: values.ends_on || null,
        renewal: values.ends_on ? Number(values.renewal) : 0,
        notice: values.ends_on ? Number(values.notice) : 0,
      };
    case "check":
      return { kind: "check", ...line, every: Number(values.every), done_on: values.done_on };
    case "event":
      return { kind: "event", ...line, happened_on: values.happened_on };
  }
}

export function EntryPage({
  client,
  secret,
  entry,
  editor,
  changed,
}: {
  client: Client;
  secret: string;
  entry?: Entry;
  editor: boolean;
  changed: () => void;
}) {
  const [values, setValues] = useState(() => valuesOf(entry));
  const [done, setDone] = useState("");
  const { busy, error, run } = useAction();
  const { kind } = values;
  const set = (some: Partial<Values>) => setValues((before) => ({ ...before, ...some }));
  const text = (name: keyof Values, max: number) => ({
    value: values[name] as string,
    maxLength: max,
    onChange: (event: { target: { value: string } }) => set({ [name]: event.target.value }),
  });
  const date = (name: keyof Values) => ({
    type: "date",
    min: "1900-01-01",
    max: "2100-12-31",
    value: values[name] as string,
    onChange: (event: { target: { value: string } }) => set({ [name]: event.target.value }),
  });
  const leave = () => {
    changed();
    window.location.hash = link(secret, "timeline");
  };
  const save = (event: FormEvent) => {
    event.preventDefault();
    run(async () => {
      const body = entryOf(done ? { ...values, done_on: [...values.done_on, done] } : values);
      await (entry ? client.changeEntry(entry.id, body) : client.addEntry(body));
      leave();
    });
  };

  return (
    <section className="sheet" aria-labelledby="entry">
      <h2 id="entry">{entry ? entry.title : "Write down a paper of the box"}</h2>
      <form onSubmit={save}>
        <fieldset className="plain" disabled={!editor}>
          <fieldset className="kinds">
            <legend>This is</legend>
            {(Object.keys(KIND) as NewEntry["kind"][]).map((one) => (
              <label key={one}>
                <input
                  type="radio"
                  name="kind"
                  checked={kind === one}
                  onChange={() => set({ kind: one })}
                />
                {KIND[one]}
              </label>
            ))}
          </fieldset>
          {kind === "check" && !entry && (
            <div className="presets">
              {CHECKS.map((check) => (
                <p key={check.title}>
                  <button
                    type="button"
                    onClick={() =>
                      set({ part: check.part, title: check.title, every: check.every })
                    }
                  >
                    {check.label}
                  </button>{" "}
                  <a href={check.source}>source</a>
                </p>
              ))}
            </div>
          )}
          <div className="fields">
            <Field label="What" wide>
              {(props) => <input {...props} required {...text("title", 80)} />}
            </Field>
            <Field label="Where in the building">
              {(props) => (
                <select
                  {...props}
                  value={values.part}
                  onChange={(event) => set({ part: event.target.value as Part })}
                >
                  {PARTS.map((part) => (
                    <option key={part} value={part}>
                      {PART[part]}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            {kind !== "event" && (
              <Field label="Company">
                {(props) => <input {...props} {...text("company", 120)} />}
              </Field>
            )}

            {kind === "work" && (
              <>
                <Field
                  label="Acceptance of the works"
                  hint={
                    <>
                      The date of the signed report, in French{" "}
                      <i lang="fr">procès-verbal de réception</i>: the guarantees start on it.
                    </>
                  }
                >
                  {(props) => <input {...props} required {...date("received_on")} />}
                </Field>
                <Field
                  label="Damage insurance"
                  hint={
                    <>
                      The reference of the <i lang="fr">assurance dommages-ouvrage</i>, if there is
                      one.
                    </>
                  }
                >
                  {(props) => <input {...props} {...text("damage_insurance", 120)} />}
                </Field>
                <fieldset className="wide">
                  <legend>Guarantees to follow</legend>
                  {(Object.keys(GUARANTEE) as Guarantee[]).map((one) => (
                    <label key={one}>
                      <input
                        type="checkbox"
                        checked={values.guarantees.includes(one)}
                        onChange={(event) =>
                          set({
                            guarantees: event.target.checked
                              ? [...values.guarantees, one]
                              : values.guarantees.filter((other) => other !== one),
                          })
                        }
                      />
                      {GUARANTEE[one]}, <i lang="fr">{GUARANTEE_IN_FRENCH[one]}</i>
                    </label>
                  ))}
                  <small className="hint">
                    Simple maintenance does not always open these guarantees: untick what does not
                    apply.
                  </small>
                </fieldset>
              </>
            )}

            {kind === "contract" && (
              <>
                <Field label="Reference">
                  {(props) => <input {...props} {...text("reference", 120)} />}
                </Field>
                <Field label="Starts on">
                  {(props) => <input {...props} required {...date("starts_on")} />}
                </Field>
                <Field label="First end" hint="Empty if the contract has no end.">
                  {(props) => <input {...props} {...date("ends_on")} min={values.starts_on} />}
                </Field>
                {values.ends_on && (
                  <>
                    <Field
                      label="Then renews itself for"
                      hint="In months. 0 if it stops by itself."
                    >
                      {(props) => (
                        <input
                          {...props}
                          type="number"
                          min={0}
                          max={120}
                          required
                          {...text("renewal", 3)}
                        />
                      )}
                    </Field>
                    <Field label="Notice to leave it" hint="In months.">
                      {(props) => (
                        <input
                          {...props}
                          type="number"
                          min={0}
                          max={24}
                          required
                          {...text("notice", 2)}
                        />
                      )}
                    </Field>
                  </>
                )}
              </>
            )}

            {kind === "check" && (
              <>
                <Field label="Comes back every" hint="In months.">
                  {(props) => (
                    <input
                      {...props}
                      type="number"
                      min={1}
                      max={240}
                      required
                      {...text("every", 3)}
                    />
                  )}
                </Field>
                <Field label="Done on" hint="Adds a visit. Empty if none is known.">
                  {(props) => (
                    <input
                      {...props}
                      type="date"
                      min="1900-01-01"
                      max={today()}
                      value={done}
                      onChange={(event) => setDone(event.target.value)}
                    />
                  )}
                </Field>
                {values.done_on.length > 0 && (
                  <div className="field wide">
                    <span className="label">Visits noted</span>
                    <ul className="chips">
                      {values.done_on.map((one) => (
                        <li key={one}>
                          {day(one)}{" "}
                          <button
                            type="button"
                            aria-label={`Remove ${day(one)}`}
                            onClick={() =>
                              set({ done_on: values.done_on.filter((other) => other !== one) })
                            }
                          >
                            ×
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}

            {kind === "event" && (
              <Field label="On">
                {(props) => <input {...props} required {...date("happened_on")} />}
              </Field>
            )}

            <Field label="Where the paper is" hint="Box, folder, email: to find it again.">
              {(props) => <input {...props} {...text("paper", 120)} />}
            </Field>
            <Field label="Note" wide>
              {(props) => <textarea {...props} rows={3} {...text("note", 500)} />}
            </Field>
          </div>
        </fieldset>
        <Problem code={error} />
        {editor && (
          <p className="actions">
            <button type="submit" className="primary" disabled={busy}>
              Save
            </button>
            <a href={link(secret, "timeline")}>Back to the timeline</a>
          </p>
        )}
      </form>
      {editor && entry && (
        <Confirm
          label="Delete"
          question="Delete this line of the log?"
          busy={busy}
          onConfirm={() =>
            run(async () => {
              await client.deleteEntry(entry.id);
              leave();
            })
          }
        />
      )}
    </section>
  );
}
