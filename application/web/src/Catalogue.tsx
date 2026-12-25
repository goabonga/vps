// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

// What is covered, from the catalogue of the api: the page promises nothing else.

import { day, texts } from "./texts";
import type { Known } from "./types";

interface Props {
  catalogue: Known[];
}

export function Catalogue({ catalogue }: Props) {
  const covered = catalogue.filter((known) => known.covered);
  // The one that was looked at the longest ago.
  const [checked] = covered.flatMap(({ checked_on }) => checked_on ?? []).sort();
  return (
    <section aria-labelledby="catalogue">
      <h2 id="catalogue">{texts.catalogue}</h2>
      <p>
        {texts.catalogueText} {checked && texts.releasesOn(day(checked))}
      </p>
      <ul className="harbours">
        {covered.map((known) => (
          <li key={known.id}>
            <a href={known.homepage} rel="noreferrer">
              {known.name}
            </a>
            <span className="versions">
              {texts.covers(known.documented_from ?? "", known.reviewed_to ?? "")}
            </span>
            <span className="small">
              {known.verified_on && texts.rules(known.rules, day(known.verified_on))}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
