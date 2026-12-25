// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useMemo, useState } from "react";

import type { Api, Client, Report, ReportLine } from "./client";
import { ReportView } from "./ReportView";
import { type Route, writeRoute } from "./route";
import { day, plural } from "./text";
import { Copy, Delete, FileField, Problem } from "./ui";
import { useAction } from "./useAction";
import { useData } from "./useData";
import { UsesEditor } from "./UsesEditor";

const FILES = ".json,.yaml,.yml,application/json,application/yaml";
const FILE_HINT = "OpenAPI 3, in JSON (10 MB at most) or in YAML (8 MB at most).";

/** One API: what it breaks, what the team uses of it, and its settings. */
export function ApiPage({
  client,
  route,
  apiUrl,
}: {
  client: Client;
  route: Route;
  apiUrl: string;
}) {
  const load = useCallback(
    (signal: AbortSignal) => client.api(route.api, signal),
    [client, route.api],
  );
  const { data: api, error, set } = useData(load);
  const [told, setTold] = useState("");
  const back = writeRoute({ link: route.link });
  const home = writeRoute({ link: route.link, api: route.api });

  if (error) {
    return (
      <>
        <Problem>{error}</Problem>
        <a href={back}>Back to the space</a>
      </>
    );
  }
  if (!api) return <p role="status">Opening…</p>;

  const editing = Boolean(api.reference) && (route.view === "uses" || !api.uses.length);
  return (
    <>
      <nav aria-label="Breadcrumb">
        <a href={back}>Your APIs</a>
      </nav>
      <h1>{api.name}</h1>
      {told && (
        <p className="told" role="status">
          {told}
        </p>
      )}
      {!api.reference && <First api={api} client={client} onDone={set} />}
      {editing && (
        <section aria-labelledby="uses-title">
          <h2 id="uses-title">What do you really use?</h2>
          <p>
            Tick your operations, then the fields that you send and the ones that your code reads.
            An object ticked without detail counts as a whole.
          </p>
          {api.uses.length > 0 && <a href={home}>Back to the report without saving</a>}
          <UsesEditor
            api={api}
            client={client}
            onSaved={(next) => {
              set(next);
              setTold("What you use is saved.");
              window.location.hash = home;
            }}
          />
        </section>
      )}
      {api.reference && !editing && (
        <Follow
          key={api.reports[0]?.id ?? 0}
          {...{ api, client, route, onChange: set, onTold: setTold }}
        />
      )}
      {!editing && <Settings {...{ api, client, apiUrl, onChange: set, onTold: setTold, back }} />}
    </>
  );
}

function First({ api, client, onDone }: { api: Api; client: Client; onDone: (api: Api) => void }) {
  const { busy, error, run } = useAction();
  return (
    <section aria-labelledby="first-title">
      <h2 id="first-title">The description that your code knows</h2>
      <p>
        This is the starting point: the version of the API that your code was written for. Its
        examples and its prose are not kept.
      </p>
      <FileField
        label="Reference description"
        hint={FILE_HINT}
        accept={FILES}
        busy={busy}
        busyText="Reading the description…"
        onFile={(file) =>
          void run(async () => onDone((await client.putReference(api.id, file)).api))
        }
      />
      {error && <Problem>{error}</Problem>}
    </section>
  );
}

function Follow({
  api,
  client,
  route,
  onChange,
  onTold,
}: {
  api: Api;
  client: Client;
  route: Route;
  onChange: (api: Api) => void;
  onTold: (text: string) => void;
}) {
  const [shown, setShown] = useState(api.reports[0]?.id);
  const { busy, error, run } = useAction();
  const adopting = useAction();
  return (
    <>
      {shown !== undefined && <OneReport client={client} id={api.id} number={shown} />}
      {api.candidate && shown === api.reports[0]?.id && (
        <section className="adopt" aria-labelledby="adopt-title">
          <h2 id="adopt-title">Is your code up to date?</h2>
          <p>
            {api.candidate.version ? `Version ${api.candidate.version}` : "The new version"} then
            becomes the reference of the next comparisons.
          </p>
          <button
            type="button"
            disabled={adopting.busy}
            onClick={() =>
              void adopting.run(async () => {
                const { api: next, lost } = await client.adopt(api.id);
                onChange(next);
                onTold(
                  lost.length
                    ? `New reference. Removed from what you use, because it does not have them: ${lost.join(", ")}.`
                    : "New reference saved.",
                );
              })
            }
          >
            Make this version the reference
          </button>
          {adopting.error && <Problem>{adopting.error}</Problem>}
        </section>
      )}
      <section aria-labelledby="new-title">
        <h2 id="new-title">Compare a new description</h2>
        <FileField
          label="New description"
          hint={FILE_HINT}
          accept={FILES}
          busy={busy}
          busyText="Comparing with what you use…"
          onFile={(file) =>
            void run(async () => {
              await client.check(api.id, file);
              onTold("");
              onChange(await client.api(api.id));
              window.scrollTo({ top: 0 });
            })
          }
        />
        {error && <Problem>{error}</Problem>}
      </section>
      <section aria-labelledby="mine-title">
        <h2 id="mine-title">What you use</h2>
        <ul className="mine">
          {api.uses.map((use) => (
            <li key={`${use.method} ${use.path}`}>
              <code>
                <b>{use.method.toUpperCase()}</b> {use.path}
              </code>{" "}
              <span className="hint">
                {use.sends.length
                  ? plural(use.sends.length, "field sent", "fields sent")
                  : "nothing sent"}
                , {plural(use.reads.length, "field read", "fields read")}
              </span>
            </li>
          ))}
        </ul>
        <a className="button" href={writeRoute({ ...route, view: "uses" })}>
          Change what you use
        </a>
      </section>
      {api.reports.length > 1 && (
        <section aria-labelledby="past-title">
          <h2 id="past-title">Past comparisons</h2>
          <ul className="past">
            {api.reports.map((line) => (
              <li key={line.id}>
                <button
                  type="button"
                  className="quiet"
                  aria-pressed={line.id === shown}
                  onClick={() => {
                    setShown(line.id);
                    window.scrollTo({ top: 0 });
                  }}
                >
                  {line.old_version || "?"} → {line.new_version || "?"}, {day(line.created_at)}
                </button>{" "}
                <Result line={line} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

export function Result({ line }: { line: ReportLine }) {
  const { verdict, breaks, checks } = line;
  const text =
    verdict === "breaks"
      ? `${breaks} ${breaks > 1 ? "break" : "breaks"}`
      : verdict === "check"
        ? `${checks} to check`
        : "nothing breaks";
  return <span className={`result ${verdict}`}>{text}</span>;
}

function OneReport({ client, id, number }: { client: Client; id: string; number: number }) {
  const load = useCallback(
    (signal: AbortSignal) => client.report(id, number, signal),
    [client, id, number],
  );
  const { data, error } = useData<Report>(load);
  if (error) return <Problem>{error}</Problem>;
  return data ? <ReportView content={data.content} /> : <p role="status">Reading the report…</p>;
}

function Settings({
  api,
  client,
  apiUrl,
  onChange,
  onTold,
  back,
}: {
  api: Api;
  client: Client;
  apiUrl: string;
  onChange: (api: Api) => void;
  onTold: (text: string) => void;
  back: string;
}) {
  const [token, setToken] = useState("");
  const { busy, error, run } = useAction();
  const replacing = useAction();
  const command = useMemo(
    () =>
      `curl --fail-with-body --data-binary @openapi.json \\\n` +
      `  --header "Authorization: Bearer $ACCROC_TOKEN" \\\n` +
      `  --header "Content-Type: application/octet-stream" \\\n` +
      `  "${apiUrl || window.location.origin}/api/accroc/push?strict=true"`,
    [apiUrl],
  );
  return (
    <details className="settings">
      <summary>Settings: pipeline, reference, deletion</summary>
      {api.reference && (
        <>
          <h3>From a pipeline</h3>
          <p>
            Accroc fetches no address: your pipeline sends the description, every night for example.
            The answer is the report as text, and the command fails when something breaks for you.
          </p>
          <pre tabIndex={0}>{command}</pre>
          {token && (
            <p className="told">
              Token, shown only once: <code className="secret">{token}</code>{" "}
              <Copy text={token} label="Copy the token" />
            </p>
          )}
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                setToken((await client.createToken(api.id)).token);
                onChange({ ...api, has_token: true });
              })
            }
          >
            {api.has_token ? "Replace the token" : "Create a token"}
          </button>
          {api.has_token && (
            <button
              type="button"
              className="quiet"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  await client.deleteToken(api.id);
                  setToken("");
                  onChange({ ...api, has_token: false });
                })
              }
            >
              Remove the token
            </button>
          )}
          {error && <Problem>{error}</Problem>}
          <h3>Reference</h3>
          <p>
            {api.reference.title} {api.reference.version},{" "}
            {plural(api.reference.operations, "operation")}, received on{" "}
            {day(api.reference.received_at)}.
          </p>
          <FileField
            label="Replace the reference"
            hint={FILE_HINT}
            accept={FILES}
            busy={replacing.busy}
            busyText="Reading the description…"
            onFile={(file) =>
              void replacing.run(async () => {
                const { api: next, lost } = await client.putReference(api.id, file);
                onChange(next);
                onTold(
                  lost.length
                    ? `New reference. Removed from what you use, because it does not have them: ${lost.join(", ")}.`
                    : "New reference saved.",
                );
              })
            }
          />
          {replacing.error && <Problem>{replacing.error}</Problem>}
        </>
      )}
      <h3>Deletion</h3>
      <Delete
        label="Stop following this API"
        warning="Its descriptions, what you use of it and its reports will be deleted."
        onDelete={async () => {
          await client.deleteApi(api.id);
          window.location.hash = back;
        }}
      />
    </details>
  );
}
