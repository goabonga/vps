// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import type { Building, Client } from "./client";
import { day } from "./format";
import { buildFile, fileName } from "./handoverFile";
import { address, link } from "./route";
import { Confirm, CopyLink, Field, Problem } from "./ui";
import { useAction } from "./useData";

function save(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/html" }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = name;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export function HandoverPage({
  client,
  secret,
  building,
  changed,
  renewed,
}: {
  client: Client;
  secret: string;
  building: Building;
  changed: () => void;
  renewed: (secret: string) => void;
}) {
  const [name, setName] = useState(building.name);
  const [reader, setReader] = useState("");
  const [closed, setClosed] = useState(false);
  const { busy, error, run } = useAction();
  const { editor } = building;
  return (
    <section className="handover" aria-labelledby="handover">
      <h2 id="handover">Hand it over</h2>
      <Problem code={error} />
      <ol className="steps">
        <li>
          <h3>One file, the whole building</h3>
          <p>
            It opens in any browser, even if this service does not exist any more: what falls due,
            the log, where the papers are, shares and expenses. Your successor can also take it back
            here.
          </p>
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={() =>
              run(async () => {
                const [file, log] = await Promise.all([client.handover(), client.log()]);
                save(fileName(file), buildFile(file, log));
              })
            }
          >
            Download the handover
          </button>
        </li>
        <li>
          <h3>The papers themselves</h3>
          <p>
            This log does not hold them. The law gives the former manager (<i lang="fr">syndic</i>),
            even a volunteer, a set time to hand over the money, the archives and the accounts:{" "}
            <a href="https://www.justice.fr/fiche/changement-syndic-deviennent-documents-copropriete">
              the list and the times (justice.fr, in French)
            </a>
            .
          </p>
        </li>
        {editor && (
          <li>
            <h3>A new link for the successor</h3>
            <p>
              If they go on with this building rather than with the file, they renew the link: yours
              then opens nothing any more.
            </p>
            <Confirm
              label="Replace the link"
              question="The old link will stop working for everybody. Continue?"
              busy={busy}
              onConfirm={() => run(async () => renewed(await client.renewLink()))}
            />
          </li>
        )}
      </ol>
      {editor && (
        <>
          <h2>Show it to the co-owners</h2>
          <p>
            A second link lets them read everything, and do each calculation again, without changing
            anything. A new one replaces the one before.
          </p>
          {reader && <CopyLink label="The link to read" value={address(reader)} />}
          <p className="actions">
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  setReader(await client.renewReader());
                  setClosed(false);
                })
              }
            >
              Create a link to read
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await client.closeReader();
                  setReader("");
                  setClosed(true);
                })
              }
            >
              Close the reading
            </button>
            <span role="status">{closed ? "No link to read works any more." : ""}</span>
          </p>

          <h2>The building</h2>
          <CopyLink label="Your link, the only key" value={address(secret)} />
          <form
            className="inline"
            onSubmit={(event: FormEvent) => {
              event.preventDefault();
              run(async () => {
                await client.rename(name);
                changed();
              });
            }}
          >
            <Field label="Its name">
              {(props) => (
                <input
                  {...props}
                  required
                  maxLength={80}
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                />
              )}
            </Field>
            <button type="submit" disabled={busy || name === building.name}>
              Rename
            </button>
          </form>
          <p className="hint">
            {building.example
              ? `This example is deleted on ${day(building.expires_on)}.`
              : `Without a visit, everything is deleted on ${day(building.expires_on)}. Each visit moves this date.`}
          </p>
          <Confirm
            label="Delete the building"
            question="Delete everything, at once and for good? Download the handover first."
            busy={busy}
            onConfirm={() =>
              run(async () => {
                await client.delete();
                window.location.hash = "#/";
              })
            }
          />
        </>
      )}
      <p className="hint">
        <a href={link(secret)}>Back to the building</a>
      </p>
    </section>
  );
}
