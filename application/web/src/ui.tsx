// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useId, useState } from "react";

import { useAction } from "./useAction";

/** A sentence of the api, whose names of fields are between backquotes. */
export function Sentence({ text }: { text: string }) {
  return text.split("`").map((part, index) => (index % 2 ? <code key={index}>{part}</code> : part));
}

export function Problem({ children }: { children: ReactNode }) {
  return (
    <p className="problem" role="alert">
      {children}
    </p>
  );
}

export function NameForm({
  label,
  hint,
  action,
  onSubmit,
}: {
  label: string;
  hint?: string;
  action: string;
  onSubmit: (name: string) => Promise<void>;
}) {
  const id = useId();
  const [name, setName] = useState("");
  const { busy, error, run } = useAction();
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void run(() => onSubmit(name));
      }}
    >
      <label htmlFor={id}>{label}</label>
      {hint && (
        <p className="hint" id={`${id}-hint`}>
          {hint}
        </p>
      )}
      <div className="row">
        <input
          id={id}
          value={name}
          maxLength={80}
          required
          autoComplete="off"
          aria-describedby={hint ? `${id}-hint` : undefined}
          onChange={(event) => setName(event.target.value)}
        />
        <button disabled={busy}>{action}</button>
      </div>
      {error && <Problem>{error}</Problem>}
    </form>
  );
}

/** A file to choose or to drop. */
export function FileField({
  label,
  hint,
  accept,
  busy,
  busyText,
  onFile,
}: {
  label: string;
  hint: string;
  accept: string;
  busy: boolean;
  busyText: string;
  onFile: (file: File) => void;
}) {
  const id = useId();
  const [over, setOver] = useState(false);
  return (
    <div
      className={over ? "drop over" : "drop"}
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault();
        setOver(false);
        const file = event.dataTransfer.files[0];
        if (file && !busy) onFile(file);
      }}
    >
      <label htmlFor={id}>{label}</label>
      <p className="hint" id={`${id}-hint`}>
        {hint}
      </p>
      <input
        id={id}
        type="file"
        accept={accept}
        disabled={busy}
        aria-describedby={`${id}-hint`}
        onChange={(event) => {
          const file = event.target.files?.[0];
          // So that the same file can be chosen again.
          event.target.value = "";
          if (file) onFile(file);
        }}
      />
      <p role="status">{busy ? busyText : ""}</p>
    </div>
  );
}

export function Copy({ text, label }: { text: string; label: string }) {
  const [said, setSaid] = useState("");
  return (
    <span className="copy">
      <button
        type="button"
        className="quiet"
        onClick={() => {
          navigator.clipboard.writeText(text).then(
            () => setSaid("Copied"),
            () => setSaid("Could not copy: select the text"),
          );
        }}
      >
        {label}
      </button>
      <span role="status">{said}</span>
    </span>
  );
}

/** Asks once more before it deletes. */
export function Delete({
  label,
  warning,
  onDelete,
}: {
  label: string;
  warning: string;
  onDelete: () => Promise<void>;
}) {
  const [asked, setAsked] = useState(false);
  const { busy, error, run } = useAction();
  if (!asked) {
    return (
      <button type="button" className="quiet danger" onClick={() => setAsked(true)}>
        {label}
      </button>
    );
  }
  return (
    <div className="asked" role="group" aria-label={label}>
      <p>{warning}</p>
      <button
        type="button"
        className="danger"
        autoFocus
        disabled={busy}
        onClick={() => void run(onDelete)}
      >
        Yes, delete
      </button>
      <button type="button" className="quiet" onClick={() => setAsked(false)}>
        No, keep
      </button>
      {error && <Problem>{error}</Problem>}
    </div>
  );
}
