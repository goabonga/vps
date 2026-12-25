// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useMemo, useState } from "react";

import type { Api, Client, Fields, Operation, Scalar, Use } from "./client";
import { heldBy, type Node, placeName, toggle, treeOf } from "./fields";
import { HarError, matchOperations, MAX_HAR_BYTES, merged, readHar, usageOf } from "./har";
import { plural } from "./text";
import { FileField, Problem } from "./ui";
import { useAction } from "./useAction";
import { useData } from "./useData";

const keyOf = (one: { method: string; path: string }) => `${one.method} ${one.path}`;
const MAX_USES = 200;
const MAX_LISTED = 80;

/** Where the team says what it uses: by hand, or from a recording. */
export function UsesEditor({
  api,
  client,
  onSaved,
}: {
  api: Api;
  client: Client;
  onSaved: (api: Api) => void;
}) {
  const load = useCallback(
    (signal: AbortSignal) => client.operations(api.id, signal),
    [client, api.id],
  );
  const { data, error } = useData(load);
  const [uses, setUses] = useState(() => new Map(api.uses.map((use) => [keyOf(use), use])));
  // Shown before the others. Not the ones ticked since: the line would leave the pointer.
  const [first, setFirst] = useState(() => new Set(uses.keys()));
  const [opened, setOpened] = useState("");
  const [search, setSearch] = useState("");
  const saving = useAction();
  const reading = useAction();
  const [told, setTold] = useState("");

  const change = (operation: Operation, use: Use | null) => {
    setUses((before) => {
      const after = new Map(before);
      if (use) after.set(keyOf(operation), use);
      else after.delete(keyOf(operation));
      return after;
    });
  };

  if (error) return <Problem>{error}</Problem>;
  if (!data) return <p role="status">Reading the description…</p>;

  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const listed = data.operations
    .filter((one) => {
      const text = `${one.method} ${one.path} ${one.summary}`.toLowerCase();
      return words.every((word) => text.includes(word));
    })
    .sort((one, other) => Number(first.has(keyOf(other))) - Number(first.has(keyOf(one))));

  const readRecording = (file: File) =>
    reading.run(async () => {
      setTold("");
      if (file.size > MAX_HAR_BYTES) throw new HarError("This recording is larger than 80 MB.");
      const found = matchOperations(readHar(await file.text()), data.operations, data.servers);
      if (!found.matched.length) {
        throw new HarError("No call of this recording matches this API.");
      }
      const next = new Map(uses);
      for (const one of found.matched.slice(0, MAX_USES)) {
        const { method, path } = one.operation;
        const fields = await client.fields(api.id, method, path);
        const key = keyOf(one.operation);
        next.set(key, merged(next.get(key), usageOf(one, fields)));
      }
      setUses(next);
      setFirst(new Set(next.keys()));
      const calls = found.matched.reduce((sum, one) => sum + one.entries.length, 0);
      setTold(
        `${plural(calls, "call")} recognised in ${plural(found.matched.length, "operation")}, ` +
          `${plural(found.others, "other call")} left aside. ` +
          "Now untick the received fields that your code does not read.",
      );
    });

  return (
    <div className="uses">
      <FileField
        label="Start from a recording (HAR)"
        hint={
          "Exported from the Network tab of the browser or from a proxy. It is read in your " +
          "browser and is not sent: only the field names and the listed values that the " +
          "description already has leave it. It says what you received, not what your code reads."
        }
        accept=".har,application/json"
        busy={reading.busy}
        busyText="Reading the recording…"
        onFile={(file) => void readRecording(file)}
      />
      {reading.error && <Problem>{reading.error}</Problem>}
      {told && (
        <p className="told" role="status">
          {told}
        </p>
      )}

      <label htmlFor="search">Or choose by hand</label>
      <input
        id="search"
        type="search"
        placeholder="Search for an operation"
        value={search}
        onChange={(event) => setSearch(event.target.value)}
      />
      <ul className="operations">
        {listed.slice(0, MAX_LISTED).map((operation) => {
          const key = keyOf(operation);
          const use = uses.get(key);
          const isOpen = opened === key;
          return (
            <li key={key} className={use ? "chosen" : ""}>
              <div className="operation">
                <label>
                  <input
                    type="checkbox"
                    checked={Boolean(use)}
                    onChange={(event) => {
                      const { method, path } = operation;
                      const empty = { method, path, sends: [], reads: [], values: {} };
                      change(operation, event.target.checked ? empty : null);
                      setOpened(event.target.checked ? key : "");
                    }}
                  />
                  <code>
                    <b>{operation.method.toUpperCase()}</b> {operation.path}
                  </code>
                  <span className="hint">{operation.summary}</span>
                </label>
                {use && (
                  <button
                    type="button"
                    className="quiet"
                    aria-expanded={isOpen}
                    onClick={() => setOpened(isOpen ? "" : key)}
                  >
                    {plural(use.sends.length + use.reads.length, "field")}{" "}
                    <span className="sr">of {key}</span>
                  </button>
                )}
              </div>
              {use && isOpen && (
                <FieldsPicker
                  api={api}
                  client={client}
                  use={use}
                  onChange={(next) => change(operation, next)}
                />
              )}
            </li>
          );
        })}
      </ul>
      {listed.length > MAX_LISTED && (
        <p className="hint">
          {plural(listed.length - MAX_LISTED, "other operation")}: narrow the search.
        </p>
      )}
      {!listed.length && <p>No operation matches.</p>}
      <div className="save">
        <button
          type="button"
          disabled={saving.busy || !uses.size}
          onClick={() =>
            void saving.run(async () => onSaved(await client.putUses(api.id, [...uses.values()])))
          }
        >
          Save {plural(uses.size, "operation")}
        </button>
        {saving.error && <Problem>{saving.error}</Problem>}
      </div>
    </div>
  );
}

function FieldsPicker({
  api,
  client,
  use,
  onChange,
}: {
  api: Api;
  client: Client;
  use: Use;
  onChange: (use: Use) => void;
}) {
  const { method, path } = use;
  const load = useCallback(
    (signal: AbortSignal) => client.fields(api.id, method, path, signal),
    [client, api.id, method, path],
  );
  const { data, error } = useData<Fields>(load);
  const trees = useMemo(
    () => data && { sends: treeOf(data.sends), reads: treeOf(data.reads) },
    [data],
  );
  if (error) return <Problem>{error}</Problem>;
  if (!trees || !data) return <p role="status">Reading the fields…</p>;

  const side = (name: "sends" | "reads", title: string, none: string) => {
    const used = new Set(use[name]);
    return (
      <fieldset>
        <legend>{title}</legend>
        {trees[name].map((root) => (
          <div key={root.address}>
            <h3>{placeName(root.address)}</h3>
            {!root.children.length && <p className="hint">No field described.</p>}
            <Branches
              nodes={root.children}
              used={used}
              values={use.values}
              onToggle={(address) => {
                const next = [...toggle(used, address)].sort();
                onChange({ ...use, [name]: next });
              }}
              onValues={
                name === "sends"
                  ? (address, list) => {
                      const values = { ...use.values, [address]: list };
                      if (!list.length) delete values[address];
                      onChange({ ...use, values });
                    }
                  : undefined
              }
            />
          </div>
        ))}
        {!trees[name].length && <p className="hint">{none}</p>}
      </fieldset>
    );
  };

  return (
    <div className="picker">
      {side("sends", "What you send", "Nothing but the address.")}
      {side("reads", "What your code reads", "No answer described.")}
      {data.partial && (
        <p className="hint">Only the first 1,500 fields, the least nested, are shown.</p>
      )}
    </div>
  );
}

function Branches({
  nodes,
  used,
  values,
  onToggle,
  onValues,
}: {
  nodes: Node[];
  used: Set<string>;
  values: Use["values"];
  onToggle: (address: string) => void;
  onValues?: ((address: string, list: Scalar[]) => void) | undefined;
}) {
  return (
    <ul className="branches">
      {nodes.map((node) => (
        <Branch key={node.address} {...{ node, used, values, onToggle, onValues }} />
      ))}
    </ul>
  );
}

function Branch({
  node,
  used,
  values,
  onToggle,
  onValues,
}: {
  node: Node;
  used: Set<string>;
  values: Use["values"];
  onToggle: (address: string) => void;
  onValues?: ((address: string, list: Scalar[]) => void) | undefined;
}) {
  const inside = [...used].filter((one) => one.startsWith(`${node.address}/`)).length;
  const [open, setOpen] = useState(inside > 0);
  const held = heldBy(used, node.address);
  const checked = held || used.has(node.address);
  const sent = values[node.address] ?? [];
  return (
    <li>
      <label>
        <input
          type="checkbox"
          checked={checked}
          disabled={held}
          ref={(box) => {
            if (box) box.indeterminate = !checked && inside > 0;
          }}
          onChange={() => onToggle(node.address)}
        />
        <code>{node.name}</code>
        <span className="hint">
          {node.type}
          {node.required && onValues && ", required"}
          {node.children.length > 0 && checked && !held && ": the whole object"}
        </span>
      </label>
      {node.children.length > 0 && (
        <button type="button" className="quiet" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Fold" : plural(node.children.length, "field")}{" "}
          <span className="sr">of {node.name}</span>
        </button>
      )}
      {onValues && used.has(node.address) && node.values.length > 0 && (
        <div className="values" role="group" aria-label={`Values sent in ${node.name}`}>
          <span className="hint">Only:</span>
          {node.values.map((one) => (
            <label key={String(one)}>
              <input
                type="checkbox"
                checked={sent.includes(one)}
                onChange={() =>
                  onValues(
                    node.address,
                    sent.includes(one) ? sent.filter((other) => other !== one) : [...sent, one],
                  )
                }
              />
              <code>{String(one)}</code>
            </label>
          ))}
        </div>
      )}
      {open && node.children.length > 0 && (
        <Branches nodes={node.children} {...{ used, values, onToggle, onValues }} />
      )}
    </li>
  );
}
