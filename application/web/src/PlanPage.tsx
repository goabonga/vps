// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useMemo, useRef, useState } from "react";

import { AssumptionsTab } from "./AssumptionsTab";
import { BedsTab } from "./BedsTab";
import { type Client, Client as Api } from "./client";
import { editFarm } from "./edit";
import { Home } from "./Home";
import { PlantingDialog } from "./PlantingDialog";
import { PromiseTab } from "./PromiseTab";
import { link, type Tab, TABS } from "./route";
import { SeasonTab } from "./SeasonTab";
import { SheetTab } from "./SheetTab";
import { Dialog } from "./ui";
import { usePlan, type Workshop } from "./usePlan";
import { longDay } from "./weeks";
import { ERRORS, Names } from "./words";

const TITLES: Record<Tab, string> = {
  promise: "The promise",
  beds: "The beds",
  season: "The season",
  assumptions: "The assumptions",
  sheet: "The sheet for the wall",
};

const SAVING = {
  saved: "Saved",
  waiting: "Changed…",
  saving: "Saving…",
  failed: "Not saved",
};

/** What concerns the plan itself: its name, its link, its end. */
function PlanMenu({
  workshop,
  client,
  onClose,
}: {
  workshop: Workshop;
  client: Client;
  onClose: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const [sure, setSure] = useState(false);
  const [error, setError] = useState("");
  const remove = async () => {
    try {
      await client.remove();
      location.hash = "";
    } catch {
      setError(ERRORS.unknown ?? "");
    }
  };
  return (
    <Dialog title="This plan" onClose={onClose}>
      <div className="field">
        <label htmlFor="name">Name, printed on the sheet</label>
        <input
          id="name"
          type="text"
          maxLength={60}
          defaultValue={workshop.plan.farm.name}
          onBlur={(event) => {
            const name = event.target.value.trim();
            if (name !== workshop.plan.farm.name) {
              workshop.change((plan) => editFarm(plan, { name }));
            }
          }}
        />
      </div>
      <h3>The link</h3>
      <p>
        It is the only key of the plan. Whoever has it can read and change everything. A lost link
        cannot be found again: we only keep its hash.
      </p>
      <button
        type="button"
        onClick={() => {
          void navigator.clipboard.writeText(location.href).then(() => setCopied(true));
        }}
      >
        {copied ? "Link copied" : "Copy the link"}
      </button>
      <h3>The end</h3>
      <p>
        Without a visit, the plan does not open any more after {longDay(workshop.view.deleted_on)},
        and is then deleted.
      </p>
      {sure ? (
        <button type="button" className="danger" onClick={() => void remove()}>
          Yes, delete for ever
        </button>
      ) : (
        <button type="button" className="danger" onClick={() => setSure(true)}>
          Delete this plan
        </button>
      )}
      {error && <p role="alert">{error}</p>}
    </Dialog>
  );
}

export function PlanPage({ apiUrl, planKey, tab }: { apiUrl: string; planKey: string; tab: Tab }) {
  const client = useMemo(() => new Api(apiUrl, planKey), [apiUrl, planKey]);
  const { workshop, error } = usePlan(client);
  const [opened, setOpened] = useState("");
  const [menu, setMenu] = useState(false);
  const nav = useRef<HTMLElement>(null);
  const isOpen = workshop !== undefined;

  // On a phone, the name of the view may be out of sight.
  useEffect(() => {
    const current = nav.current?.querySelector<HTMLElement>("[aria-current]");
    if (nav.current && current) {
      nav.current.scrollLeft = current.offsetLeft - nav.current.offsetLeft - 40;
    }
  }, [tab, isOpen]);

  if (!workshop) {
    if (error === "unknown_link") {
      return <Home client={client} gone />;
    }
    return error ? (
      <p className="warning" role="alert">
        {ERRORS[error] ?? ERRORS.unknown}{" "}
        <button type="button" onClick={() => location.reload()}>
          Try again
        </button>
      </p>
    ) : (
      <p role="status">Opening the plan…</p>
    );
  }
  const { view, plan, saving } = workshop;
  const names = new Names([...view.plan.lines, ...plan.lines], view.result);
  const planting = view.result.plantings.find((one) => one.key === opened);

  return (
    <>
      <div className="plan-head">
        <div>
          <h1>{plan.farm.name || "My crop plan"}</h1>
          <span className={`saving ${saving}`} role="status">
            {SAVING[saving]}
          </span>
          <button type="button" className="quiet" onClick={() => setMenu(true)}>
            Link, name, deletion
          </button>
        </div>
        <nav ref={nav} aria-label="The views of the plan">
          {TABS.map((one) => (
            <a key={one} href={link(planKey, one)} aria-current={one === tab ? "page" : undefined}>
              {TITLES[one]}
            </a>
          ))}
        </nav>
      </div>
      {workshop.error && (
        <p className="warning" role="alert">
          {ERRORS[workshop.error] ?? ERRORS.unknown}{" "}
          {workshop.error === "changed" ? (
            <button type="button" onClick={workshop.reload}>
              Show the last version
            </button>
          ) : (
            <button type="button" onClick={() => workshop.change((now) => ({ ...now }))}>
              Save again
            </button>
          )}
        </p>
      )}
      {tab === "promise" && (
        <PromiseTab workshop={workshop} client={client} names={names} onOpen={setOpened} />
      )}
      {tab === "beds" && <BedsTab workshop={workshop} names={names} onOpen={setOpened} />}
      {tab === "season" && <SeasonTab workshop={workshop} names={names} onOpen={setOpened} />}
      {tab === "assumptions" && <AssumptionsTab workshop={workshop} client={client} />}
      {tab === "sheet" && <SheetTab workshop={workshop} names={names} />}
      {planting && (
        <PlantingDialog
          key={planting.key}
          planting={planting}
          workshop={workshop}
          names={names}
          onClose={() => setOpened("")}
        />
      )}
      {menu && <PlanMenu workshop={workshop} client={client} onClose={() => setMenu(false)} />}
    </>
  );
}
