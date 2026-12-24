// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Coverage } from "./client";
import { day } from "./format";
import { link } from "./route";
import { GUARANTEE, GUARANTEE_IN_FRENCH } from "./words";

/** What still runs on a day: where to ask before paying. Never says that it is due. */
export function CoverageList({ coverage, secret }: { coverage: Coverage; secret: string }) {
  const { works, contracts } = coverage;
  if (!works.length && !contracts.length) {
    return (
      <p className="nothing">
        Nothing runs on that day according to this log. Look also at the papers that are not in it
        yet.
      </p>
    );
  }
  return (
    <>
      <ul className="covered">
        {works.map((work) => (
          <li key={work.entry} className="is-work">
            <a href={link(secret, "entry", work.entry)}>{work.title}</a>
            {work.company && <> by {work.company}</>}
            <ul>
              {work.guarantees.map(({ guarantee, until }) => (
                <li key={guarantee}>
                  <strong>{GUARANTEE[guarantee]}</strong>,{" "}
                  <i lang="fr">{GUARANTEE_IN_FRENCH[guarantee]}</i>: to claim before {day(until)}
                </li>
              ))}
              {work.damage_insurance && <li>Insurance: {work.damage_insurance}</li>}
              {work.paper && <li>The paper: {work.paper}</li>}
            </ul>
          </li>
        ))}
        {contracts.map((contract) => (
          <li key={contract.entry}>
            <a href={link(secret, "entry", contract.entry)}>{contract.title}</a>
            {contract.company && <> with {contract.company}</>}: the contract runs. Does it cover
            this fault?
            {(contract.reference || contract.paper) && (
              <ul>
                <li>{[contract.reference, contract.paper].filter(Boolean).join(", ")}</li>
              </ul>
            )}
          </li>
        ))}
      </ul>
      {works.length > 0 && (
        <p className="hint">
          A date that still runs does not prove that the damage is covered. In general, the first
          step is a registered letter to the company:{" "}
          <a href="https://www.service-public.gouv.fr/particuliers/vosdroits/F2958">
            what each guarantee covers and how to claim it (service-public.gouv.fr, in French)
          </a>
          .
        </p>
      )}
    </>
  );
}
