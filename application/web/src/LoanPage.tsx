// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

import { type Handover, type Loan, newId } from "./client";
import { clock, long, period, since } from "./days";
import { link } from "./route";
import type { ScreenProps } from "./ShedPage";
import { SignForm } from "./SignForm";
import { Phone } from "./TodayPage";
import { Problem, Stepper, Title } from "./ui";
import { useAction } from "./useAction";
import { counted, STATES } from "./words";

type Props = ScreenProps & { loan: Loan };

export function LoanPage(props: ScreenProps & { id: string }) {
  const { shed, shedKey, id } = props;
  const loan = shed.loans.find((one) => one.id === id);
  if (!loan) {
    return (
      <>
        <Title>This loan is no longer here</Title>
        <a href={link(shedKey, "today")}>Back to today</a>
      </>
    );
  }
  const last = loan.handovers.at(-1);
  const late = loan.state === "late" ? `, ${since(loan.last_day, shed.today)}` : "";
  return (
    <>
      <p className={`tag ${loan.state}`}>
        {STATES[loan.state]}
        {late}
      </p>
      <Title>{loan.borrower}</Title>
      <p className="when">{period(loan.first_day, loan.last_day)}</p>
      <Phone loan={loan} />
      {last && !last.signed_at && <Signature {...props} loan={loan} handover={last} />}
      {(loan.state === "promised" || loan.state === "expired") && (
        <Departure {...props} loan={loan} />
      )}
      {(loan.state === "out" || loan.state === "late") && (
        // The form starts again from what is still out.
        <Return key={loan.handovers.length} {...props} loan={loan} />
      )}
      {loan.state !== "closed" && loan.state !== "cancelled" && (
        <Change key={loan.last_day} {...props} loan={loan} />
      )}
      {loan.handovers.length > 0 && <History loan={loan} />}
    </>
  );
}

/** What is counted at the door. Everything that was promised, unless somebody says less. */
function Departure({ loan, shed, names, call, reload }: Props) {
  const [id] = useState(newId);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [note, setNote] = useState("");
  const { busy, error, run } = useAction(names);
  const count = (line: Loan["lines"][number]) => counts[line.item_id] ?? line.asked;
  const total = loan.lines.reduce((sum, line) => sum + count(line), 0);
  const early = loan.first_day > shed.today;
  return (
    <form
      className="panel"
      onSubmit={(event) => {
        event.preventDefault();
        void run(async () => {
          const lines = loan.lines.map((line) => ({ item_id: line.item_id, count: count(line) }));
          await call("POST", `/loans/${loan.id}/departure`, { id, lines, note });
          await reload();
        });
      }}
    >
      <h2>Count at the departure</h2>
      {early && <p className="hint">Planned on {long(loan.first_day)}. It can leave earlier.</p>}
      <ul className="lines">
        {loan.lines.map((line) => (
          <li key={line.item_id}>
            <span>
              <strong>{names[line.item_id]}</strong>
              <small>{line.asked} promised</small>
            </span>
            <Stepper
              label={names[line.item_id]}
              value={count(line)}
              max={line.asked}
              onChange={(value) => setCounts({ ...counts, [line.item_id]: value })}
            />
          </li>
        ))}
      </ul>
      <Note value={note} onChange={setNote} example="A damaged table leg, covers included…" />
      {error && <Problem>{error}</Problem>}
      <button className="main" disabled={busy || total === 0}>
        It is leaving
      </button>
    </form>
  );
}

const STATES_BACK = [
  ["dirty", "To clean, to dry"],
  ["broken", "Broken"],
  ["missing", "Missing"],
  ["later", "Not back yet"],
] as const;

type Back = Record<(typeof STATES_BACK)[number][0], number>;
const NONE: Back = { dirty: 0, broken: 0, missing: 0, later: 0 };

/** Everything came back well, but for what is said. */
function Return({ loan, names, call, reload }: Props) {
  const [id] = useState(newId);
  const [back, setBack] = useState<Record<string, Back>>({});
  const [note, setNote] = useState("");
  const { busy, error, run } = useAction(names);
  const lines = loan.lines
    .filter((line) => line.held > 0)
    .map((line) => {
      const { later, ...state } = back[line.item_id] ?? NONE;
      const good = line.held - later - state.dirty - state.broken - state.missing;
      return { ...line, state, later, good };
    });
  const total = lines.reduce((sum, line) => sum + line.held - line.later, 0);
  return (
    <form
      className="panel"
      onSubmit={(event) => {
        event.preventDefault();
        void run(async () => {
          await call("POST", `/loans/${loan.id}/return`, {
            id,
            lines: lines.map(({ item_id, good, state }) => ({ item_id, good, ...state })),
            note,
          });
          await reload();
        });
      }}
    >
      <h2>Count at the return</h2>
      <p className="hint">Only say what is wrong. The rest is back in good state.</p>
      <ul className="lines back">
        {lines.map((line) => (
          <li key={line.item_id}>
            <h3>{names[line.item_id]}</h3>
            <p className="number">
              <strong>{line.good}</strong> <span>in good state of {line.held} out</span>
            </p>
            <details>
              <summary>Something is wrong</summary>
              {STATES_BACK.map(([state, text]) => {
                const value = (back[line.item_id] ?? NONE)[state];
                return (
                  <div key={state} className="state">
                    <span>{text}</span>
                    <Stepper
                      label={`${text}, ${names[line.item_id]}`}
                      value={value}
                      max={value + line.good}
                      tens={line.held >= 20}
                      onChange={(next) =>
                        setBack({
                          ...back,
                          [line.item_id]: { ...(back[line.item_id] ?? NONE), [state]: next },
                        })
                      }
                    />
                  </div>
                );
              })}
            </details>
          </li>
        ))}
      </ul>
      <Note value={note} onChange={setNote} example="Canvas back wet, a split seat…" />
      {error && <Problem>{error}</Problem>}
      <button className="main" disabled={busy || total === 0}>
        Save the return
      </button>
    </form>
  );
}

function Note({
  value,
  onChange,
  example,
}: {
  value: string;
  onChange: (value: string) => void;
  example: string;
}) {
  return (
    <label>
      Note <small>(optional)</small>
      <input
        maxLength={300}
        value={value}
        placeholder={example}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}

/** Looks often while somebody signs on another phone. */
const LOOK = 4_000;

function Signature({ loan, handover, shed, names, call, reload }: Props & { handover: Handover }) {
  const { busy, error, run } = useAction(names);
  const [here, setHere] = useState(false);
  const labels = shed.items
    .filter((item) => loan.lines.some((line) => line.item_id === item.id))
    .flatMap((item) => item.crates.map((crate) => crate.label));

  useEffect(() => {
    if (!handover.open) {
      return;
    }
    const timer = setInterval(() => void reload(), LOOK);
    return () => clearInterval(timer);
  }, [handover.open, reload]);

  return (
    <section className="panel signature">
      <h2>
        {handover.kind === "departure" ? "Get the departure signed" : "Get the return signed"}
      </h2>
      <Count handover={handover} />
      {here ? (
        <SignForm
          sign={async (body) => {
            await call("POST", `/handovers/${handover.id}/sign`, body);
            await reload();
          }}
        />
      ) : (
        <>
          {labels.length === 0 ? (
            <p>No crate of this loan has a QR code. Get it signed on this phone.</p>
          ) : handover.open ? (
            <p role="status">
              The borrower scans the QR code of a crate ({labels.slice(0, 3).join(", ")}
              {labels.length > 3 && "…"}), reads this count and signs. Waiting for the signature.
            </p>
          ) : (
            <p>The 30 minutes to sign from a crate are over.</p>
          )}
          {error && <Problem>{error}</Problem>}
          <div className="buttons">
            {labels.length > 0 && !handover.open && (
              <button
                className="main"
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    await call("POST", `/handovers/${handover.id}/open`);
                    await reload();
                  })
                }
              >
                Open the signature again
              </button>
            )}
            <button className="second" onClick={() => setHere(true)}>
              Sign on this phone
            </button>
          </div>
        </>
      )}
    </section>
  );
}

function Count({ handover }: { handover: Pick<Handover, "lines" | "note"> }) {
  return (
    <>
      <ul className="count-lines">
        {handover.lines.map((line) => (
          <li key={line.item}>
            {line.item}: <strong>{counted(line)}</strong>
          </li>
        ))}
      </ul>
      {handover.note && <p>Note: {handover.note}</p>}
    </>
  );
}

function Change({ loan, shed, shedKey, names, call, reload }: Props) {
  const [last, setLast] = useState(loan.last_day);
  const [sure, setSure] = useState(false);
  const { busy, error, run } = useAction(names);
  const waits = loan.state === "promised" || loan.state === "expired";
  return (
    <details className="panel">
      <summary>{waits ? "Change or cancel" : "Change the date of return"}</summary>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            await call("POST", `/loans/${loan.id}/extend`, { last_day: last });
            await reload();
          });
        }}
      >
        <label>
          Back by
          <input
            type="date"
            required
            min={loan.first_day > shed.today ? loan.first_day : shed.today}
            value={last}
            onChange={(event) => setLast(event.target.value)}
          />
        </label>
        <button className="second" disabled={busy || last === loan.last_day}>
          Change the date
        </button>
      </form>
      {error && <Problem>{error}</Problem>}
      {waits && (
        <button
          className="danger"
          disabled={busy}
          onClick={() =>
            sure
              ? void run(async () => {
                  await call("POST", `/loans/${loan.id}/cancel`);
                  await reload();
                  location.hash = link(shedKey, "today");
                })
              : setSure(true)
          }
        >
          {sure ? "Yes, cancel this promise" : "Cancel the promise"}
        </button>
      )}
    </details>
  );
}

function History({ loan }: { loan: Loan }) {
  return (
    <section className="history">
      <h2>What was counted</h2>
      <ol>
        {loan.handovers.map((handover) => (
          <li key={handover.id}>
            <h3>
              {handover.kind === "departure" ? "Departure" : "Return"}{" "}
              <small>{clock(handover.done_at)}</small>
            </h3>
            <Count handover={handover} />
            {handover.signed_at ? (
              <p className="signed">
                Signed {handover.signer && `by ${handover.signer} `}
                {handover.signed_on === "crate" ? "on their phone" : "at the counter"},{" "}
                {clock(handover.signed_at)}
              </p>
            ) : (
              <p className="unsigned">Not signed</p>
            )}
            {handover.remark && <p>The borrower wrote: “{handover.remark}”</p>}
          </li>
        ))}
      </ol>
    </section>
  );
}
