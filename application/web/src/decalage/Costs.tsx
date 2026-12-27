// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Costs } from "./analyse";
import { type Energies, OPTIONS, type Option, type Prices } from "./tariff";
import { OPTION_MEANINGS, OPTION_NAMES, cent, change, count, euro, price } from "./words";

const MISSING: Record<Option, string> = {
  base: "The regulated tariff no longer offers it at this power.",
  dual: "",
  tempo: "This tariff starts at 6 kVA.",
};

/** What each option costs, before and after the habits move. */
export function CostBars({
  before,
  after,
  moved,
}: {
  before: Costs;
  after: Costs;
  moved: boolean;
}) {
  const most = Math.max(1, ...OPTIONS.flatMap((one) => [before[one] ?? 0, after[one] ?? 0]));
  const bar = (value: number, kind: string, label: string) => (
    <div className="bar-row">
      <span className={`bar ${kind}`} style={{ width: `${(value / most) * 78}%` }} />
      <span className="bar-value">
        <span className="sr-only">{label}: </span>
        {euro(value)}
      </span>
    </div>
  );
  return (
    <div className="bars">
      {moved && (
        <p className="legend">
          <span className="key before" /> as it was
          <span className="key after" /> with the habits moved
        </p>
      )}
      <dl>
        {OPTIONS.map((option) => {
          const [now, then] = [before[option], after[option]];
          return (
            <div key={option} className="bar-group" data-testid={`cost-${option}`}>
              <dt>
                {" "}
                <span lang="fr">{OPTION_NAMES[option]}</span>{" "}
                <small>{OPTION_MEANINGS[option]}</small>{" "}
              </dt>
              <dd>
                {now === null || then === null ? (
                  <p className="note">{MISSING[option]}</p>
                ) : (
                  <>
                    {bar(now, "before", "as it was")}
                    {moved && bar(then, "after", "with the habits moved")}
                    {moved && <p className="bar-change">{change(then - now)}</p>}
                  </>
                )}
              </dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
}

type Line = [label: string, wh: number, unit: number];

function linesOf(option: Option, prices: Prices, energies: Energies): Line[] {
  if (option === "base") return [["Every hour", energies.total, prices.base?.kwh ?? 0]];
  if (option === "dual") {
    return [
      ["Peak hours", energies.peak, prices.dual.peak],
      ["Off-peak hours", energies.off, prices.dual.off],
    ];
  }
  return ["Blue", "White", "Red"].flatMap((colour, index): Line[] => [
    [`${colour}, peak`, energies.tempo[index * 2]!, prices.tempo?.kwh[index * 2] ?? 0],
    [`${colour}, off-peak`, energies.tempo[index * 2 + 1]!, prices.tempo?.kwh[index * 2 + 1] ?? 0],
  ]);
}

/** Each amount, so that anybody can count it again. */
export function CostTable({
  prices,
  energies,
  costs,
  label,
}: {
  label: string;
  prices: Prices;
  energies: Energies;
  costs: Costs;
}) {
  const days = energies.slots / 48;
  return (
    <div className="scroll" tabIndex={0} role="region" aria-label={label}>
      <table>
        <thead>
          <tr>
            <th scope="col">Period</th>
            <th scope="col">Energy</th>
            <th scope="col">Price</th>
            <th scope="col">Amount</th>
          </tr>
        </thead>
        {OPTIONS.map((option) => {
          const subscription = prices[option]?.subscription;
          if (subscription === undefined || costs[option] === null) return null;
          return (
            <tbody key={option}>
              <tr>
                <th scope="rowgroup" colSpan={4} lang="fr">
                  {OPTION_NAMES[option]}
                </th>
              </tr>
              {linesOf(option, prices, energies).map(([label, wh, unit]) => (
                <tr key={label}>
                  <td>{label}</td>
                  <td>{count(wh / 1000)} kWh</td>
                  <td>{price(unit)}</td>
                  <td>{cent((wh / 1000) * unit)}</td>
                </tr>
              ))}
              <tr>
                <td>Subscription</td>
                <td>{count(days)} days</td>
                <td>{cent(subscription)} a year</td>
                <td>{cent((subscription * days) / 365)}</td>
              </tr>
              <tr className="total">
                <td colSpan={3}>Total</td>
                <td>{cent(costs[option])}</td>
              </tr>
            </tbody>
          );
        })}
      </table>
    </div>
  );
}
