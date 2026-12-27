// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

import type { Label } from "./client";
import { Qr } from "./Qr";
import { crateLink, link } from "./route";
import type { ScreenProps } from "./ShedPage";
import { Problem, Title } from "./ui";
import { explain } from "./words";

/** The labels to stick on the crates, on paper. */
export function LabelsPage({ shed, shedKey, call }: ScreenProps) {
  const [labels, setLabels] = useState<Label[]>();
  const [error, setError] = useState("");
  useEffect(() => {
    call<Label[]>("GET", "/labels").then(setLabels, (refusal: unknown) =>
      setError(explain(refusal)),
    );
  }, [call]);
  const page = location.href.split("#")[0];
  return (
    <main className="labels">
      <div className="unprinted">
        <Title>Labels</Title>
        <p>
          Stick each one on its crate. The code only opens the signature of a count that waits for
          one: it shows neither your loans nor your contacts.
        </p>
        <div className="buttons">
          <button className="main" onClick={() => window.print()}>
            Print
          </button>
          <a className="second" href={link(shedKey, "stock")}>
            Back
          </a>
        </div>
        {error && <Problem>{error}</Problem>}
      </div>
      <ul>
        {labels?.map((label) => (
          <li key={label.id}>
            <Qr text={page + crateLink(label.tag)} title={`QR code of ${label.label}`} />
            <div>
              <strong>{label.label}</strong>
              <span>{label.item}</span>
              <span>Scan to sign at the departure and at the return</span>
              <small>{shed.name}</small>
            </div>
          </li>
        ))}
      </ul>
    </main>
  );
}
