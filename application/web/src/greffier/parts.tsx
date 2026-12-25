// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useState } from "react";

import type { ApiError, Event } from "./api";
import { actionLink } from "./route";
import { moment, number, t } from "./texts";
import { useRegister } from "./useAnswer";

/** What a screen says while it waits, or when the register does not answer. */
export function Waiting({ error, retry }: { error: ApiError | undefined; retry: () => void }) {
  if (!error) {
    return (
      <p className="quiet" role="status">
        {t.loading}
      </p>
    );
  }
  const text =
    error.status === 0 ? t.errors.network : error.status === 429 ? t.errors.busy : t.errors.server;
  return (
    <div className="notice" role="alert">
      <p>{text}</p>
      <button type="button" onClick={retry}>
        {t.retry}
      </button>
    </div>
  );
}

export function CopyButton({ text, label }: { text: string; label?: string }) {
  const [state, setState] = useState<"ready" | "copied" | "refused">("ready");
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("refused");
    }
  };
  const words = { ready: label ?? t.copy, copied: t.copied, refused: t.copyFailed };
  return (
    <button
      type="button"
      className="small"
      onClick={() => void copy()}
      onBlur={() => setState("ready")}
    >
      <span aria-live="polite">{words[state]}</span>
    </button>
  );
}

/** A commit of GitHub, shortened for the eye only. */
export function Commit({ action, sha }: { action: string; sha: string }) {
  return (
    <a
      className="commit"
      href={`https://github.com/${action}/commit/${sha}`}
      title={sha}
      aria-label={t.commitOf(sha.slice(0, 10))}
      rel="noreferrer"
    >
      {sha.slice(0, 10)}
    </a>
  );
}

/** The ruled page of the register: the margin holds the number of each entry. */
export function Ledger({ children, label }: { children: ReactNode; label: string }) {
  return (
    <ol className="ledger" aria-label={label}>
      {children}
    </ol>
  );
}

const MOVEMENTS = ["moved", "deleted", "returned"];

/** Puts together what happened to several tags of an action between the same two readings. */
function groupEvents(events: Event[]): Event[][] {
  const groups: Event[][] = [];
  for (const event of events) {
    const last = groups.at(-1);
    const first = last?.[0];
    const same =
      first?.action === event.action &&
      first.at === event.at &&
      first.event === event.event &&
      first.kind === event.kind;
    if (last && same) {
      last.push(event);
    } else {
      groups.push([event]);
    }
  }
  return groups;
}

/** The movements, one line for the tags that moved together. */
export function Movements({ events, named = true }: { events: Event[]; named?: boolean }) {
  return (
    <Ledger label={t.movements}>
      {groupEvents(events).map((group) => {
        const [first] = group;
        return first && group.length > 1 ? (
          <GroupLine key={first.position} events={group} first={first} named={named} />
        ) : (
          group.map((event) => <EventLine key={event.position} event={event} named={named} />)
        );
      })}
    </Ledger>
  );
}

function GroupLine({ events, first, named }: { events: Event[]; first: Event; named: boolean }) {
  const target = events.every((event) => event.after === first.after) ? first.after : null;
  return (
    <li>
      <span className="margin">{number(events.at(-1)?.position ?? first.position)}…</span>
      <div>
        <p>
          {named && (
            <>
              <a className="name" href={actionLink(first.action)}>
                {first.action}
              </a>{" "}
            </>
          )}
          <b>{t.tags(events.length)}</b>{" "}
          <span className={first.kind === "exact" ? "stamp alarming" : "stamp"}>
            {t.many[first.event]}
          </span>
        </p>
        <p className="quiet">
          {target && (
            <>
              {t.sameCommit} <Commit action={first.action} sha={target} />{" "}
            </>
          )}
          {first.previous_read_at
            ? t.between(moment(first.previous_read_at), moment(first.at))
            : t.onceAt(moment(first.at))}
        </p>
        <details>
          <summary>{t.eachTag}</summary>
          <ul className="inside">
            {events.map((event) => (
              <li key={event.position}>
                <a className="tag" href={actionLink(event.action, event.tag)}>
                  {event.tag}
                </a>{" "}
                {event.before && <Commit action={event.action} sha={event.before} />}
                {event.after && (
                  <>
                    {" "}
                    {t.to} <Commit action={event.action} sha={event.after} />
                  </>
                )}
              </li>
            ))}
          </ul>
        </details>
      </div>
    </li>
  );
}

/** One line of the register. */
export function EventLine({ event, named = true }: { event: Event; named?: boolean }) {
  const register = useRegister();
  const alarming = event.kind === "exact" && MOVEMENTS.includes(event.event);
  const when = event.previous_read_at
    ? t.between(moment(event.previous_read_at), moment(event.at))
    : t.onceAt(moment(event.at));
  return (
    <li>
      <a
        className="margin"
        href={register.address(`/log/entries/${event.position}`)}
        aria-label={t.entry(number(event.position))}
      >
        {number(event.position)}
      </a>
      <div>
        <p>
          {named && (
            <>
              <a className="name" href={actionLink(event.action, event.tag)}>
                {event.action}
              </a>{" "}
            </>
          )}
          <b className="tag">{event.tag}</b>{" "}
          <span className={alarming ? "stamp alarming" : "stamp"}>{t.events[event.event]}</span>
        </p>
        <p className="quiet">
          {event.before && (
            <>
              {t.from} <Commit action={event.action} sha={event.before} />{" "}
            </>
          )}
          {event.after && (
            <>
              {event.before ? t.to : ""} <Commit action={event.action} sha={event.after} />{" "}
            </>
          )}
          {when}
          {event.before && event.after && (
            <>
              {" "}
              <a
                href={`https://github.com/${event.action}/compare/${event.before}...${event.after}`}
                rel="noreferrer"
              >
                {t.compare}
              </a>
            </>
          )}
        </p>
      </div>
    </li>
  );
}
