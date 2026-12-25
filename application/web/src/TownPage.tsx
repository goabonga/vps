// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import type { Answer, SheetAnswer, TownAnswer } from "./client";
import { Card } from "./Card";
import { Details } from "./Details";
import { linkTo, type Route } from "./route";
import { Share } from "./Share";
import { useAnswer } from "./useAnswer";
import { longDay, plural } from "./words";

/** What to say of the last question to the public service. */
function Status({ answer, known }: { answer: Answer; known: boolean }) {
  const { state, done, total, fetched_at: day } = answer;
  if (state === "ready") {
    return null;
  }
  if (state === "pending" && known) {
    return (
      <p className="status">
        New results are being asked for. Meanwhile, here are the previous ones.
      </p>
    );
  }
  if (state === "pending") {
    return (
      <div className="status">
        <p>
          {total
            ? `Reading the official results: ${done.toLocaleString("en-GB")} of ${plural(total, "measurement")}.`
            : "The official results are being asked to Hub'Eau. A large town takes a minute or two."}
        </p>
        <progress
          aria-label="Reading the results"
          max={total || undefined}
          value={total ? done : undefined}
        />
      </div>
    );
  }
  const why = {
    failed: "The public service Hub'Eau did not answer.",
    off: "This server does not ask Hub'Eau: the setting is off.",
    busy: "Too many requests at the same time.",
  }[state];
  return (
    <p className="status">
      {why}{" "}
      {known && day
        ? `Here is the last copy, of ${longDay(day)}.`
        : state === "off"
          ? "The example still works."
          : "Try again in a few minutes."}
    </p>
  );
}

function Problem({ status }: { status: number }) {
  return (
    <p className="status" role="alert">
      {status === 404
        ? "No result is published at this address: the town or the network is not in the data."
        : "The server does not answer. Try again in a moment."}
    </p>
  );
}

function Networks({ town, current }: { town: TownAnswer; current: string }) {
  if (!town.networks || town.networks.length < 2) {
    return null;
  }
  return (
    <nav className="networks" aria-label="Networks of the town">
      <p>
        <strong>{plural(town.networks.length, "network")} in this town.</strong> The water and the
        analyses are not the same: choose your district.
      </p>
      <ul>
        {town.networks.map((network) => (
          <li key={network.code}>
            <a
              href={linkTo(town.code, network.code)}
              aria-current={network.code === current ? "page" : undefined}
            >
              {network.districts.join(", ") || "Districts not given"} <small>{network.name}</small>
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

export function TownPage({
  apiUrl,
  route,
  embedded,
}: {
  apiUrl: string;
  route: Route;
  embedded: boolean;
}) {
  const town = useAnswer<TownAnswer>(apiUrl, `/towns/${route.town}`);
  const networks = town.answer?.networks;
  const network = route.network || (networks?.length === 1 ? networks[0]!.code : "");
  const read = useAnswer<SheetAnswer>(
    apiUrl,
    networks && network ? `/towns/${route.town}/networks/${network}` : "",
  );
  if (town.problem !== null) {
    return <Problem status={town.problem} />;
  }
  if (!town.answer) {
    return <p className="status">One moment…</p>;
  }
  const sheet = read.answer?.sheet;
  return (
    <>
      {!sheet && <h1>{town.answer.name}</h1>}
      {!embedded && <Networks town={town.answer} current={network} />}
      <Status answer={town.answer} known={Boolean(networks)} />
      {networks?.length === 0 && <p>No network was published for this town in three years.</p>}
      {read.problem !== null && <Problem status={read.problem} />}
      {read.answer && <Status answer={read.answer} known={Boolean(sheet)} />}
      {read.answer?.state === "ready" && !sheet && <p>No result is published for this network.</p>}
      {sheet && read.answer && (
        <>
          <Card town={town.answer} answer={read.answer} sheet={sheet} />
          {embedded ? (
            <p>
              <a href={`/${linkTo(route.town, network)}`} target="_blank" rel="noopener">
                Open the whole sheet
              </a>
            </p>
          ) : (
            <div className="more">
              <Details sheet={sheet} />
              <Share hash={linkTo(route.town, network)} title={`Tap water: ${town.answer.name}`} />
            </div>
          )}
        </>
      )}
    </>
  );
}
