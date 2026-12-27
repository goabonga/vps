// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import { AddLine, LineForm } from "./LineForm";
import { BasketDetail, BasketStrip } from "./Baskets";
import type { Client } from "./client";
import { editFarm, editLine, removeLine } from "./edit";
import { FarmForm } from "./FarmForm";
import { axisOf } from "./axis";
import { Months, Track } from "./Track";
import { Tag } from "./ui";
import type { Workshop } from "./usePlan";
import { named, short, told } from "./weeks";
import { beds, count, kilos, type Names, nameOf } from "./words";

/** The answer in words, before any drawing. */
export function Verdict({ workshop }: { workshop: Workshop }) {
  const { result, plan } = workshop.view;
  if (plan.lines.length === 0) {
    return null;
  }
  const thin = result.baskets.filter((one) => one.expected.state === "thin");
  const short = result.baskets.filter((one) => one.expected.state === "short");
  const peak = (place: "open" | "tunnel") =>
    result.load.reduce((most, one) => (one[place] > most[place] ? one : most), {
      week: "",
      open: 0,
      tunnel: 0,
    });
  const [open, tunnel] = [peak("open"), peak("tunnel")];
  const lacking = open.open > plan.farm.beds * 4 || tunnel.tunnel > plan.farm.tunnel_beds * 4;
  return (
    <div className="verdict">
      <p>
        {thin.length + short.length === 0 ? (
          <strong>All {result.baskets.length} weeks of baskets are full.</strong>
        ) : (
          <>
            Of {result.baskets.length} weeks of baskets,{" "}
            {thin.length > 0 && (
              <strong className="thin">{count(thin.length, "is thin", "are thin")}</strong>
            )}
            {thin.length > 0 && short.length > 0 && " and "}
            {short.length > 0 && (
              <strong className="short">
                {count(short.length, "is incomplete", "are incomplete")}
              </strong>
            )}{" "}
            <span className="which">
              ({told([...thin, ...short].map((one) => one.week).sort())})
            </span>
            .
          </>
        )}
      </p>
      <p>
        At its peak, {open.week && <>{named(open.week)}, </>}the promise needs{" "}
        <strong className={lacking ? "thin" : ""}>{beds(open.open)}</strong> outside; you have{" "}
        {plan.farm.beds}.
        {tunnel.tunnel > 0 && (
          <>
            {" "}
            In the tunnel: {beds(tunnel.tunnel)}, and you have {plan.farm.tunnel_beds}.
          </>
        )}
      </p>
    </div>
  );
}

export function PromiseTab({
  workshop,
  client,
  names,
  onOpen,
}: {
  workshop: Workshop;
  client: Client;
  names: Names;
  onOpen: (key: string) => void;
}) {
  const { view, plan, change } = workshop;
  const { result } = view;
  const [week, setWeek] = useState("");
  const [edited, setEdited] = useState("");
  const selected =
    result.baskets.find((one) => one.week === week) ??
    result.baskets.find((one) => one.items.some((item) => item.causes.length > 0)) ??
    result.baskets[0];
  // The api only knows the lines that are saved.
  const saved = new Set(view.plan.lines.map((line) => line.id));
  const pieces = result.actual;
  const axis = axisOf([
    ...result.plantings.map((one) => one.sow),
    ...result.baskets.map((one) => one.week),
    ...pieces.flatMap((one) => (one.free ? [one.free] : [])),
  ]);

  return (
    <>
      <Verdict workshop={workshop} />
      {plan.lines.length > 0 && selected && (
        <>
          <BasketStrip
            result={result}
            variety={view.plan.farm.variety}
            names={names}
            selected={selected.week}
            onSelect={setWeek}
          />
          <BasketDetail basket={selected} names={names} />
        </>
      )}

      <section className="promise">
        <div className="heading">
          <h2>What I promise, and what to sow for it</h2>
          <p className="legend">
            Read from right to left, from the basket to the sowing. <i className="key basket-key" />{" "}
            basket served <i className="key basket-key missing" /> missed{" "}
            <i className="key harvest-key" /> harvest <i className="key growth-key" /> in the bed{" "}
            <i className="key nursery-key" /> young plants. Touch a bar to say what happened.
          </p>
        </div>
        <div className="lines" style={{ "--weeks": axis.count }}>
          {plan.lines.length > 0 && <Months axis={axis} now={result.now} />}
          {plan.lines.map((line) => {
            const own = result.plantings.filter((one) => one.line === line.id);
            return (
              <article key={line.id} className="line">
                <div className="who">
                  <Tag crop={line.crop} />
                  <h3>{nameOf(line.crop)}</h3>
                  <p>
                    {kilos(line.portion)}
                    {line.every > 1 && `, 1 week in ${line.every}`}, {short(line.first)} to{" "}
                    {short(line.last)}
                    {line.tunnel && ", tunnel"}
                  </p>
                  <button
                    type="button"
                    className="quiet"
                    aria-expanded={edited === line.id}
                    aria-label={`Change: ${nameOf(line.crop)}`}
                    onClick={() => setEdited(edited === line.id ? "" : line.id)}
                  >
                    {edited === line.id ? "Close" : "Change"}
                  </button>
                </div>
                {saved.has(line.id) && (
                  <Track
                    line={line}
                    axis={axis}
                    baskets={result.baskets}
                    plantings={own}
                    pieces={pieces}
                    onOpen={onOpen}
                  />
                )}
                {edited === line.id && (
                  <LineForm
                    line={line}
                    farm={plan.farm}
                    onChange={(values) => change((now) => editLine(now, line.id, values))}
                    onRemove={() => change((now) => removeLine(now, line.id))}
                  />
                )}
              </article>
            );
          })}
        </div>
        <AddLine client={client} plan={plan} change={change} onAdded={setEdited} />
      </section>

      <details className="farm" open={plan.lines.length === 0}>
        <summary>
          <h2>The farm</h2>
          <span>
            {plan.farm.baskets} baskets, {plan.farm.beds} beds of {plan.farm.bed_metres} m
            {plan.farm.tunnel_beds > 0 && ` and ${plan.farm.tunnel_beds} in the tunnel`}
          </span>
        </summary>
        <FarmForm farm={plan.farm} onChange={(values) => change((now) => editFarm(now, values))} />
      </details>
    </>
  );
}
