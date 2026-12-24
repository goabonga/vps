// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import {
  type InputHTMLAttributes,
  type ReactNode,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";

import { CROPS } from "./words";
import type { CropId } from "./client";
import { isDay, mondayOf } from "./weeks";

type Common = Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type">;

/**
 * A whole number. What is typed is kept as it is, and only told when it is acceptable: nothing
 * jumps under the fingers.
 */
export function NumberInput({
  value,
  onValue,
  min,
  max,
  ...rest
}: Common & { value: number | null; onValue: (value: number) => void; min: number; max: number }) {
  const [draft, setDraft] = useState<string>();
  const shown = draft ?? (value === null ? "" : String(value));
  const typed = Number(shown);
  const wrong = shown !== "" && !(Number.isInteger(typed) && typed >= min && typed <= max);
  return (
    <input
      {...rest}
      type="number"
      inputMode="numeric"
      min={min}
      max={max}
      value={shown}
      aria-invalid={wrong || undefined}
      title={`From ${min} to ${max}`}
      onChange={(event) => {
        const text = event.target.value;
        setDraft(text);
        const next = Number(text);
        if (text !== "" && Number.isInteger(next) && next >= min && next <= max) {
          onValue(next);
        }
      }}
      onBlur={() => setDraft(undefined)}
    />
  );
}

/** A week, chosen by any of its days. */
export function WeekInput({
  value,
  onValue,
  ...rest
}: Common & { value: string; onValue: (value: string) => void }) {
  const [draft, setDraft] = useState<string>();
  return (
    <input
      {...rest}
      type="date"
      value={draft ?? value}
      onChange={(event) => {
        setDraft(event.target.value);
        if (isDay(event.target.value)) {
          onValue(mondayOf(event.target.value));
        }
      }}
      onBlur={() => setDraft(undefined)}
    />
  );
}

/** A label, its field, and the unit or the explanation that goes with it. */
export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: ReactNode;
  children: (ids: { id: string; "aria-describedby"?: string }) => ReactNode;
}) {
  const id = useId();
  const described = hint ? `${id}-hint` : undefined;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children({ id, "aria-describedby": described })}
      {hint && <small id={described}>{hint}</small>}
    </div>
  );
}

/** The two letters of a vegetable on its colour. */
export function Tag({ crop, className = "" }: { crop: CropId; className?: string }) {
  const { code, hue } = CROPS[crop] ?? { code: "?", hue: 0 };
  return (
    <span className={`tag ${className}`} style={{ "--hue": hue }} aria-hidden="true">
      {code}
    </span>
  );
}

/** A window over the page: the browser keeps the focus in it, and gives it back. */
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
  const heading = useId();
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      aria-labelledby={heading}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="dialog-body">
        <header>
          <h2 id={heading}>{title}</h2>
          <button type="button" className="quiet" onClick={onClose}>
            Close
          </button>
        </header>
        {children}
      </div>
    </dialog>
  );
}
