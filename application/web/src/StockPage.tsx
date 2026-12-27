// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import { type Hold, type Item, newId, type Reason } from "./client";
import { full, long } from "./days";
import { link, loanLink } from "./route";
import type { ScreenProps } from "./ShedPage";
import { Problem, Shelf, Stepper, Title, Why } from "./ui";
import { useAction } from "./useAction";
import { REASONS } from "./words";

export function StockPage(props: ScreenProps) {
  const { shed, shedKey } = props;
  const crates = shed.items.some((item) => item.crates.length > 0);
  return (
    <>
      <Title>Equipment</Title>
      {crates && (
        <p>
          <a className="second" href={link(shedKey, "labels")}>
            Print the labels
          </a>
        </p>
      )}
      <ul className="items stock">
        {shed.items.map((item) => (
          <ItemCard key={item.id} {...props} item={item} />
        ))}
      </ul>
      <ItemForm {...props} />
      <Settings {...props} />
    </>
  );
}

function ItemCard(props: ScreenProps & { item: Item }) {
  const { item, shedKey } = props;
  const taken = item.taken.reduce((sum, one) => sum + one.quantity, 0);
  const here = Math.max(0, item.stock - taken);
  return (
    <li>
      <h2>{item.name}</h2>
      <p className="number">
        <strong>{here}</strong> <span>free today of {item.stock}</span>
      </p>
      <Shelf stock={item.stock} free={here} why={item.taken} />
      {item.taken.length > 0 && <Why why={item.taken} href={(loan) => loanLink(shedKey, loan)} />}
      {item.holds.map((hold) => (
        <HoldRow key={`${hold.id}-${hold.quantity}`} {...props} hold={hold} />
      ))}
      <details>
        <summary>Put aside</summary>
        <HoldForm key={item.holds.length} {...props} />
      </details>
      <details>
        <summary>Labels, name and quantity</summary>
        <Crates {...props} />
        <ItemForm key={`${item.name}-${item.stock}`} {...props} />
      </details>
    </li>
  );
}

function HoldRow({ hold, call, reload }: ScreenProps & { hold: Hold }) {
  const [quantity, setQuantity] = useState(hold.quantity);
  const { busy, error, run } = useAction();
  const lift = (gone: boolean) =>
    void run(async () => {
      try {
        await call("POST", `/holds/${hold.id}/lift`, { held: hold.quantity, quantity, gone });
      } finally {
        await reload();
      }
    });
  return (
    <div className="hold">
      <p>
        <strong>
          {REASONS[hold.reason]}: {hold.quantity}
        </strong>
        {hold.until && ` · ready on ${long(hold.until)}`}
        {hold.note && <span> · {hold.note}</span>}
      </p>
      <Stepper label="to take back" value={quantity} max={hold.quantity} onChange={setQuantity} />
      <div className="buttons">
        <button className="second" disabled={busy || quantity === 0} onClick={() => lift(false)}>
          {hold.reason === "missing" ? "Found" : "Good again"}
        </button>
        <button className="danger" disabled={busy || quantity === 0} onClick={() => lift(true)}>
          Lost for good
        </button>
      </div>
      {error && <Problem>{error}</Problem>}
    </div>
  );
}

function HoldForm({ item, shed, call, reload }: ScreenProps & { item: Item }) {
  const [id] = useState(newId);
  const [quantity, setQuantity] = useState(1);
  const [reason, setReason] = useState<Reason>("dirty");
  const [until, setUntil] = useState("");
  const [note, setNote] = useState("");
  const { busy, error, run } = useAction();
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void run(async () => {
          const body = { id, item_id: item.id, quantity, reason, until: until || null, note };
          await call("POST", "/holds", body);
          await reload();
        });
      }}
    >
      <Stepper label="to put aside" value={quantity} max={item.stock} onChange={setQuantity} />
      <label>
        Why
        <select value={reason} onChange={(event) => setReason(event.target.value as Reason)}>
          {Object.entries(REASONS).map(([value, text]) => (
            <option key={value} value={value}>
              {text}
            </option>
          ))}
        </select>
      </label>
      <label>
        Ready on <small>(if you know)</small>
        <input
          type="date"
          min={shed.today}
          value={until}
          onChange={(event) => setUntil(event.target.value)}
        />
      </label>
      <label>
        Note <small>(optional)</small>
        <input maxLength={200} value={note} onChange={(event) => setNote(event.target.value)} />
      </label>
      {error && <Problem>{error}</Problem>}
      <button className="second" disabled={busy || quantity === 0}>
        Put aside
      </button>
    </form>
  );
}

function Crates({ item, call, reload }: ScreenProps & { item: Item }) {
  const [label, setLabel] = useState("");
  const { busy, error, run } = useAction();
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void run(async () => {
          await call("POST", `/items/${item.id}/crates`, { label });
          setLabel("");
          await reload();
        });
      }}
    >
      <ul className="crates">
        {item.crates.map((crate) => (
          <li key={crate.id}>
            {crate.label}{" "}
            <button
              type="button"
              className="link"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  await call("DELETE", `/crates/${crate.id}`);
                  await reload();
                })
              }
            >
              Remove<span className="unseen"> the label {crate.label}</span>
            </button>
          </li>
        ))}
      </ul>
      <label>
        A crate, a trolley or a bag to label
        <input
          required
          maxLength={40}
          value={label}
          placeholder="Trolley C · 50 chairs"
          onChange={(event) => setLabel(event.target.value)}
        />
      </label>
      {error && <Problem>{error}</Problem>}
      <button className="second" disabled={busy}>
        Add the label
      </button>
    </form>
  );
}

/** Adds an item, or changes one. */
function ItemForm({ item, call, reload }: ScreenProps & { item?: Item }) {
  const [name, setName] = useState(item?.name ?? "");
  const [stock, setStock] = useState(item?.stock ?? 1);
  const { busy, error, run } = useAction();
  return (
    <form
      className={item ? undefined : "panel"}
      onSubmit={(event) => {
        event.preventDefault();
        void run(async () => {
          await call(item ? "PUT" : "POST", item ? `/items/${item.id}` : "/items", { name, stock });
          if (!item) {
            setName("");
            setStock(1);
          }
          await reload();
        });
      }}
    >
      {!item && <h2>Add equipment</h2>}
      <label>
        Name
        <input
          required
          maxLength={80}
          value={name}
          placeholder="Benches, display panels…"
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <div className="field">
        <span>How many the shed owns, wherever they are and in any state</span>
        <Stepper label="owned" value={stock} max={100_000} tens onChange={setStock} />
      </div>
      {error && <Problem>{error}</Problem>}
      <div className="buttons">
        <button className="second" disabled={busy}>
          {item ? "Save" : "Add"}
        </button>
        {item && (
          <button
            type="button"
            className="danger"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                await call("DELETE", `/items/${item.id}`);
                await reload();
              })
            }
          >
            Delete
          </button>
        )}
      </div>
    </form>
  );
}

function Settings({ shed, shedKey, call }: ScreenProps) {
  const [copied, setCopied] = useState(false);
  const [sure, setSure] = useState(false);
  const { busy, error, run } = useAction();
  const address = location.href.split("#")[0] + link(shedKey, "today");
  return (
    <details className="panel">
      <summary>The link, and how to erase</summary>
      <p>
        This link is the only key of the shed. Only give it to who keeps the counter: it can do
        everything. Once lost, it cannot be found again.
      </p>
      <label>
        The link of the shed
        <input readOnly value={address} onFocus={(event) => event.target.select()} />
      </label>
      <button
        className="second"
        onClick={() =>
          void run(() => navigator.clipboard.writeText(address).then(() => setCopied(true)))
        }
      >
        {copied ? "Copied" : "Copy the link"}
      </button>
      <p className="hint">
        If nobody opens it before, everything can be erased from {full(shed.deleted_on)}.
      </p>
      {error && <Problem>{error}</Problem>}
      <button
        className="danger"
        disabled={busy}
        onClick={() =>
          sure
            ? void run(async () => {
                await call("DELETE", "/shed");
                location.hash = "#/";
              })
            : setSure(true)
        }
      >
        {sure ? "Yes, erase everything now" : "Erase the shed"}
      </button>
    </details>
  );
}
