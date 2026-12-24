// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import type { Profile, Trade, Understood } from "./client";

export interface ProfileFormProps {
  profile: Profile;
  trades: Trade[];
  /** What was understood of a description, to show its words. */
  understood?: Understood;
  busy: boolean;
  onSubmit: (profile: Profile) => void;
}

function words(text: string): string[] {
  return text
    .split(",")
    .map((word) => word.trim())
    .filter((word) => word.length >= 3)
    .map((word) => word.slice(0, 40));
}

/** What the notices are sorted with, to correct before or after. */
export function ProfileForm({ profile, trades, understood, busy, onSubmit }: ProfileFormProps) {
  const [chosen, setChosen] = useState(profile.trades);
  const [postcode, setPostcode] = useState(profile.postcode);
  const [radius, setRadius] = useState(profile.radius);
  const [turnover, setTurnover] = useState(String(profile.turnover ?? ""));
  const [qualifications, setQualifications] = useState(profile.qualifications.join(", "));
  const [refused, setRefused] = useState(profile.refused.join(", "));
  const [problem, setProblem] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!chosen.length) {
      setProblem("Choose at least one trade.");
      return;
    }
    if (!/^\d{5}$/.test(postcode)) {
      setProblem("A French postal code has five digits: the distances start from there.");
      return;
    }
    const amount = Number(turnover.replace(/\D/g, ""));
    setProblem("");
    onSubmit({
      trades: chosen,
      postcode,
      town: postcode === profile.postcode ? profile.town : "",
      radius,
      turnover: amount >= 1000 ? Math.min(amount, 100_000_000) : null,
      qualifications: words(qualifications).slice(0, 15),
      refused: words(refused).slice(0, 10),
    });
  }

  const said = (part: string, missing: string) =>
    understood && (
      <span className="said">
        {understood.said[part] ? `Read: “${understood.said[part]}”` : missing}
      </span>
    );

  return (
    <form className="profile" onSubmit={submit} noValidate>
      <fieldset>
        <legend>Your trades (six at most)</legend>
        <div className="chips">
          {trades.map(({ slug, label }) => {
            const on = chosen.includes(slug);
            return (
              <label key={slug} className={on ? "chip on" : "chip"}>
                <input
                  type="checkbox"
                  checked={on}
                  disabled={!on && chosen.length >= 6}
                  onChange={() =>
                    setChosen(on ? chosen.filter((one) => one !== slug) : [...chosen, slug])
                  }
                />
                {label}
              </label>
            );
          })}
        </div>
        {said("trades", "No trade was recognised: tick yours.")}
      </fieldset>
      <div className="fields">
        <label>
          Postal code {profile.town && postcode === profile.postcode && <b>({profile.town})</b>}
          <input
            inputMode="numeric"
            autoComplete="postal-code"
            maxLength={5}
            value={postcode}
            onChange={(event) => setPostcode(event.target.value.trim())}
          />
          {said("postcode", "No place was recognised.")}
        </label>
        <label>
          How far, in km
          <input
            type="number"
            min={5}
            max={200}
            value={radius}
            onChange={(event) => setRadius(Number(event.target.value))}
            onBlur={() => setRadius(Math.min(200, Math.max(5, Math.round(radius) || 5)))}
          />
          {said("radius", "Not said: 40 km supposed.")}
        </label>
        <label>
          Yearly turnover, in €
          <input
            inputMode="numeric"
            value={turnover}
            onChange={(event) => setTurnover(event.target.value)}
          />
          {said("turnover", "Not said: the size will not be judged.")}
        </label>
        <label>
          Qualifications
          <input
            value={qualifications}
            placeholder="Qualibat 5112, RGE"
            onChange={(event) => setQualifications(event.target.value)}
          />
          {said("qualifications", "None.")}
        </label>
        <label>
          What you refuse
          <input
            value={refused}
            placeholder="asbestos, swimming pool"
            onChange={(event) => setRefused(event.target.value)}
          />
          {said("refused", "Nothing.")}
          <span className="said">
            Looked for in the French notices. Known in English: asbestos, church, demolition,
            hospital, lead paint, new build, night work, prison, scaffolding, sewer, swimming pool.
            Write any other word in French.
          </span>
        </label>
      </div>
      {understood && understood.namesakes.length > 0 && (
        <p className="namesakes">
          Several towns have this name. Rather{" "}
          {understood.namesakes.map((town) => (
            <button
              key={town.postcode}
              type="button"
              className="quiet"
              onClick={() => setPostcode(town.postcode)}
            >
              {town.town} ({town.department})
            </button>
          ))}
        </p>
      )}
      {problem && (
        <p className="error" role="alert">
          {problem}
        </p>
      )}
      <button type="submit" disabled={busy}>
        {busy ? "Sorting…" : "Sort with these answers"}
      </button>
    </form>
  );
}
