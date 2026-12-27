// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useEffect, useRef, useState } from "react";

import { errorText } from "./texts";

export function ErrorNote({ error }: { error: unknown }) {
  return error ? (
    <p className="error" role="alert">
      {errorText(error)}
    </p>
  ) : null;
}

export function CopyButton({ text, children }: { text: string; children: ReactNode }) {
  const [copied, setCopied] = useState<boolean | null>(null);
  useEffect(() => {
    if (copied === null) {
      return;
    }
    const timer = setTimeout(() => setCopied(null), 2500);
    return () => clearTimeout(timer);
  }, [copied]);
  const copy = () =>
    Promise.resolve()
      .then(() => navigator.clipboard.writeText(text))
      .then(
        () => setCopied(true),
        () => setCopied(false),
      );
  return (
    <button type="button" className="quiet" onClick={copy}>
      <span aria-live="polite">
        {copied === null ? children : copied ? "Copied" : "Cannot copy"}
      </span>
    </button>
  );
}

/** Asks twice before what cannot be undone. */
export function SureButton({
  children,
  sure,
  onSure,
  disabled,
}: {
  children: ReactNode;
  sure: string;
  onSure: () => void;
  disabled?: boolean;
}) {
  const [asked, setAsked] = useState(false);
  if (!asked) {
    return (
      <button type="button" className="danger" disabled={disabled} onClick={() => setAsked(true)}>
        {children}
      </button>
    );
  }
  return (
    <span className="sure" role="group" aria-label="Confirmation">
      <button
        type="button"
        className="danger filled"
        disabled={disabled}
        autoFocus
        onClick={onSure}
      >
        {sure}
      </button>
      <button type="button" className="quiet" onClick={() => setAsked(false)}>
        Cancel
      </button>
    </span>
  );
}

/** A window over the page. Escape closes it, and the focus goes back where it was. */
export function Dialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      aria-labelledby="dialog-title"
      onCancel={onClose}
      onClick={(event) => event.target === dialog.current && onClose()}
    >
      <div className="dialog-body">
        <header>
          <h2 id="dialog-title">{title}</h2>
          <button type="button" className="quiet" onClick={onClose}>
            Close
          </button>
        </header>
        {children}
      </div>
    </dialog>
  );
}
