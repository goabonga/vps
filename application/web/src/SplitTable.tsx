// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Explained } from "./client";
import { euros, whole } from "./format";

/** The rule with the numbers of this expense, so that anybody can do it again by hand. */
export function SplitTable({ expense }: { expense: Explained }) {
  const { cents, total, left, parts } = expense;
  const amount = Math.abs(cents);
  const kept = amount - left;
  return (
    <div className="split">
      <table>
        <caption>
          {euros(cents)} by “{expense.key_name}”, {whole(total)} shares in all
        </caption>
        <thead>
          <tr>
            <th scope="col">Lot</th>
            <th scope="col">Shares</th>
            <th scope="col">Whole cents</th>
            <th scope="col">Remainder cut</th>
            <th scope="col">Extra cent</th>
            <th scope="col">Owes</th>
          </tr>
        </thead>
        <tbody>
          {parts.map((part) => (
            <tr key={part.lot} className={part.extra ? "extra" : undefined}>
              <th scope="row">{part.name}</th>
              <td data-label="Shares">{whole(part.share)}</td>
              <td data-label="Whole cents">{whole(Math.abs(part.cents) - Number(part.extra))}</td>
              <td data-label="Remainder cut">
                {part.remainder ? `${whole(part.remainder)} / ${whole(total)}` : "0"}
              </td>
              <td data-label="Extra cent">{part.extra ? "+ 1" : ""}</td>
              <td data-label="Owes">
                <strong>{euros(part.cents)}</strong>
              </td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row">Sum</th>
            <td data-label="Shares">{whole(total)}</td>
            <td data-label="Whole cents">{whole(kept)}</td>
            <td />
            <td data-label="Extra cent">{left ? `+ ${left}` : ""}</td>
            <td data-label="Owes">
              <strong>{euros(parts.reduce((sum, part) => sum + part.cents, 0))}</strong>
            </td>
          </tr>
        </tfoot>
      </table>
      <details>
        <summary>Do the calculation again by hand</summary>
        <ol>
          <li>
            For each lot: {whole(amount)} cents × its shares ÷ {whole(total)}. Keep the whole cents,
            put the remainder aside.
          </li>
          <li>
            The cents kept make {whole(kept)}.{" "}
            {left
              ? `${left} ${left > 1 ? "are" : "is"} missing: one for each lot, from the largest remainder down.`
              : "None is missing."}
          </li>
          <li>Between equal remainders, the first in the list of the lots is served first.</li>
        </ol>
        <p className="hint">
          We found no text that sets a rounding rule: this one is ours, always the same. No lot is a
          whole cent away from its exact share.
        </p>
      </details>
    </div>
  );
}
