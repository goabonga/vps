// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback } from "react";

import { Result } from "./ApiPage";
import type { Client } from "./client";
import { writeRoute } from "./route";
import { day, plural } from "./text";
import { Copy, Delete, NameForm, Problem } from "./ui";
import { useData } from "./useData";

export function SpacePage({ client, link }: { client: Client; link: string }) {
  const load = useCallback((signal: AbortSignal) => client.space(signal), [client]);
  const { data: space, error } = useData(load);
  if (error) {
    return (
      <>
        <Problem>{error}</Problem>
        <a href="#">Back to the first page</a>
      </>
    );
  }
  if (!space) return <p role="status">Opening…</p>;
  const address = `${window.location.origin}${window.location.pathname}${writeRoute({ link })}`;
  return (
    <>
      <h1>{space.name}</h1>
      <p className="keep">
        {space.demo ? (
          <>This example deletes itself tomorrow. Change what you like in it.</>
        ) : (
          <>
            <strong>Keep the address of this page</strong>: it is the only key to the space, and
            nobody can find it again. Without a visit, the space expires on {day(space.expires_at)}.
          </>
        )}{" "}
        <Copy text={address} label="Copy the address" />
      </p>
      <h2>Your APIs</h2>
      {space.apis.length === 0 && <p>None yet. Start by naming one.</p>}
      <ul className="apis">
        {space.apis.map((api) => (
          <li key={api.id}>
            <a href={writeRoute({ link, api: api.id })}>{api.name}</a>
            <span className="hint">
              {api.reference
                ? `${api.uses} of ${plural(api.reference.operations, "operation")} followed`
                : "description to add"}
            </span>
            {api.last && <Result line={api.last} />}
          </li>
        ))}
      </ul>
      <NameForm
        label="Follow an API"
        action="Add"
        onSubmit={async (name) => {
          const { id } = await client.createApi(name);
          window.location.hash = writeRoute({ link, api: id });
        }}
      />
      <section className="end">
        <Delete
          label="Delete the space"
          warning="Everything in it will be deleted at once, and cannot come back."
          onDelete={async () => {
            await client.deleteSpace();
            window.location.hash = "";
          }}
        />
      </section>
    </>
  );
}
