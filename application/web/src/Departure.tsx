// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

// The Compose file, then what was read in it. Nothing is sent before the last button.

import { type ChangeEvent, type FormEvent, useId, useState } from "react";

import { ComposeError, type Found, isVersion, type Reading, readCompose, toSend } from "./compose";
import { EXAMPLE } from "./example";
import { texts } from "./texts";
import type { Known } from "./types";

interface DepartureProps {
  catalogue: Known[];
  text: string;
  onText: (text: string) => void;
  onRead: (reading: Reading) => void;
}

export function Departure({ catalogue, text, onText, onRead }: DepartureProps) {
  const [error, setError] = useState<ComposeError | null>(null);
  const id = useId();

  const read = (content: string) => {
    try {
      const reading = readCompose(content, catalogue);
      setError(null);
      onRead(reading);
    } catch (caught) {
      if (!(caught instanceof ComposeError)) {
        throw caught;
      }
      setError(caught);
    }
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    read(text);
  };
  const open = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    // The same file may be chosen again after a change.
    event.target.value = "";
    if (file && file.size > 1_000_000) {
      setError(new ComposeError("too-large"));
    } else if (file) {
      const content = await file.text();
      onText(content);
      read(content);
    }
  };

  return (
    <form className="departure" onSubmit={submit}>
      <label htmlFor={`${id}-text`}>
        {texts.departure} <span className="small">{texts.departureHint}</span>
      </label>
      <textarea
        id={`${id}-text`}
        value={text}
        onChange={(event) => onText(event.target.value)}
        placeholder={texts.placeholder}
        rows={10}
        spellCheck={false}
        autoComplete="off"
        autoCapitalize="off"
        aria-invalid={error !== null}
        aria-describedby={`${id}-privacy${error ? ` ${id}-error` : ""}`}
      />
      {error && (
        <p id={`${id}-error`} className="alert" role="alert">
          {texts.problems[error.problem]}
          {error.line !== undefined && ` ${texts.line(error.line)}`}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="main" disabled={text.trim() === ""}>
          {texts.read}
        </button>
        <label className="button">
          <input type="file" accept=".yml,.yaml" onChange={(event) => void open(event)} />
          {texts.openFile}
        </label>
        <button
          type="button"
          onClick={() => {
            onText(EXAMPLE);
            read(EXAMPLE);
          }}
        >
          {texts.example}
        </button>
      </div>
      <p id={`${id}-privacy`} className="privacy">
        <strong>{texts.privacyTitle}</strong> {texts.privacy}
      </p>
    </form>
  );
}

interface ManifestProps {
  reading: Reading;
  example: boolean;
  busy: boolean;
  onChange: (found: Found[]) => void;
  onTrace: () => void;
  onBack: () => void;
}

export function Manifest(props: ManifestProps) {
  const { reading, example, busy, onChange, onTrace, onBack } = props;
  const { found, ignored } = reading;
  const wrong = (service: Found) =>
    service.version !== "" && !isVersion(service.version, service.known);
  const change = (index: number, values: Partial<Found>) =>
    onChange(found.map((service, at) => (at === index ? { ...service, ...values } : service)));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onTrace();
  };

  return (
    <form className="manifest" onSubmit={submit}>
      {example && <p className="note">{texts.exampleNote}</p>}
      {found.length === 0 ? (
        <>
          <h2>{texts.nothingRecognised}</h2>
          <p>{texts.nothingRecognisedHint}</p>
        </>
      ) : (
        <>
          <h2>{texts.recognised}</h2>
          <ul className="cargo">
            {found.map((service, index) => (
              <Row
                key={index}
                service={service}
                wrong={wrong(service)}
                onChange={(values) => change(index, values)}
              />
            ))}
          </ul>
        </>
      )}
      {ignored.length > 0 && (
        <details>
          <summary>{texts.ignored(ignored.length)}</summary>
          <p>{texts.ignoredHint}</p>
          <ul>
            {ignored.map(({ service, image }) => (
              <li key={service}>
                {service} <code>{image ?? texts.noImage}</code>
              </li>
            ))}
          </ul>
        </details>
      )}
      {found.length > 0 && (
        <details className="sent">
          <summary>{texts.sent}</summary>
          <pre tabIndex={0} data-testid="sent">
            {JSON.stringify({ services: toSend(found) }, null, 2)}
          </pre>
        </details>
      )}
      <div className="actions">
        {found.length > 0 && (
          <button type="submit" className="main" disabled={busy || found.some(wrong)}>
            {busy ? texts.tracing : texts.trace}
          </button>
        )}
        <button type="button" onClick={onBack}>
          {texts.back}
        </button>
      </div>
    </form>
  );
}

interface RowProps {
  service: Found;
  wrong: boolean;
  onChange: (values: Partial<Found>) => void;
}

function Row({ service, wrong, onChange }: RowProps) {
  const id = useId();
  const { known, read, assumed, version, target, written } = service;
  const example = read ?? known.versions.at(-2) ?? "1.2.3";
  const goals = [...known.versions].reverse();
  return (
    <li>
      <div>
        <strong>{known.name}</strong>
        <code>{written}</code>
      </div>
      {read === null || assumed ? (
        <div>
          <label htmlFor={`${id}-version`}>{texts.runs}</label>
          <input
            id={`${id}-version`}
            value={version}
            onChange={(event) => onChange({ version: event.target.value.trim() })}
            inputMode="decimal"
            autoComplete="off"
            placeholder={example}
            aria-invalid={wrong}
            aria-describedby={`${id}-hint`}
          />
          <p id={`${id}-hint`} className={wrong ? "small wrong" : "small"}>
            {wrong
              ? texts.runsWrong(example)
              : read === null
                ? texts.runsHint(written.split(":").at(-1) ?? "")
                : texts.runsAssumed(read)}
          </p>
        </div>
      ) : (
        <div>
          <span className="label">{texts.runs}</span>
          <span className="versions">{read}</span>
        </div>
      )}
      {known.covered ? (
        <div>
          <label htmlFor={`${id}-target`}>{texts.goal}</label>
          <select
            id={`${id}-target`}
            value={target}
            onChange={(event) => onChange({ target: event.target.value })}
          >
            <option value="">
              {known.role === "database" ? texts.goalDatabase : texts.goalNewest}
            </option>
            {goals.map((goal) => (
              <option key={goal}>{goal}</option>
            ))}
          </select>
        </div>
      ) : (
        <div>
          <span className="label">{texts.goal}</span>
          <span>{texts.statuses["not-covered"]}</span>
        </div>
      )}
    </li>
  );
}
