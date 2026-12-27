// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useEffect, useRef, useState } from "react";

import type { Answer, Client, Profile, Reading, Trade, Understood } from "./client";
import { ProfileForm } from "./ProfileForm";
import { Results } from "./Results";
import { Summary } from "./Summary";
import { errorOf } from "./words";

const PLACEHOLDER =
  "I am a roofer in Limoges, turnover €300,000. I work up to 50 km away. No asbestos.";

export function Home({ client, trades }: { client: Client; trades: Trade[] }) {
  const [text, setText] = useState("");
  const [understood, setUnderstood] = useState<Understood>();
  const [profile, setProfile] = useState<Profile>();
  const [sorted, setSorted] = useState<{ answer: Answer; reading: Reading }>();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [version, setVersion] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);

  // A new sorting is read from its title.
  useEffect(() => heading.current?.focus(), [sorted]);

  async function attempt(work: () => Promise<void>) {
    setBusy(true);
    setProblem("");
    try {
      await work();
    } catch (error) {
      setProblem(errorOf(error));
    } finally {
      setBusy(false);
    }
  }

  async function sort(next: Profile) {
    const result = await client.sort(next);
    setProfile(next);
    setSorted(result);
    setVersion((value) => value + 1);
  }

  function describe(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) {
      setProblem("Say your trade and your town first.");
      return;
    }
    void attempt(async () => {
      const read = await client.understand(text);
      const { trades, postcode, town, radius, turnover, qualifications, refused } = read;
      const next = { trades, postcode, town, radius, turnover, qualifications, refused };
      setUnderstood(read);
      setProfile(next);
      setSorted(undefined);
      setVersion((value) => value + 1);
      if (trades.length && postcode) {
        await sort(next);
      }
    });
  }

  function keep(kept: Profile) {
    void attempt(async () => {
      const { key } = await client.open(kept);
      window.location.hash = key;
    });
  }

  const form = profile && (
    <ProfileForm
      key={version}
      profile={profile}
      trades={trades}
      understood={understood}
      busy={busy}
      onSubmit={(next) => {
        setUnderstood(undefined);
        void attempt(() => sort(next));
      }}
    />
  );

  return (
    <>
      <section className="ask-box" aria-labelledby="title">
        <h1 id="title">Which public contract is worth your evening?</h1>
        <p className="lead">
          For craftspeople in France. Say your trade, your town and your size. The sorting reads the
          open notices lot by lot, keeps the few that are for you, and says why it leaves the others
          out.
        </p>
        <form onSubmit={describe}>
          <label htmlFor="description">Your firm, in your own words</label>
          <textarea
            id="description"
            rows={4}
            maxLength={1500}
            placeholder={PLACEHOLDER}
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
          <div className="actions">
            <button type="submit" disabled={busy}>
              {busy ? "Sorting…" : "Sort the notices"}
            </button>
            <a className="button quiet" href="#example">
              Open the example
            </a>
          </div>
          <p className="fine">
            In English or in French. Nothing is kept, unless you ask for a private link.
          </p>
        </form>
        {problem && (
          <p className="error" role="alert">
            {problem}
          </p>
        )}
      </section>

      {profile && !sorted && (
        <section aria-labelledby="understood">
          <h2 id="understood">One answer is missing</h2>
          <p className="lead">This is what was understood. Complete it, then sort.</p>
          {form}
        </section>
      )}

      {profile && sorted && (
        <div className="results">
          <h2 ref={heading} tabIndex={-1} className="results-title">
            The sorting of today
          </h2>
          <Summary profile={profile} trades={trades} />
          <details className="correct">
            <summary>Correct what was understood</summary>
            {form}
          </details>
          <div className="keep">
            <p>
              <b>Coming back tomorrow?</b> A private link keeps this description and your choices,
              and marks what is new. No account, no e-mail address.
            </p>
            <button type="button" disabled={busy} onClick={() => keep(profile)}>
              Make my private link
            </button>
          </div>
          <Results
            answer={sorted.answer}
            reading={sorted.reading}
            profile={profile}
            onChange={(next) => void attempt(() => sort(next))}
          />
        </div>
      )}

      {!profile && <HiddenLot />}
    </>
  );
}

/** Why a search by title misses most of the work. Counted on the real notices, see the docs. */
function HiddenLot() {
  return (
    <section className="hidden-lot" aria-labelledby="hidden">
      <h2 id="hidden">Your trade is rarely in the title</h2>
      <p>
        On 24 December 2026, 358 open notices held a lot for plumbers. For 334 of them, the title
        did not say so. Here is what such a notice looks like, in French as they all are:
        “Renovation of the school”, with the plumbing in lot 6.
      </p>
      <div className="specimen" lang="fr">
        <p>« Rénovation de l’école des Trois Moulins »</p>
        <ol>
          <li>Gros œuvre</li>
          <li>Charpente, couverture</li>
          <li>Menuiseries</li>
          <li>Plâtrerie</li>
          <li>Électricité</li>
          <li className="mine">Plomberie, chauffage</li>
          <li>Peinture</li>
        </ol>
      </div>
      <p className="fine">
        Invented example. The count was made on the open data of the BOAMP, the official bulletin of
        French public contracts.
      </p>
    </section>
  );
}
