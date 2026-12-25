// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useEffect, useRef } from "react";

import type { Fault } from "./client";
import type { Loaded } from "./hooks";
import { hashOf, type View } from "./route";
import { wordsOf } from "./who";

export function Link({
  to,
  children,
  className,
  current,
}: {
  to: View;
  children: ReactNode;
  className?: string;
  current?: boolean;
}) {
  return (
    <a href={hashOf(to)} className={className} aria-current={current ? "page" : undefined}>
      {children}
    </a>
  );
}

/** The title of a view. It takes the focus when the view changes, so that it is announced. */
export function Title({ children, page }: { children: ReactNode; page: string }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    document.title = `${page} | Reprise`;
    if (moved) {
      heading.current?.focus();
    }
    moved = true;
  }, [page]);
  return (
    <h1 ref={heading} tabIndex={-1}>
      {children}
    </h1>
  );
}

/** Not for the first view: a page that opens leaves the focus where the browser puts it. */
let moved = false;

/** The words of a fault. Those of a tool can be in French, and say so. */
export function FaultTitle({ fault }: { fault: Pick<Fault, "rule" | "title" | "who" | "wcag"> }) {
  const words = wordsOf(fault);
  return words.french ? <span lang="fr">{words.title}</span> : <>{words.title}</>;
}

export function Problem({ children }: { children?: string }) {
  // Always there, so that a screen reader announces what is written in it.
  return (
    <p className="problem" role="alert">
      {children}
    </p>
  );
}

export function Waiting<T>({
  loaded,
  children,
}: {
  loaded: Loaded<T>;
  children: (data: T) => ReactNode;
}) {
  if (loaded.data) {
    return children(loaded.data);
  }
  return loaded.error ? (
    <div className="page">
      <Title page="Cannot open">This page cannot be opened</Title>
      <Problem>{loaded.error}</Problem>
      <p>
        <button type="button" onClick={loaded.reload}>
          Try again
        </button>
      </p>
    </div>
  ) : (
    <div className="page">
      <p role="status">Opening…</p>
    </div>
  );
}

export function Field({
  id,
  label,
  help,
  children,
}: {
  id: string;
  label: string;
  help?: string;
  /** The control: it has the id, and is described by `${id}-help` when there is a help. */
  children: ReactNode;
}) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {help && (
        <p className="help" id={`${id}-help`}>
          {help}
        </p>
      )}
      {children}
    </div>
  );
}
