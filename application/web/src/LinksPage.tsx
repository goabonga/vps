// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import { announce, settle } from "./announce";
import type { Role } from "./client";
import { hashOf } from "./route";
import type { Shared } from "./SitePage";
import { day } from "./stitches";
import { useAction } from "./hooks";
import { Field, Problem, Title } from "./ui";

const LINKS: { role: Role; title: string; words: string; make: string; again: string }[] = [
  {
    role: "reader",
    title: "Link to read",
    words: "For your customer, who sees everything, notes included, and changes nothing.",
    make: "Create a link to read",
    again: "Replace the link to read",
  },
  {
    role: "sender",
    title: "Sending key",
    words: "For your automatic tests: it sends reports, and reads nothing.",
    make: "Create a sending key",
    again: "Replace the sending key",
  },
  {
    role: "owner",
    title: "Your link",
    words:
      "If somebody saw it who should not have, replace it: the old one will open nothing any more.",
    make: "Replace your link",
    again: "Replace your link",
  },
];

export function LinksPage({ site, client, apiUrl, reload }: Shared) {
  const [made, setMade] = useState<{ role: Role; text: string }>();
  const { busy, error, run } = useAction();
  const base = `${window.location.origin}${window.location.pathname}`;
  const make = (role: Role) =>
    run(async () => {
      if (
        site.keys.includes(role) &&
        !window.confirm("The old one will open nothing any more. Continue?")
      ) {
        return;
      }
      const answer = await client.send<{ secret: string }>("POST", "/keys", { role });
      if (role === "owner") {
        window.location.hash = hashOf({ name: "links", secret: answer.secret });
        announce("Your link is replaced: it is now the address of this page.");
        return;
      }
      setMade({
        role,
        text:
          role === "reader"
            ? `${base}${hashOf({ name: "site", secret: answer.secret })}`
            : answer.secret,
      });
      reload();
      announce("It is ready. Copy it now: it will not be shown again.");
    });
  const close = (role: Role) =>
    run(async () => {
      await client.send("DELETE", `/keys/${role}`);
      setMade(undefined);
      reload();
      settle("It is closed.");
    });
  const erase = () => {
    if (window.confirm(`Erase “${site.name}”, its reports and its notes? Nothing will be kept.`)) {
      void run(async () => {
        await client.send("DELETE", "/site");
        window.location.hash = "";
        announce("The site is erased.");
      });
    }
  };
  return (
    <div className="page">
      <Title page="Links and deletion">Links and deletion</Title>
      <p>
        There is no account: the address of this page is your key. Keep it, nobody can find it
        again.
      </p>
      <Problem>{error}</Problem>
      {LINKS.map(({ role, title, words, make: create, again }) => (
        <section key={role} aria-labelledby={role}>
          <h2 id={role}>{title}</h2>
          <p>{words}</p>
          {made?.role === role && (
            <Field id={`${role}-made`} label="Copy it now: it will not be shown again">
              <input
                id={`${role}-made`}
                readOnly
                value={made.text}
                onFocus={(event) => event.target.select()}
              />
            </Field>
          )}
          <p className="actions">
            <button type="button" disabled={busy} onClick={() => void make(role)}>
              {site.keys.includes(role) ? again : create}
            </button>
            {role !== "owner" && site.keys.includes(role) && (
              <button
                type="button"
                className="quiet"
                disabled={busy}
                onClick={() => void close(role)}
              >
                Close<span className="unseen">: {title}</span>
              </button>
            )}
          </p>
          {role === "sender" && (
            <pre tabIndex={0} role="group" aria-label="Sending command" translate="no">
              {`curl --fail --header "Authorization: Bearer $REPRISE_KEY" \\
  --header "Content-Type: application/json" \\
  --data-binary @pages.json ${apiUrl}/api/reprise/reports`}
            </pre>
          )}
        </section>
      ))}
      <section aria-labelledby="erase">
        <h2 id="erase">Erase everything</h2>
        <p>
          Without any visit, this site will be erased after {day(site.expires_at)}. You can also do
          it now.
        </p>
        <p>
          <button type="button" className="danger" disabled={busy} onClick={erase}>
            Erase this site
          </button>
        </p>
      </section>
    </div>
  );
}
