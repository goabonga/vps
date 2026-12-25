// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import { announce } from "./announce";
import type { Impact } from "./client";
import rgaa from "./rgaa.json";
import { hashOf } from "./route";
import type { Shared } from "./SitePage";
import { useAction } from "./hooks";
import { Field, Problem, Title } from "./ui";
import { IMPACTS } from "./who";

const EMPTY = { title: "", who: "", component: "", pages: "", criterion: "" };

export function FindingPage({ client, secret, reload }: Shared) {
  const [values, setValues] = useState(EMPTY);
  const [impact, setImpact] = useState<Impact>("serious");
  const { busy, error, run } = useAction();
  const bind = (id: keyof typeof EMPTY) => ({
    id,
    value: values[id],
    onChange: (event: { target: { value: string } }) =>
      setValues({ ...values, [id]: event.target.value }),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const pages = values.pages.split(/\n/).map((page) => page.trim());
      const { number } = await client.send<{ number: number }>("POST", "/faults", {
        ...values,
        impact,
        pages: pages.filter(Boolean),
      });
      reload();
      announce(`The finding F-${number} is added.`);
      window.location.hash = hashOf({ name: "fault", secret, number });
    });
  };
  return (
    <div className="page">
      <Title page="Add a finding">Add a finding</Title>
      <p>
        For what no tool sees: the reading order, a text alternative that means nothing, a path that
        the keyboard cannot follow. No report will be able to say that it is corrected: a person
        will have to check.
      </p>
      <form onSubmit={submit}>
        <Field id="title" label="What is wrong">
          <input {...bind("title")} required minLength={3} maxLength={200} autoComplete="off" />
        </Field>
        <Field
          id="who"
          label="Who cannot do what (optional)"
          help="For example: with the keyboard, nobody can close the window."
        >
          <textarea {...bind("who")} aria-describedby="who-help" rows={2} maxLength={500} />
        </Field>
        <Field id="pages" label="Pages" help="One address or path on each line, 20 at most.">
          <textarea {...bind("pages")} aria-describedby="pages-help" rows={3} required />
        </Field>
        <Field id="component" label="Component (optional)">
          <input {...bind("component")} maxLength={100} autoComplete="off" />
        </Field>
        <fieldset>
          <legend>Severity</legend>
          {(Object.keys(IMPACTS) as Impact[]).map((one) => (
            <label key={one} className="choice">
              <input
                type="radio"
                name="impact"
                checked={impact === one}
                onChange={() => setImpact(one)}
              />
              {IMPACTS[one]}
            </label>
          ))}
        </fieldset>
        <Field
          id="criterion"
          label="RGAA criterion (optional)"
          help="The RGAA is the French accessibility standard. The descriptions are ours, not the official text."
        >
          <select {...bind("criterion")} aria-describedby="criterion-help">
            <option value="">I do not know</option>
            {rgaa.themes.map((theme, index) => (
              <optgroup key={theme} label={`${index + 1}. ${theme}`}>
                {Object.entries(rgaa.criteria)
                  .filter(([number]) => number.startsWith(`${index + 1}.`))
                  .map(([number, words]) => (
                    <option key={number} value={number}>
                      {number} {words}
                    </option>
                  ))}
              </optgroup>
            ))}
          </select>
        </Field>
        <button type="submit" disabled={busy}>
          Add
        </button>
        <Problem>{error}</Problem>
      </form>
    </div>
  );
}
