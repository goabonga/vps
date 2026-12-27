// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import type { Notice } from "./client";
import { messageFor, type Plan, reach } from "./plan";
import { count } from "./texts";
import { CopyButton } from "./ui";

const SHOWN = 8;

/** Whom to tell that their shifts changed, with the message ready. Nothing is sent from here. */
export function TellPanel({
  plan,
  busy,
  onTell,
}: {
  plan: Plan;
  busy: boolean;
  onTell: (id: string, told: boolean) => void;
}) {
  const [all, setAll] = useState(false);
  const { notices } = plan.state;
  if (!notices.length) {
    return null;
  }
  const waiting = notices.filter((one) => !one.told_at && !one.seen_at);
  const done = notices.filter((one) => one.told_at || one.seen_at);
  const listed = [...waiting, ...done];
  return (
    <section className="panel tell">
      <h2>
        {waiting.length
          ? count(waiting.length, "person to tell", "people to tell")
          : "Everybody was told"}
      </h2>
      <ul>
        {listed.slice(0, all ? undefined : SHOWN).map((notice) => (
          <TellItem key={notice.id} plan={plan} notice={notice} busy={busy} onTell={onTell} />
        ))}
      </ul>
      {listed.length > SHOWN && (
        <button type="button" className="link" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${listed.length}`}
        </button>
      )}
    </section>
  );
}

function TellItem({
  plan,
  notice,
  busy,
  onTell,
}: {
  plan: Plan;
  notice: Notice;
  busy: boolean;
  onTell: (id: string, told: boolean) => void;
}) {
  const person = plan.people.get(notice.volunteer_id);
  if (!person) {
    return null;
  }
  const message = messageFor(plan, notice);
  const { phone, mail } = reach(person.contact);
  const known = notice.seen_at !== null;
  return (
    <li className={known || notice.told_at ? "done" : ""}>
      <label>
        <input
          type="checkbox"
          checked={known || notice.told_at !== null}
          disabled={busy || known}
          onChange={(event) => onTell(notice.id, event.target.checked)}
        />
        {person.name}
        <small>{known ? "saw it on their page" : notice.told_at ? "told" : ""}</small>
      </label>
      {!known && !notice.told_at && (
        <div className="ways">
          {phone && <a href={`tel:${phone}`}>Call</a>}
          {phone && <a href={`sms:${phone}?body=${encodeURIComponent(message)}`}>Text</a>}
          {mail && (
            <a
              href={`mailto:${mail}?subject=${encodeURIComponent(plan.state.name)}&body=${encodeURIComponent(message)}`}
            >
              Email
            </a>
          )}
          <CopyButton text={message}>Copy the message</CopyButton>
        </div>
      )}
    </li>
  );
}
