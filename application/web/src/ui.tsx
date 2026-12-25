// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useId, useState } from "react";

import type { Counts, Level, Status } from "./client";
import { LEVELS } from "./levels";
import { errorText, t } from "./texts";

export function LevelBadge({ level }: { level: Level }) {
  return <span className={`level level-${level}`}>{t.level[level]}</span>;
}

/** How many vulnerabilities of each severity, the worst ones first. */
export function LevelCounts({ counts }: { counts: Counts }) {
  const shown = LEVELS.filter((level) => counts[level]);
  return (
    <ul className="counts">
      {shown.map((level) => (
        <li key={level} className={`level level-${level}`}>
          {counts[level]} {counts[level] === 1 ? t.level[level] : t.levels[level]}
        </li>
      ))}
    </ul>
  );
}

export function StatusTag({ status }: { status: Status }) {
  return <span className={`status status-${status}`}>{t.status[status]}</span>;
}

export function ErrorNote({ code, retry }: { code?: string; retry?: () => void }) {
  if (!code) {
    return null;
  }
  return (
    <div className="note note-error" role="alert">
      <p>{errorText(code)}</p>
      {retry && (
        <button type="button" onClick={retry}>
          {t.retry}
        </button>
      )}
    </div>
  );
}

/** What a screen shows until it has something to show. */
export function Pending({ code, retry }: { code?: string; retry: () => void }) {
  if (!code) {
    return <p role="status">{t.loading}…</p>;
  }
  return (
    <>
      <h1>{t.problem}</h1>
      <ErrorNote code={code} retry={retry} />
    </>
  );
}

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: (attributes: { id: string; "aria-describedby"?: string }) => ReactNode;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children({ id, "aria-describedby": hint ? `${id}-hint` : undefined })}
      {hint && (
        <p className="hint" id={`${id}-hint`}>
          {hint}
        </p>
      )}
    </div>
  );
}

/** A secret or a command, with a button to copy it. */
export function Copyable({ label, text, block }: { label: string; text: string; block?: boolean }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    navigator.clipboard?.writeText(text).then(
      () => setCopied(true),
      () => setCopied(false),
    );
  };
  return (
    <div className={block ? "copyable copyable-block" : "copyable"}>
      {block ? (
        <pre tabIndex={0} role="region" aria-label={label}>
          {text}
        </pre>
      ) : (
        <input
          readOnly
          value={text}
          aria-label={label}
          onFocus={(event) => event.target.select()}
        />
      )}
      <button type="button" onClick={copy}>
        <span aria-live="polite">{copied ? t.copied : t.copy}</span>
        <span className="hidden">: {label}</span>
      </button>
    </div>
  );
}

/** A button that explains what it is about to do, and asks again. */
export function Danger({
  label,
  question,
  action,
  busy,
}: {
  label: string;
  question: string;
  action: () => void;
  busy?: boolean;
}) {
  const [asked, setAsked] = useState(false);
  if (!asked) {
    return (
      <button type="button" className="danger" onClick={() => setAsked(true)}>
        {label}
      </button>
    );
  }
  return (
    <div className="note note-error" role="alertdialog" aria-label={label}>
      <p>{question}</p>
      <div className="actions">
        <button type="button" autoFocus onClick={() => setAsked(false)}>
          {t.cancel}
        </button>
        <button type="button" className="danger" disabled={busy} onClick={action}>
          {label}
        </button>
      </div>
    </div>
  );
}

/** The mark of an invented product. */
export function ExampleTag() {
  return <span className="example">{t.example}</span>;
}
