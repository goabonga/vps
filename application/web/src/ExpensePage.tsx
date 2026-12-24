// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useState } from "react";

import type { Client, Year } from "./client";
import { day, euros } from "./format";
import { link } from "./route";
import { SplitTable } from "./SplitTable";
import { Confirm, Field, Loaded, Problem } from "./ui";
import { useAction, useData } from "./useData";
import { PART } from "./words";

export function ExpensePage({
  client,
  secret,
  id,
  editor,
  changed,
}: {
  client: Client;
  secret: string;
  id: string;
  editor: boolean;
  changed: () => void;
}) {
  const data = useData(useCallback(() => client.expense(id), [client, id]));
  const { busy, error, run } = useAction();
  return (
    <Loaded data={data}>
      {(expense) => (
        <section aria-labelledby="expense">
          <h2 id="expense">{expense.label}</h2>
          <p>
            {[
              day(expense.spent_on),
              PART[expense.part],
              expense.company,
              expense.paper && `paper: ${expense.paper}`,
            ]
              .filter(Boolean)
              .join(", ")}
          </p>
          <SplitTable expense={expense} />
          <Problem code={error} />
          <div className="actions screen-only">
            <button type="button" onClick={() => window.print()}>
              Print
            </button>
            <a href={link(secret, "expenses")}>All the expenses</a>
            {editor && (
              <Confirm
                label="Delete"
                question="Delete this expense and how it was shared?"
                busy={busy}
                onConfirm={() =>
                  run(async () => {
                    await client.deleteExpense(id);
                    changed();
                    window.location.hash = link(secret, "expenses");
                  })
                }
              />
            )}
          </div>
        </section>
      )}
    </Loaded>
  );
}

function Statement({ year, secret }: { year: Year; secret: string }) {
  const [chosen, setChosen] = useState("");
  const lot = year.lots.find((one) => String(one.id) === chosen);
  return (
    <section aria-labelledby="year">
      <h2 id="year">
        {lot ? `${lot.name}, ` : "Each lot, "}
        {year.year}
      </h2>
      <div className="screen-only">
        <Field label="Show">
          {(props) => (
            <select {...props} value={chosen} onChange={(event) => setChosen(event.target.value)}>
              <option value="">All the lots</option>
              {year.lots.map((one) => (
                <option key={one.id} value={one.id}>
                  {one.name}
                </option>
              ))}
            </select>
          )}
        </Field>
      </div>
      <div className="scroll" tabIndex={0} role="region" aria-label="Table of the year">
        <table className="matrix">
          <thead>
            <tr>
              <th scope="col">Expense</th>
              <th scope="col">Amount</th>
              {year.lots
                .filter((one) => !lot || one === lot)
                .map((one) => (
                  <th key={one.id} scope="col">
                    {one.name}
                  </th>
                ))}
            </tr>
          </thead>
          <tbody>
            {year.expenses.map((expense) => (
              <tr key={expense.id}>
                <th scope="row">
                  <a href={link(secret, "expense", expense.id)}>{expense.label}</a>
                  <small>
                    {day(expense.spent_on)}, {expense.key_name}
                  </small>
                </th>
                <td>{euros(expense.cents)}</td>
                {year.lots
                  .filter((one) => !lot || one === lot)
                  .map((one) => (
                    <td key={one.id}>{euros(expense.parts[one.id] ?? 0)}</td>
                  ))}
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">Total</th>
              <td>{euros(year.cents)}</td>
              {year.lots
                .filter((one) => !lot || one === lot)
                .map((one) => (
                  <td key={one.id}>{euros(one.cents)}</td>
                ))}
            </tr>
          </tfoot>
        </table>
      </div>
      <p className="hint">
        Calendar year, only the expenses noted here. This is neither a statement of charges nor a
        call for funds.
      </p>
      <p className="actions screen-only">
        <button type="button" onClick={() => window.print()}>
          Print
        </button>
        <a href={link(secret, "expenses")}>All the expenses</a>
      </p>
    </section>
  );
}

export function YearPage({
  client,
  secret,
  year,
}: {
  client: Client;
  secret: string;
  year: number;
}) {
  const data = useData(useCallback(() => client.year(year), [client, year]));
  return <Loaded data={data}>{(value) => <Statement year={value} secret={secret} />}</Loaded>;
}
