// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import type { Client, Shares } from "./client";
import { whole } from "./format";
import { Problem } from "./ui";
import { useAction } from "./useData";

const MAX_LOTS = 50;
const MAX_KEYS = 12;

interface Lot {
  row: number;
  id: number | null;
  name: string;
}
interface Key {
  row: number;
  id: number | null;
  name: string;
  total: string;
  /** By row of a lot. */
  shares: Record<number, string>;
}

function start({ lots, keys }: Shares): { lots: Lot[]; keys: Key[] } {
  return {
    lots: lots.length
      ? lots.map((lot, row) => ({ row, id: lot.id, name: lot.name }))
      : [0, 1].map((row) => ({ row, id: null, name: "" })),
    keys: keys.length
      ? keys.map((key, row) => ({
          row,
          id: key.id,
          name: key.name,
          total: String(key.total),
          shares: Object.fromEntries(key.shares.map((share, index) => [index, String(share)])),
        }))
      : [{ row: 0, id: null, name: "General expenses", total: "1000", shares: {} }],
  };
}

const next = (items: { row: number }[]) => Math.max(-1, ...items.map((item) => item.row)) + 1;

export function SharesPage({
  client,
  shares,
  editor,
  changed,
}: {
  client: Client;
  shares: Shares;
  editor: boolean;
  changed: () => void;
}) {
  const [{ lots, keys }, setValues] = useState(() => start(shares));
  const [saved, setSaved] = useState(false);
  const { busy, error, run } = useAction();
  const set = (some: { lots?: Lot[]; keys?: Key[] }) => {
    setSaved(false);
    setValues((before) => ({ ...before, ...some }));
  };
  const setLot = (row: number, name: string) =>
    set({ lots: lots.map((lot) => (lot.row === row ? { ...lot, name } : lot)) });
  const setKey = (row: number, some: Partial<Key>) =>
    set({ keys: keys.map((key) => (key.row === row ? { ...key, ...some } : key)) });
  const sum = (key: Key) =>
    lots.reduce((total, lot) => total + (Number(key.shares[lot.row]) || 0), 0);

  const save = (event: FormEvent) => {
    event.preventDefault();
    run(async () => {
      await client.writeShares({
        lots: lots.map(({ id, name }) => ({ id, name })),
        keys: keys.map((key) => ({
          id: key.id,
          name: key.name,
          total: Number(key.total),
          shares: lots.map((lot) => Number(key.shares[lot.row]) || 0),
        })),
      });
      // The new lots have a number now: saving again must not make other ones.
      setValues(start(await client.shares()));
      setSaved(true);
      changed();
    });
  };
  const share = { type: "number", inputMode: "numeric", min: 0, max: 10_000_000, step: 1 } as const;

  return (
    <section aria-labelledby="shares">
      <h2 id="shares">The lots and their shares</h2>
      <p>
        Copy the shares (<i lang="fr">tantièmes</i>) of the co-ownership rules (
        <i lang="fr">règlement de copropriété</i>), one column for each key. The total written in
        the rules is the check: while the column does not add up to it, the key shares nothing.
      </p>
      <form onSubmit={save}>
        <fieldset className="plain" disabled={!editor}>
          <div className="scroll" tabIndex={0} role="region" aria-label="Table of the shares">
            <table className="shares">
              <thead>
                <tr>
                  <th scope="col">Lot</th>
                  {keys.map((key, index) => (
                    <th key={key.row} scope="col">
                      <input
                        aria-label={`Name of key ${index + 1}`}
                        required
                        maxLength={80}
                        value={key.name}
                        onChange={(event) => setKey(key.row, { name: event.target.value })}
                      />
                      {editor && keys.length > 1 && (
                        <button
                          type="button"
                          className="remove"
                          aria-label={`Remove the key ${key.name || index + 1}`}
                          onClick={() => set({ keys: keys.filter((one) => one !== key) })}
                        >
                          ×
                        </button>
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {lots.map((lot, index) => (
                  <tr key={lot.row}>
                    <th scope="row">
                      <input
                        aria-label={`Name of lot ${index + 1}`}
                        required
                        maxLength={80}
                        placeholder="1st floor left"
                        value={lot.name}
                        onChange={(event) => setLot(lot.row, event.target.value)}
                      />
                      {editor && lots.length > 1 && (
                        <button
                          type="button"
                          className="remove"
                          aria-label={`Remove the lot ${lot.name || index + 1}`}
                          onClick={() => set({ lots: lots.filter((one) => one !== lot) })}
                        >
                          ×
                        </button>
                      )}
                    </th>
                    {keys.map((key) => (
                      <td key={key.row}>
                        <input
                          {...share}
                          aria-label={`${key.name}, share of ${lot.name || `lot ${index + 1}`}`}
                          value={key.shares[lot.row] ?? ""}
                          placeholder="0"
                          onChange={(event) =>
                            setKey(key.row, {
                              shares: { ...key.shares, [lot.row]: event.target.value },
                            })
                          }
                        />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <th scope="row">Total of the rules</th>
                  {keys.map((key) => (
                    <td key={key.row}>
                      <input
                        {...share}
                        min={1}
                        required
                        aria-label={`Total of ${key.name}`}
                        value={key.total}
                        onChange={(event) => setKey(key.row, { total: event.target.value })}
                      />
                    </td>
                  ))}
                </tr>
                <tr>
                  <th scope="row">Check</th>
                  {keys.map((key) => {
                    const gap = Number(key.total) - sum(key);
                    return (
                      <td key={key.row} className={gap ? "gap" : "right"}>
                        {gap === 0
                          ? "adds up"
                          : gap > 0
                            ? `${whole(gap)} missing`
                            : `${whole(-gap)} too many`}
                      </td>
                    );
                  })}
                </tr>
              </tfoot>
            </table>
          </div>
        </fieldset>
        <Problem code={error} />
        {editor && (
          <p className="actions">
            <button type="submit" className="primary" disabled={busy}>
              Save the lots
            </button>
            <button
              type="button"
              disabled={lots.length >= MAX_LOTS}
              onClick={() => set({ lots: [...lots, { row: next(lots), id: null, name: "" }] })}
            >
              Add a lot
            </button>
            <button
              type="button"
              disabled={keys.length >= MAX_KEYS}
              onClick={() =>
                set({
                  keys: [
                    ...keys,
                    { row: next(keys), id: null, name: "", total: "1000", shares: {} },
                  ],
                })
              }
            >
              Add a key
            </button>
            <span role="status">{saved ? "Saved." : ""}</span>
          </p>
        )}
      </form>
      <p className="hint">
        The order of the lots settles the cents between equal remainders. A change of the shares
        does not change the expenses already shared. A key of its own is for the equipment that some
        lots do not use, such as the lift: the law tells apart{" "}
        <a href="https://www.assemblee-nationale.fr/dyn/14/questions/QANR5L14QE9435.pdf">
          these two kinds of expenses (in French)
        </a>
        .
      </p>
    </section>
  );
}
