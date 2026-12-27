// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useId, useState } from "react";

import type { Data } from "./useData";
import { errorText } from "./words";

export function Problem({ code }: { code?: string }) {
  return code ? (
    <p className="problem" role="alert">
      {errorText(code)}
    </p>
  ) : null;
}

/** What was read, or why it could not be. */
export function Loaded<T>({
  data,
  children,
}: {
  data: Data<T>;
  children: (value: T) => ReactNode;
}) {
  if (data.value !== undefined) {
    return children(data.value);
  }
  return data.error ? (
    <div>
      <Problem code={data.error} />
      <button type="button" onClick={data.reload}>
        Try again
      </button>
    </div>
  ) : (
    <p role="status">Reading…</p>
  );
}

export function Field({
  label,
  hint,
  wide,
  children,
}: {
  label: string;
  hint?: ReactNode;
  wide?: boolean;
  children: (props: { id: string; "aria-describedby"?: string }) => ReactNode;
}) {
  const id = useId();
  return (
    <div className={wide ? "field wide" : "field"}>
      <label htmlFor={id}>{label}</label>
      {children({ id, "aria-describedby": hint ? `${id}-hint` : undefined })}
      {hint && (
        <small className="hint" id={`${id}-hint`}>
          {hint}
        </small>
      )}
    </div>
  );
}

/** A button that asks once more before something that cannot be undone. */
export function Confirm({
  label,
  question,
  busy,
  onConfirm,
}: {
  label: string;
  question: string;
  busy: boolean;
  onConfirm: () => void;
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
    <div className="confirm" role="group" aria-label={question}>
      <p>{question}</p>
      <button
        type="button"
        className="danger"
        autoFocus
        disabled={busy}
        onClick={() => {
          setAsked(false);
          onConfirm();
        }}
      >
        Yes, {label.toLowerCase()}
      </button>
      <button type="button" onClick={() => setAsked(false)}>
        No
      </button>
    </div>
  );
}

/** An address to copy, that also can be selected by hand. */
export function CopyLink({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="copy">
      <Field label={label} wide>
        {(props) => (
          <input {...props} readOnly value={value} onFocus={(event) => event.target.select()} />
        )}
      </Field>
      <button
        type="button"
        onClick={() => {
          navigator.clipboard?.writeText(value).then(
            () => setCopied(true),
            () => setCopied(false),
          );
        }}
      >
        Copy
      </button>
      <span role="status">{copied ? "Copied." : ""}</span>
    </div>
  );
}
