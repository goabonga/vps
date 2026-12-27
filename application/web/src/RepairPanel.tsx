// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

import type { Answer, Change, Client, Fact, Proposal, Target } from "./client";
import { type Plan, postOf, shiftName, sorted } from "./plan";
import { count, list, REASONS } from "./texts";
import { dayOf, duration, minutes, now, shortDay } from "./time";
import { ErrorNote } from "./ui";

/** The absences to cover, and the smallest changes that do it. */
export function RepairPanel({
  client,
  plan,
  busy,
  excluded,
  filling,
  onExclude,
  onForget,
  onPreview,
  onApply,
  onCloseFill,
}: {
  client: Client;
  plan: Plan;
  busy: boolean;
  excluded: string[];
  filling: Answer | null;
  onExclude: (id: string) => void;
  onForget: () => void;
  onPreview: (changes: Change[]) => void;
  onApply: (revision: number, changes: Change[]) => void;
  onCloseFill: () => void;
}) {
  const { revision, deserted } = plan.state;
  const [found, setFound] = useState<{ key: string; answer?: Answer; error?: unknown }>();
  const [index, setIndex] = useState(0);
  const key = `${revision} ${excluded.join()}`;
  const needed = deserted.length > 0;

  useEffect(() => {
    if (!needed) {
      return;
    }
    let old = false;
    client.repairs(now(), excluded).then(
      (answer) => !old && (setFound({ key, answer }), setIndex(0)),
      (error: unknown) => !old && setFound({ key, error }),
    );
    return () => {
      old = true;
    };
    // The key holds the people who said no.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client, key, needed]);

  const current = needed && found?.key === key ? found : undefined;
  const answer = filling ?? current?.answer;
  const proposal = answer?.proposals[filling ? 0 : index];
  useEffect(() => {
    onPreview(proposal?.changes ?? []);
    return () => onPreview([]);
  }, [proposal, onPreview]);

  if (!filling && !needed) {
    return (
      <section className="panel calm">
        <h2>Every absent volunteer is replaced</h2>
        <p>Note an absence above, or press a name in the plan.</p>
      </section>
    );
  }
  return (
    <section className={`panel ${filling ? "" : "alarm"}`} aria-busy={!answer}>
      <h2>
        {filling ? "Complete plan" : count(deserted.length, "shift to cover", "shifts to cover")}
      </h2>
      {!filling && (
        <ul className="targets">
          {deserted.map((id) => (
            <li key={id}>
              {shortDay(dayOf(minutes(plan.shifts.get(id)?.starts_at ?? "")))} {shiftName(plan, id)}
            </li>
          ))}
        </ul>
      )}
      <ErrorNote error={current?.error} />
      <div aria-live="polite">
        {!answer && !current?.error && (
          <p className="searching">Searching for the smallest change…</p>
        )}
        {answer && !proposal && <Nothing filling={filling !== null} answer={answer} />}
      </div>
      {answer && !filling && answer.proposals.length > 1 && (
        <div className="choices" role="group" aria-label="Proposals">
          {answer.proposals.map((one, position) => (
            <button
              key={position}
              type="button"
              aria-pressed={position === index}
              onClick={() => setIndex(position)}
            >
              {position === 0 ? "Simplest" : `Other ${position}`}
              <small>{count(one.changes.length, "person", "people")}</small>
            </button>
          ))}
        </div>
      )}
      {answer && proposal && (
        <>
          <Summary plan={plan} proposal={proposal} filling={filling !== null} />
          <div className="actions">
            <button
              type="button"
              className="main"
              disabled={busy}
              onClick={() => onApply(answer.revision, proposal.changes)}
            >
              Apply this change
            </button>
            {filling && (
              <button type="button" className="quiet" onClick={onCloseFill}>
                Change nothing
              </button>
            )}
          </div>
          <ol className="changes">
            {proposal.changes.map((change) => (
              <ChangeItem
                key={change.volunteer_id}
                plan={plan}
                change={change}
                onRefuse={filling ? undefined : () => onExclude(change.volunteer_id)}
              />
            ))}
          </ol>
        </>
      )}
      {excluded.length > 0 && !filling && (
        <p className="excluded">
          Without {list(excluded.map((id) => plan.people.get(id)?.name ?? ""))}.{" "}
          <button type="button" className="link" onClick={onForget}>
            Put everybody back
          </button>
        </p>
      )}
      {answer && !filling && answer.targets.length > 0 && (
        <details>
          <summary>Why not somebody else?</summary>
          {answer.targets.map((target) => (
            <Why key={target.shift_id} plan={plan} target={target} />
          ))}
        </details>
      )}
    </section>
  );
}

function Nothing({ filling, answer }: { filling: boolean; answer: Answer }) {
  if (filling) {
    return <p>Nobody can take the free places without breaking a rule.</p>;
  }
  if (!answer.targets.length) {
    return <p>These shifts are over: there is nothing left to cover.</p>;
  }
  return (
    <p>
      <strong>No change covers these shifts without breaking a rule.</strong> Add somebody in
      “Volunteers”, or see below what stops the others.
    </p>
  );
}

function Summary({
  plan,
  proposal,
  filling,
}: {
  plan: Plan;
  proposal: Proposal;
  filling: boolean;
}) {
  const people = count(proposal.changes.length, "person", "people");
  return (
    <div className="summary">
      <p>
        <strong>{people} to tell.</strong>{" "}
        {proposal.missing === 0
          ? "Every place is filled."
          : `${count(proposal.missing, "place")} left empty${
              proposal.under_minimum ? ", and a post under its minimum" : ""
            }.`}
      </p>
      {proposal.lent.length > 0 && (
        <p>
          With one person fewer, but not under the minimum:{" "}
          {proposal.lent.map((id) => shiftName(plan, id)).join("; ")}.
        </p>
      )}
      {!filling && (
        <p className="proof">
          {proposal.proven
            ? "Every possibility was looked at: it cannot disturb fewer people."
            : "This is the best answer found within the limit of the search. A shorter one may exist."}
        </p>
      )}
    </div>
  );
}

/** What makes a shift possible for somebody. The ones about their day are only told once. */
function reasons(plan: Plan, fact: Fact, again: boolean): string[] {
  const { day_limit } = plan.state.rules;
  return [
    !again && (fact.already_there ? "already expected that day" : "was not expected that day"),
    !again && `${duration(fact.day)} in the day, ${duration(day_limit)} at most`,
    !again && `${duration(fact.event)} over the whole event`,
    fact.rest !== null && fact.rest < 24 * 60
      ? `${duration(fact.rest)} of ${fact.rest < 6 * 60 ? "break" : "rest"}`
      : "",
    fact.skill && `has the skill “${fact.skill}”`,
    fact.wished ? "wished for this post" : "",
    !again && fact.standby ? "offers to stand in" : "",
  ].filter((reason): reason is string => Boolean(reason));
}

function ChangeItem({
  plan,
  change,
  onRefuse,
}: {
  plan: Plan;
  change: Change;
  onRefuse?: () => void;
}) {
  const person = plan.people.get(change.volunteer_id);
  const when = (id: string) => shortDay(dayOf(minutes(plan.shifts.get(id)?.starts_at ?? "")));
  const facts = new Map(change.facts.map((fact) => [fact.shift_id, fact]));
  return (
    <li>
      <h3>{person?.name}</h3>
      {sorted(plan, change.removed).map((id) => (
        <p key={id} className="lost">
          leaves {when(id)} {shiftName(plan, id)}
        </p>
      ))}
      {sorted(plan, change.added).map((id, index, all) => {
        const fact = facts.get(id);
        return (
          <div key={id}>
            <p className="gained">
              takes {when(id)} {shiftName(plan, id)}
            </p>
            {fact && (
              <p className="reasons">
                {reasons(plan, fact, index > 0 && when(id) === when(all[index - 1] ?? "")).join(
                  " · ",
                )}
              </p>
            )}
          </div>
        );
      })}
      {onRefuse && (
        <button type="button" className="quiet" onClick={onRefuse}>
          Says no<span className="hidden">: search without {person?.name}</span>
        </button>
      )}
    </li>
  );
}

function Why({ plan, target }: { plan: Plan; target: Target }) {
  const names = target.free.map((id) => plan.people.get(id)?.name ?? "");
  return (
    <div className="why">
      <h3>{postOf(plan, target.shift_id)}</h3>
      <p>{names.length ? `Free right now: ${list(names)}.` : "Nobody is free."}</p>
      <ul>
        {Object.entries(target.stopped)
          .sort(([, one], [, other]) => other - one)
          .map(([reason, number]) => (
            <li key={reason}>
              {number} {REASONS[reason]?.[number > 1 ? 1 : 0] ?? reason}
            </li>
          ))}
      </ul>
    </div>
  );
}
