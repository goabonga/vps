// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useId, useState } from "react";

import type { Client, Decision, VersionSummary } from "./client";
import { t } from "./texts";
import { ErrorNote, Field } from "./ui";
import { useAction } from "./useData";

const CHOICES: Decision["status"][] = ["investigating", "affected", "not_affected", "fixed"];

/** Writes one more decision in the log, for some vulnerabilities and some versions. */
export function DecisionForm({
  client,
  vulnerabilities,
  version,
  versions,
  done,
  cancel,
}: {
  client: Client;
  vulnerabilities: string[];
  version: string;
  versions: VersionSummary[];
  done: (count: number) => void;
  cancel: () => void;
}) {
  const group = useId();
  const { busy, error, run } = useAction();
  const [status, setStatus] = useState<Decision["status"]>("investigating");
  const [justification, setJustification] = useState("code_not_reachable");
  const [detail, setDetail] = useState("");
  const [fixedIn, setFixedIn] = useState("");
  const [author, setAuthor] = useState("");
  const [chosen, setChosen] = useState([version]);

  return (
    <form
      className="decision"
      onSubmit={(event) => {
        event.preventDefault();
        run(async () => {
          const { decisions } = await client.decide({
            versions: chosen,
            vulnerabilities,
            status,
            justification: status === "not_affected" ? justification : "",
            detail,
            fixed_in: status === "fixed" ? fixedIn : "",
            author,
          });
          done(decisions);
        });
      }}
    >
      <fieldset>
        <legend>{t.decide}</legend>
        {CHOICES.map((choice, index) => (
          <label key={choice} className="choice">
            <input
              type="radio"
              name={`${group}-status`}
              autoFocus={index === 0}
              checked={status === choice}
              onChange={() => setStatus(choice)}
            />
            {t.statusChoice[choice]}
          </label>
        ))}
      </fieldset>
      {status === "not_affected" && (
        <Field label={t.justification}>
          {(attributes) => (
            <select
              {...attributes}
              value={justification}
              onChange={(event) => setJustification(event.target.value)}
            >
              {Object.entries(t.justifications).map(([value, text]) => (
                <option key={value} value={value}>
                  {text}
                </option>
              ))}
            </select>
          )}
        </Field>
      )}
      {status === "fixed" && (
        <Field label={t.fixedInLabel}>
          {(attributes) => (
            <input
              {...attributes}
              required
              maxLength={64}
              className="mono short"
              value={fixedIn}
              onChange={(event) => setFixedIn(event.target.value)}
            />
          )}
        </Field>
      )}
      <Field label={t.detail} hint={t.detailHint}>
        {(attributes) => (
          <textarea
            {...attributes}
            rows={3}
            maxLength={1000}
            required={status === "not_affected"}
            value={detail}
            onChange={(event) => setDetail(event.target.value)}
          />
        )}
      </Field>
      <Field label={t.author} hint={t.authorHint}>
        {(attributes) => (
          <input
            {...attributes}
            maxLength={60}
            autoComplete="off"
            value={author}
            onChange={(event) => setAuthor(event.target.value)}
          />
        )}
      </Field>
      {versions.length > 1 && (
        <fieldset>
          <legend>{t.alsoFor}</legend>
          <div className="inline">
            {versions.map((one) => (
              <label key={one.id} className="choice mono">
                <input
                  type="checkbox"
                  checked={chosen.includes(one.id)}
                  onChange={(event) =>
                    setChosen((before) =>
                      event.target.checked
                        ? [...before, one.id]
                        : before.filter((item) => item !== one.id),
                    )
                  }
                />
                {one.name}
              </label>
            ))}
          </div>
          <p className="hint">{t.alsoForHint}</p>
        </fieldset>
      )}
      <ErrorNote code={error} />
      <div className="actions">
        <button type="submit" className="primary" disabled={busy || chosen.length === 0}>
          {t.record}
        </button>
        <button type="button" onClick={cancel}>
          {t.cancel}
        </button>
      </div>
    </form>
  );
}
