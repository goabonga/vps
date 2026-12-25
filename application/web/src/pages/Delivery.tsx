// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useState } from "react";

import type { Account, Api, Catalogue, Solution, Version } from "../api";
import { size } from "../format";
import { save, useAction } from "../action";
import { Dialog, Notice } from "../ui";

/** The agreement that a paid delivery needs while the customer can still withdraw. */
export function DeliveryDialog({
  api,
  onDone,
  onClose,
}: {
  api: Api;
  onDone: () => Promise<void>;
  onClose: () => void;
}) {
  const [agreed, setAgreed] = useState(false);
  const { busy, run, failure } = useAction();
  const ask = () =>
    run(async () => {
      await api.post("/delivery");
      await onDone();
    });
  return (
    <Dialog title="Deliver now?" onClose={onClose}>
      <p>
        You can still withdraw and be refunded. This right ends as soon as you ask for the delivery
        of a paid solution, its documentation included.
      </p>
      <label className="choice">
        <input
          type="checkbox"
          checked={agreed}
          onChange={(event) => setAgreed(event.target.checked)}
        />
        <span>
          I ask for the delivery now, before the end of the 14 days, and I acknowledge that I lose
          my right of withdrawal.
        </span>
      </label>
      {failure}
      <p className="actions">
        <button type="button" disabled={!agreed || busy} onClick={ask}>
          Deliver now
        </button>
        <button type="button" className="quiet" onClick={onClose}>
          Not yet
        </button>
      </p>
    </Dialog>
  );
}

/** The button that fits what the visitor may do with a solution. */
export function Download({
  api,
  catalogue,
  solution,
  account,
  refresh,
  former,
}: {
  api: Api;
  catalogue: Catalogue;
  solution: Solution;
  account: Account | null | undefined;
  refresh: () => Promise<void>;
  /** A former version: nothing is shown to who cannot have it. */
  former?: Version;
}) {
  const [asking, setAsking] = useState(false);
  const [sent, setSent] = useState(false);
  const { busy, run, failure } = useAction();
  const version = former ?? solution.versions[0];
  const label = `Download ${version.number} (${size(version.size)})`;

  const look = former ? "button quiet" : "button";

  if (solution.free && !account) {
    return (
      <a className={look} href={api.sampleUrl(solution.slug, version.number)}>
        {label}
      </a>
    );
  }
  if (!solution.free && !account?.subscription.opens) {
    if (former) {
      return null;
    }
    return catalogue.open.payment ? (
      <a className="button" href="#/subscribe">
        Subscribe to download it
      </a>
    ) : (
      <p className="note">This solution needs a subscription. The payment is not open yet.</p>
    );
  }

  async function deliver() {
    const { path } = await api.post<{ path: string }>("/downloads", {
      slug: solution.slug,
      number: version.number,
    });
    save(api.url + path);
    setSent(true);
    // The download is recorded when the file leaves.
    window.setTimeout(() => void refresh(), 1500);
  }

  const mustAsk = !solution.free && account?.subscription.must_ask_delivery;
  return (
    <>
      <button
        type="button"
        className={look}
        disabled={busy}
        onClick={() => (mustAsk ? setAsking(true) : void run(deliver))}
      >
        {label}
      </button>
      {sent && <Notice>The download is starting.</Notice>}
      {failure}
      {asking && (
        <DeliveryDialog
          api={api}
          onClose={() => setAsking(false)}
          onDone={async () => {
            setAsking(false);
            await refresh();
            await run(deliver);
          }}
        />
      )}
    </>
  );
}

/** What to say in place of a page of documentation that is not open. */
export function DocRefused({
  api,
  code,
  catalogue,
  refresh,
}: {
  api: Api;
  code: string;
  catalogue: Catalogue;
  refresh: () => Promise<void>;
}): ReactNode {
  const [asking, setAsking] = useState(false);
  if (code === "delivery") {
    return (
      <>
        <p>This documentation is part of your subscription. Reading it counts as a delivery.</p>
        <button type="button" onClick={() => setAsking(true)}>
          Ask for the delivery
        </button>
        {asking && (
          <DeliveryDialog
            api={api}
            onClose={() => setAsking(false)}
            onDone={async () => {
              setAsking(false);
              await refresh();
            }}
          />
        )}
      </>
    );
  }
  return (
    <>
      <p>This documentation is for subscribers. The one of the free solution is open.</p>
      <p className="actions">
        {catalogue.open.payment && (
          <a className="button" href="#/subscribe">
            Subscribe
          </a>
        )}
        {catalogue.open.accounts && <a href="#/sign-in">I have an account</a>}
      </p>
    </>
  );
}
