// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import type { Change, Planting } from "./client";
import { newId, putChange, removeChange } from "./edit";
import { Dialog, Field, NumberInput, WeekInput } from "./ui";
import type { Workshop } from "./usePlan";
import { named } from "./weeks";
import { beds, metres, type Names, plantingName, reason } from "./words";

/** One planting: its dates, its beds, and what happened to it. */
export function PlantingDialog({
  planting,
  workshop,
  names,
  onClose,
}: {
  planting: Planting;
  workshop: Workshop;
  names: Names;
  onClose: () => void;
}) {
  const { plan, view, change } = workshop;
  const { result } = view;
  const crop = names.crop(planting.line);
  const line = plan.lines.find((one) => one.id === planting.line);
  const pieces = result.actual.filter((one) => one.planting === planting.key);
  const resown = typeof planting.rank === "string";
  const own = plan.changes.filter(
    (one) => one.kind !== "resow" && one.line === planting.line && one.rank === planting.rank,
  );
  const find = <K extends Change["kind"]>(kind: K) =>
    own.find((one): one is Extract<Change, { kind: K }> => one.kind === kind);
  const [late, lost, place] = [find("late"), find("lost"), find("place")];
  const [weeks, setWeeks] = useState(late?.weeks ?? 2);
  const [percent, setPercent] = useState(lost?.percent ?? 100);
  const [when, setWhen] = useState(
    lost?.week ?? (result.now > planting.sow ? result.now : planting.plant),
  );
  const [bed, setBed] = useState(place?.bed ?? 1);
  const inTunnel = line?.tunnel ?? false;
  const last = inTunnel ? plan.farm.tunnel_beds : plan.farm.beds;

  const identity = () => ({
    id: newId(),
    line: planting.line,
    rank: Number(planting.rank),
    planned: planting.plant,
  });
  const say = (one: Change) => {
    change((now) => putChange(now, one));
    onClose();
  };
  const forget = (id: string) => {
    change((now) => removeChange(now, id));
    onClose();
  };
  const blocked = [...new Set(pieces.flatMap((one) => (one.by ? [one.by] : [])))];

  return (
    <Dialog title={plantingName(crop, planting)} onClose={onClose}>
      <dl className="dates">
        {planting.sow !== planting.plant && (
          <>
            <dt>Sown in the nursery</dt>
            <dd>{named(planting.sow)}</dd>
          </>
        )}
        <dt>Put in the bed</dt>
        <dd>
          {named(planting.plant)} <small>last safe date: {named(planting.latest)}</small>
        </dd>
        <dt>Harvest</dt>
        <dd>
          from {named(planting.ready)} to {named(planting.free)}
          {planting.until > planting.free && <>; keeps until {named(planting.until)}</>}
        </dd>
        <dt>Room</dt>
        <dd>
          {beds(planting.quarters)}, or {metres(planting.quarters, plan.farm.bed_metres)}:{" "}
          {[...new Set(pieces.map((one) => one.bed))].join(", ") || "no bed"}
        </dd>
      </dl>
      {blocked.map((by) => (
        <p key={by} className="warning">
          {reason({ kind: "bed", planting: planting.key, by }, names)}
        </p>
      ))}

      {resown ? (
        <RemoveResown planting={planting} workshop={workshop} onClose={onClose} />
      ) : (
        <>
          <fieldset>
            <legend>Late</legend>
            <Field label="Weeks late">
              {(ids) => <NumberInput {...ids} value={weeks} min={1} max={20} onValue={setWeeks} />}
            </Field>
            <button type="button" onClick={() => say({ ...identity(), kind: "late", weeks })}>
              {late ? "Correct" : "Note the delay"}
            </button>
            {late && (
              <button type="button" className="quiet" onClick={() => forget(late.id)}>
                On time after all
              </button>
            )}
          </fieldset>
          <fieldset>
            <legend>Lost</legend>
            <Field label="Share lost (%)">
              {(ids) => (
                <NumberInput {...ids} value={percent} min={5} max={100} onValue={setPercent} />
              )}
            </Field>
            <Field label="Since the week of">
              {(ids) => <WeekInput {...ids} value={when} onValue={setWhen} />}
            </Field>
            <button
              type="button"
              onClick={() => say({ ...identity(), kind: "lost", percent, week: when })}
            >
              {lost ? "Correct" : "Note the loss"}
            </button>
            {lost && (
              <button type="button" className="quiet" onClick={() => forget(lost.id)}>
                Nothing is lost
              </button>
            )}
          </fieldset>
          {last > 0 && (
            <fieldset>
              <legend>Choose the bed</legend>
              <Field label={inTunnel ? "Tunnel, bed no." : "Bed no."}>
                {(ids) => <NumberInput {...ids} value={bed} min={1} max={last} onValue={setBed} />}
              </Field>
              <button type="button" onClick={() => say({ ...identity(), kind: "place", bed })}>
                Put it here
              </button>
              {place && (
                <button type="button" className="quiet" onClick={() => forget(place.id)}>
                  Let Rebours choose
                </button>
              )}
            </fieldset>
          )}
        </>
      )}
    </Dialog>
  );
}

/** The changes keep no rank for what was sown again: they are in the same order. */
function RemoveResown({
  planting,
  workshop,
  onClose,
}: {
  planting: Planting;
  workshop: Workshop;
  onClose: () => void;
}) {
  const rank = Number(String(planting.rank).slice(1));
  const found = workshop.plan.changes.filter((one) => one.kind === "resow")[rank - 1];
  if (!found) {
    return null;
  }
  return (
    <button
      type="button"
      className="danger"
      onClick={() => {
        workshop.change((now) => removeChange(now, found.id));
        onClose();
      }}
    >
      Remove this new sowing
    </button>
  );
}
