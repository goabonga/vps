// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Loan } from "./client";
import { long, period, short, since } from "./days";
import { link, loanLink } from "./route";
import type { ScreenProps } from "./ShedPage";
import { Title } from "./ui";
import { STATES } from "./words";

export function Phone({ loan }: { loan: Loan }) {
  if (!loan.phone) {
    return null;
  }
  return (
    <a className="phone" href={`tel:${loan.phone.replace(/[^0-9+]/g, "")}`}>
      Call {loan.contact || loan.borrower}
      <small>{loan.phone}</small>
    </a>
  );
}

export function TodayPage({ shed, shedKey, names }: ScreenProps) {
  const { loans, today } = shed;
  const content = (loan: Loan) =>
    loan.lines
      .map(
        (line) =>
          `${loan.state === "closed" ? line.went : line.held || line.asked} × ${names[line.item_id]}`,
      )
      .join(", ");

  const late = loans.filter((loan) => loan.state === "late");
  const leaving = loans.filter((loan) => loan.state === "promised" && loan.first_day <= today);
  const due = loans.filter((loan) => loan.state === "out" && loan.last_day === today);
  const out = loans.filter((loan) => loan.state === "out" && loan.last_day > today);
  const later = loans.filter((loan) => loan.state === "promised" && loan.first_day > today);
  const expired = loans.filter((loan) => loan.state === "expired");
  const over = loans.filter((loan) => loan.state === "closed" || loan.state === "cancelled");

  const row = (loan: Loan, text: string, call = false) => {
    const unsigned = loan.handovers.at(-1)?.signed_at === null;
    return (
      <li key={loan.id}>
        <a className="loan" href={loanLink(shedKey, loan.id)}>
          <strong>{loan.borrower}</strong>
          <span>{content(loan)}</span>
          <span className="when">{text}</span>
          {unsigned && <span className="tag unsigned">To sign</span>}
        </a>
        {call && <Phone loan={loan} />}
      </li>
    );
  };
  const section = (title: string, rows: React.ReactNode[], kind = "") =>
    rows.length > 0 && (
      <section className={kind}>
        <h2>
          {title} <span className="count">{rows.length}</span>
        </h2>
        <ul className="loans">{rows}</ul>
      </section>
    );

  return (
    <>
      <Title>{long(today)}</Title>
      {shed.example && (
        <p className="hint">
          An example: the town, the associations and the people are invented. Try everything, it is
          only yours.
        </p>
      )}
      {section(
        "Promises in danger",
        shed.shortages.map((one) => (
          <li key={one.item_id}>
            <p>
              Short of{" "}
              <strong>
                {one.count} × {names[one.item_id]}
              </strong>{" "}
              from {long(one.first_day)}. Who to warn:
            </p>
            <ul className="loans">
              {loans
                .filter((loan) => one.loans.includes(loan.id))
                .map((loan) => row(loan, period(loan.first_day, loan.last_day), true))}
            </ul>
          </li>
        )),
        "danger",
      )}
      {section(
        "Late",
        late.map((loan) =>
          row(loan, `Expected ${short(loan.last_day)}, late ${since(loan.last_day, today)}`, true),
        ),
        "late",
      )}
      {section(
        "To hand over",
        leaving.map((loan) => row(loan, `Back ${short(loan.last_day)}`)),
      )}
      {section(
        "Back today",
        due.map((loan) => row(loan, "Expected by tonight")),
      )}
      {section(
        "Out",
        out.map((loan) => row(loan, `Back ${short(loan.last_day)}`)),
      )}
      {section(
        "Coming up",
        later.map((loan) => row(loan, period(loan.first_day, loan.last_day))),
      )}
      {section(
        "Nobody came",
        expired.map((loan) => row(loan, period(loan.first_day, loan.last_day))),
      )}
      {over.length > 0 && (
        <details>
          <summary>Over recently ({over.length})</summary>
          <ul className="loans">
            {[...over]
              .reverse()
              .map((loan) =>
                row(loan, `${STATES[loan.state]} · ${period(loan.first_day, loan.last_day)}`),
              )}
          </ul>
        </details>
      )}
      {loans.length === 0 && (
        <div className="empty">
          <p>Nothing is promised nor out.</p>
          <p>
            {shed.items.length === 0 ? (
              <a href={link(shedKey, "stock")}>Fill the shed</a>
            ) : (
              <a href={link(shedKey, "lend")}>Promise some equipment</a>
            )}
          </p>
        </div>
      )}
    </>
  );
}
