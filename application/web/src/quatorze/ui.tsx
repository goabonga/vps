// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import qrcode from "qrcode-generator";
import { type ReactNode, useEffect, useId, useMemo, useRef, useState } from "react";

import { FAMILIES, describe, familyOf, nameOf } from "./allergens";
import { t } from "./texts";
import type { Origins, State } from "./types";

/** The mark: the fourteen squares. */
export function Mark() {
  return (
    <svg className="mark" viewBox="0 0 70 20" aria-hidden="true">
      {FAMILIES.map(({ code }, index) => (
        <rect
          key={code}
          x={(index % 7) * 10 + 1}
          y={Math.floor(index / 7) * 10 + 1}
          width="8"
          height="8"
          className={index === 2 || index === 6 || index === 7 ? "held" : ""}
        />
      ))}
    </svg>
  );
}

/** The fourteen squares of a dish, always beside the words that say the same. */
export function Fourteen({ contains, traces }: { contains: string[]; traces: string[] }) {
  const held = new Set(contains.map(familyOf));
  const maybe = new Set(traces.map(familyOf));
  return (
    <svg className="fourteen" viewBox="0 0 70 20" aria-hidden="true">
      {FAMILIES.map(({ code }, index) => (
        <rect
          key={code}
          x={(index % 7) * 10 + 1.5}
          y={Math.floor(index / 7) * 10 + 1.5}
          width="7"
          height="7"
          className={held.has(code) ? "held" : maybe.has(code) ? "maybe" : ""}
        />
      ))}
    </svg>
  );
}

/** What a dish holds, in words. */
export function Allergens({ contains, traces }: { contains: string[]; traces: string[] }) {
  return (
    <div className="allergens">
      <Fourteen contains={contains} traces={traces} />
      <div>
        <p>
          {contains.length ? (
            <>
              {t.contains} <strong>{describe(contains)}</strong>
            </>
          ) : (
            t.none
          )}
        </p>
        {traces.length > 0 && <p className="soft">{t.tracesOf(describe(traces))}</p>}
      </div>
    </div>
  );
}

/** What a dish holds, and what brings each allergen. */
export function OriginList({ origins, own }: { origins: Origins; own?: string }) {
  return (
    <ul className="origins">
      {Object.entries(origins).map(([code, names]) => (
        <li key={code}>
          <strong>{describe([code])}</strong>{" "}
          <span className="soft">
            {t.from(names.map((name) => (name === own ? t.duringPreparation : name)).join(", "))}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function StateTag({ state }: { state: State }) {
  const sign = { to_check: "?", to_review: "!", ready: "✓" }[state];
  return (
    <span className={`tag ${state}`}>
      <span aria-hidden="true">{sign}</span> {t.states[state]}
    </span>
  );
}

/** A message that a screen reader says when it comes, and that comes on the screen. */
export function Problem({ children }: { children: ReactNode }) {
  const message = useRef<HTMLParagraphElement>(null);
  useEffect(() => message.current?.scrollIntoView?.({ block: "nearest" }), [children]);
  return (
    <p ref={message} className="problem" role="alert">
      {children}
    </p>
  );
}

export function Waiting() {
  return (
    <p className="soft" role="status">
      {t.loading}
    </p>
  );
}

/** The title of a view. It takes the focus when the view opens, so that the keyboard and the
 * screen reader start there. */
export function Title({ children }: { children: ReactNode }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  return (
    <h1 ref={heading} tabIndex={-1}>
      {children}
    </h1>
  );
}

export function Field({
  label,
  value,
  onChange,
  ...more
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: string;
  placeholder?: string;
  required?: boolean;
  list?: string;
  lang?: string;
}) {
  return (
    <label className="field">
      <span>{label}</span>
      <input
        maxLength={120}
        autoComplete="off"
        {...more}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}

/** Fourteen big buttons. The kinds come under them for the two families that have some. */
export function AllergenPicker({
  legend,
  help,
  value,
  onChange,
}: {
  legend: string;
  help?: string;
  value: string[];
  onChange: (codes: string[]) => void;
}) {
  const helpId = useId();
  const chosen = new Set(value.map(familyOf));
  const without = (family: string) => value.filter((code) => familyOf(code) !== family);
  const pickKind = (family: string, code: string) => {
    const kinds = value.filter((other) => other.startsWith(`${family}:`));
    const next = kinds.includes(code) ? kinds.filter((other) => other !== code) : [...kinds, code];
    // Without any kind left, the family stays: it is taken off by its own button.
    onChange([...without(family), ...(next.length ? next : [family])]);
  };
  return (
    <fieldset className="picker" aria-describedby={help ? helpId : undefined}>
      <legend>{legend}</legend>
      {help && (
        <p id={helpId} className="soft">
          {help}
        </p>
      )}
      <div className="tiles">
        {FAMILIES.map(({ code }) => (
          <button
            key={code}
            type="button"
            aria-pressed={chosen.has(code)}
            onClick={() => onChange(chosen.has(code) ? without(code) : [...value, code])}
          >
            {nameOf(code)}
          </button>
        ))}
      </div>
      {FAMILIES.filter(({ code, kinds }) => kinds.length && chosen.has(code)).map(
        ({ code: family, kinds }) => (
          <div key={family} className="kinds" role="group" aria-label={t.whichKind(nameOf(family))}>
            <p>{t.whichKind(nameOf(family))}</p>
            {kinds.map((kind) => (
              <button
                key={kind}
                type="button"
                aria-pressed={value.includes(`${family}:${kind}`)}
                onClick={() => pickKind(family, `${family}:${kind}`)}
              >
                {nameOf(kind)}
              </button>
            ))}
          </div>
        ),
      )}
    </fieldset>
  );
}

/** Drawn here, by the browser: the address goes to nobody. Always dark on light, or some
 * phones do not read it. */
export function QrCode({ text, label }: { text: string; label: string }) {
  const { path, size } = useMemo(() => {
    const code = qrcode(0, "M");
    code.addData(text);
    code.make();
    const count = code.getModuleCount();
    let path = "";
    for (let row = 0; row < count; row++) {
      for (let column = 0; column < count; column++) {
        if (code.isDark(row, column)) path += `M${column + 4} ${row + 4}h1v1h-1z`;
      }
    }
    return { path, size: count + 8 };
  }, [text]);
  return (
    <svg className="qr" viewBox={`0 0 ${size} ${size}`} role="img" aria-label={label}>
      <rect width={size} height={size} fill="#fff" />
      <path d={path} fill="#000" shapeRendering="crispEdges" />
    </svg>
  );
}

export function CopyButton({ text, children }: { text: string; children: ReactNode }) {
  const [state, setState] = useState<"" | "copied" | "failed">("");
  const copy = () => {
    // Without https, a browser has no clipboard.
    Promise.resolve()
      .then(() => navigator.clipboard.writeText(text))
      .then(() => setState("copied"))
      .catch(() => setState("failed"));
  };
  return (
    <>
      <button type="button" onClick={copy}>
        {children}
      </button>
      <span role="status" className="soft">
        {state === "copied" && t.copied}
        {state === "failed" && t.copyFailed}
      </span>
    </>
  );
}

/** A button that asks before it deletes. */
export function DangerButton({
  label,
  warning,
  confirm,
  onConfirm,
}: {
  label: string;
  warning: string;
  confirm?: string;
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
    <div className="ask" role="group" aria-label={label}>
      <p>{warning}</p>
      <button type="button" className="danger strong" onClick={onConfirm}>
        {confirm ?? label}
      </button>
      <button type="button" autoFocus onClick={() => setAsked(false)}>
        {t.keep}
      </button>
    </div>
  );
}
