// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import type { Client, Coverage, Expense, ExpenseDetails, Explained, Part, Shares } from "./client";
import { PARTS } from "./client";
import { CoverageList } from "./CoverageList";
import { centsOf, day, euros, today, whole } from "./format";
import { link } from "./route";
import { SplitTable } from "./SplitTable";
import { Field, Problem } from "./ui";
import { useAction } from "./useData";
import { PART } from "./words";

/** Two steps: see who owes what and what may still pay for it, then write it down. */
function ExpenseForm({
  client,
  secret,
  shares,
  changed,
}: {
  client: Client;
  secret: string;
  shares: Shares;
  changed: () => void;
}) {
  const usable = shares.keys.filter((key) => key.sum === key.total);
  const [values, setValues] = useState({
    label: "",
    amount: "",
    refund: false,
    spent_on: today(),
    part: "building" as Part,
    key: String(usable[0]?.id ?? ""),
    company: "",
    paper: "",
  });
  const [preview, setPreview] = useState<Explained & { coverage: Coverage }>();
  const { busy, error, run } = useAction();
  const cents = centsOf(values.amount);
  const wrong = values.amount !== "" && !(cents > 0);
  const set = (some: Partial<typeof values>) => {
    // What is shown is always what would be written.
    setPreview(undefined);
    setValues((before) => ({ ...before, ...some }));
  };
  const { label, spent_on, part, company, paper } = values;
  const details: ExpenseDetails = {
    ...{ label, spent_on, part, company, paper },
    cents: values.refund ? -cents : cents,
  };
  const body = { ...details, key: Number(values.key) };

  if (!usable.length) {
    return (
      <p className="nothing">
        To share an expense, you first need the lots and a key whose shares add up to its total:{" "}
        <a href={link(secret, "shares")}>write them</a>.
      </p>
    );
  }
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (cents > 0) {
      run(async () => setPreview(await client.preview(body)));
    }
  };
  return (
    <form className="sheet" onSubmit={submit}>
      <div className="fields">
        <Field label="Expense" wide>
          {(props) => (
            <input
              {...props}
              required
              maxLength={80}
              value={label}
              onChange={(event) => set({ label: event.target.value })}
            />
          )}
        </Field>
        <Field label="Amount in euros" hint={wrong ? "For example 1,284.50." : undefined}>
          {(props) => (
            <input
              {...props}
              required
              inputMode="decimal"
              aria-invalid={wrong}
              value={values.amount}
              onChange={(event) => set({ amount: event.target.value })}
            />
          )}
        </Field>
        <Field label="Date">
          {(props) => (
            <input
              {...props}
              type="date"
              required
              min="1900-01-01"
              max="2100-12-31"
              value={spent_on}
              onChange={(event) => set({ spent_on: event.target.value })}
            />
          )}
        </Field>
        <Field label="Shared by">
          {(props) => (
            <select
              {...props}
              value={values.key}
              onChange={(event) => set({ key: event.target.value })}
            >
              {usable.map((key) => (
                <option key={key.id} value={key.id}>
                  {key.name} ({whole(key.total)})
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="For which part">
          {(props) => (
            <select
              {...props}
              value={part}
              onChange={(event) => set({ part: event.target.value as Part })}
            >
              {PARTS.map((one) => (
                <option key={one} value={one}>
                  {PART[one]}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Company">
          {(props) => (
            <input
              {...props}
              maxLength={120}
              value={company}
              onChange={(event) => set({ company: event.target.value })}
            />
          )}
        </Field>
        <Field label="Where the invoice is">
          {(props) => (
            <input
              {...props}
              maxLength={120}
              value={paper}
              onChange={(event) => set({ paper: event.target.value })}
            />
          )}
        </Field>
        <label className="wide">
          <input
            type="checkbox"
            checked={values.refund}
            onChange={(event) => set({ refund: event.target.checked })}
          />
          This is a refund, to give back to the lots
        </label>
      </div>
      <Problem code={error} />
      <p className="actions">
        <button type="submit" className={preview ? undefined : "primary"} disabled={busy}>
          See who owes what
        </button>
      </p>
      {preview && (
        <div className="preview" role="status">
          {preview.coverage.works.length > 0 && !values.refund && (
            <div className="warning">
              <h3>Before paying: a guarantee still runs</h3>
              <CoverageList coverage={preview.coverage} secret={secret} />
            </div>
          )}
          <SplitTable expense={preview} />
          <p className="actions">
            <button
              type="button"
              className="primary"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await client.addExpense(body);
                  changed();
                })
              }
            >
              Save this sharing
            </button>
          </p>
        </div>
      )}
    </form>
  );
}

export function ExpensesPage({
  client,
  secret,
  shares,
  expenses,
  editor,
  changed,
}: {
  client: Client;
  secret: string;
  shares: Shares;
  expenses: Expense[];
  editor: boolean;
  changed: () => void;
}) {
  const [adding, setAdding] = useState(false);
  const years = [...new Set(expenses.map((expense) => expense.spent_on.slice(0, 4)))];
  return (
    <section aria-labelledby="expenses">
      <h2 id="expenses">The expenses, shared to the exact cent</h2>
      {editor &&
        (adding ? (
          <ExpenseForm
            client={client}
            secret={secret}
            shares={shares}
            changed={() => {
              setAdding(false);
              changed();
            }}
          />
        ) : (
          <p className="actions">
            <button type="button" className="primary" onClick={() => setAdding(true)}>
              Share an expense
            </button>
          </p>
        ))}
      {!expenses.length && <p className="nothing">No expense noted.</p>}
      {years.map((year) => {
        const own = expenses.filter((expense) => expense.spent_on.startsWith(year));
        return (
          <section key={year} className="year">
            <h3>
              {year} <span>{euros(own.reduce((sum, one) => sum + one.cents, 0))}</span>
            </h3>
            <p>
              <a href={link(secret, "year", year)}>What each lot owes for {year}</a>
            </p>
            <ul className="expenses">
              {own.map((expense) => (
                <li key={expense.id}>
                  <a href={link(secret, "expense", expense.id)}>{expense.label}</a>
                  <small>
                    {day(expense.spent_on)}, {expense.key_name}
                  </small>
                  <strong>{euros(expense.cents)}</strong>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </section>
  );
}
