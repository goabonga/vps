// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

// The route: a port of call for each upgrade, with its tasks.

import { Copy } from "./Copy";
import type { Found } from "./compose";
import { nameOf, tagText, tagTitle } from "./markdown";
import { isOld, type Phase, type Task, tasksOf, warnings } from "./tasks";
import { day, texts } from "./texts";
import type { Destination, Evidence, Known, Plan, Rule, Step } from "./types";

interface RouteProps {
  plan: Plan;
  services: Found[];
  catalogue: Known[];
  done: ReadonlySet<string>;
  onTick: (task: string, done: boolean) => void;
}

export function Route({ plan, services, catalogue, done, onTick }: RouteProps) {
  return (
    <>
      <ul className="fleet">
        {plan.services.map((service, index) => (
          <Ship key={index} service={service} known={services[index].known} />
        ))}
      </ul>
      {plan.steps.length === 0 ? (
        <p className="note">
          {plan.services.every(({ status }) => status === "up-to-date")
            ? texts.noStops
            : texts.noAnswer}
        </p>
      ) : (
        <ol className="route">
          {plan.steps.map((step) => (
            <Port
              key={step.id}
              step={step}
              found={services[step.service]}
              catalogue={catalogue}
              done={done}
              onTick={onTick}
            />
          ))}
          <li className="arrival">
            <h2>{texts.arrival}</h2>
            <p>{texts.arrivalText}</p>
          </li>
        </ol>
      )}
    </>
  );
}

function Ship({ service, known }: { service: Destination; known: Known }) {
  const { status, version, target, choice, unread } = service;
  const last = known.versions.at(-1);
  const notes = [
    texts.explain(status, known.name, known.documented_from),
    choice && texts.choices[choice],
    unread.length > 0 && last && texts.unread(known.name, unread.join(", "), last),
  ].filter(Boolean);
  return (
    <li data-status={status}>
      <strong>{known.name}</strong>
      <span className="versions">
        {version}
        {status === "route" && ` → ${target}`}
      </span>
      <span className="status">{texts.statuses[status]}</span>
      {notes.map((note) => (
        <p key={String(note)} className="small">
          {note}
        </p>
      ))}
    </li>
  );
}

const PHASES: Phase[] = ["backup", "before", "upgrade", "after"];

interface PortProps {
  step: Step;
  found: Found;
  catalogue: Known[];
  done: ReadonlySet<string>;
  onTick: (task: string, done: boolean) => void;
}

function Port({ step, found, catalogue, done, onTick }: PortProps) {
  const tasks = tasksOf(step, found);
  const complete = tasks.every(({ id }) => done.has(id));
  return (
    <li className="port" data-complete={complete}>
      <h2>
        {found.known.name}{" "}
        <span className="versions">
          {step.start} → {step.to}
        </span>
        {found.service && <code>{found.service}</code>}
      </h2>
      {step.conflict && <p className="alert">{texts.conflict}</p>}
      {step.reasons.map((reason) => (
        <div key={reason.id} className="reason">
          <p>
            <span className="label">{texts.why}</span> {reason.text}
            {reason.condition && <strong> {reason.condition}</strong>}
          </p>
          <Source rule={reason} />
        </div>
      ))}
      {warnings(step).map((need) => (
        <div key={need.rule.id} className={need.state === "absent" ? "reason" : "alert"}>
          <p>
            {texts.needs(need, nameOf(need.rule.service, catalogue))}
            {need.rule.broken.length > 0 && ` ${texts.broken(need.rule.broken.join(", "))}`}
          </p>
          <Source rule={need.rule} />
        </div>
      ))}
      {PHASES.map((phase) => {
        const some = tasks.filter((task) => task.phase === phase);
        return (
          some.length > 0 && (
            <div key={phase} className="phase" data-phase={phase}>
              <h3>{texts.phases[phase]}</h3>
              <ul>
                {some.map((task) => (
                  <Item
                    key={task.id}
                    task={task}
                    step={step}
                    found={found}
                    done={done.has(task.id)}
                    onTick={onTick}
                  />
                ))}
              </ul>
            </div>
          )
        );
      })}
    </li>
  );
}

interface ItemProps {
  task: Task;
  step: Step;
  found: Found;
  done: boolean;
  onTick: (task: string, done: boolean) => void;
}

function Item({ task, step, found, done, onTick }: ItemProps) {
  const own = task.phase === "backup" ? texts.backupTitle : tagTitle(step, found);
  return (
    <li className="task" data-done={done}>
      <label>
        <input
          type="checkbox"
          checked={done}
          onChange={(event) => onTick(task.id, event.target.checked)}
        />
        <span>{task.title ?? own}</span>
      </label>
      {task.condition && (
        <p className="condition">
          <span className="label">{texts.onlyIf}</span> {task.condition}
        </p>
      )}
      {task.text && <p>{task.text}</p>}
      {!task.evidence && <p>{tagText(step, found)}</p>}
      {task.variables.length > 0 && (
        <ul className="variables">
          {task.variables.map(({ old, new: renamed }) => (
            <li key={`${old}${renamed}`}>
              <code>{old ?? renamed}</code>{" "}
              {old && renamed ? (
                <>
                  {texts.becomes} <code>{renamed}</code>
                </>
              ) : (
                <em>{old ? texts.variableGone : texts.variableNew}</em>
              )}
            </li>
          ))}
        </ul>
      )}
      {task.command && (
        <div className="command">
          <pre tabIndex={0}>{task.command}</pre>
          <Copy text={task.command} label={texts.copy} copied={texts.copied} />
        </div>
      )}
      {task.evidence && <Source rule={task.evidence} />}
    </li>
  );
}

function Source({ rule }: { rule: Evidence & Partial<Pick<Rule, "confidence" | "why">> }) {
  return (
    <div className="source">
      {rule.confidence === "interpreted" && (
        <p>
          <strong>{texts.interpreted}</strong> {rule.why}
        </p>
      )}
      <blockquote lang="en" cite={rule.source}>
        {rule.quote}
      </blockquote>
      <a href={rule.source} rel="noreferrer">
        {texts.source} {new URL(rule.source).hostname}
      </a>{" "}
      <span>
        {texts.verified(day(rule.verified_on))}
        {isOld(rule.verified_on) && <strong> {texts.old}</strong>}
      </span>
    </div>
  );
}
