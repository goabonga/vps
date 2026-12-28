// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import {
  type InputHTMLAttributes,
  type ReactNode,
  type RefObject,
  type TextareaHTMLAttributes,
  useId,
  useState,
} from "react";

type Control = HTMLInputElement | HTMLTextAreaElement;

interface Props {
  /** What comes before the text, and how many characters it takes. */
  prompt: ReactNode;
  indent: number;
  label: string;
  /** What is shown of it. Nothing, for a password. */
  value: string;
  control: RefObject<Control | null>;
  /** On several lines when it is long, as a terminal does. A password manager wants an input. */
  wraps?: boolean;
  attributes: InputHTMLAttributes<Control> & TextareaHTMLAttributes<Control>;
}

/**
 * A line of the terminal. The field itself is real and lies over the text, with its characters
 * and its caret transparent; what is seen is under it: the same text, and the block of the cursor
 * where the caret is.
 */
export function Field({ prompt, indent, label, value, control, wraps, attributes }: Props) {
  const id = useId();
  const [caret, setCaret] = useState(0);
  const follow = () => {
    const field = control.current;
    if (field) {
      const { selectionStart, selectionEnd, selectionDirection } = field;
      setCaret((selectionDirection === "backward" ? selectionStart : selectionEnd) ?? 0);
    }
  };
  const at = Math.min(caret, value.length);
  // By characters and not by halves of one.
  const [under = ""] = value.slice(at);
  const common = {
    ...attributes,
    id,
    onSelect: follow,
    onKeyUp: follow,
    onFocus: follow,
    autoCapitalize: "none",
    autoCorrect: "off",
    spellCheck: false,
    style: { textIndent: `${indent}ch` },
  };
  return (
    <div className="field">
      <label className="hidden" htmlFor={id}>
        {label}
      </label>
      {wraps ? (
        <textarea {...common} ref={control as RefObject<HTMLTextAreaElement | null>} rows={1} />
      ) : (
        <input {...common} ref={control as RefObject<HTMLInputElement | null>} />
      )}
      <p aria-hidden="true">
        {prompt}
        {value.slice(0, at)}
        {/* Another key starts the blinking again: the cursor is seen while one types. */}
        <span className="cursor" key={`${at} ${value}`}>
          {under || "\u00a0"}
        </span>
        {value.slice(at + under.length)}
      </p>
    </div>
  );
}
