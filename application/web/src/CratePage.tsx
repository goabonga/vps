// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useEffect, useMemo, useState } from "react";

import { caller, type Crate } from "./client";
import { long } from "./days";
import { SignForm } from "./SignForm";
import { Problem } from "./ui";
import { counted, explain } from "./words";

const LOOK = 5_000;

/** What the QR code of a crate opens, on the phone of a borrower. */
export function CratePage({ apiUrl, tag }: { apiUrl: string; tag: string }) {
  const call = useMemo(() => caller(apiUrl, tag), [apiUrl, tag]);
  const [crate, setCrate] = useState<Crate>();
  const [error, setError] = useState("");
  const [signed, setSigned] = useState("");
  const [chosen, setChosen] = useState("");

  const look = useCallback(
    () =>
      call<Crate>("GET", "/crate").then(
        (answer) => {
          setCrate(answer);
          setError("");
        },
        (refusal: unknown) => setError(explain(refusal)),
      ),
    [call],
  );
  const waits = !signed && !crate?.waiting.length;
  useEffect(() => {
    void look();
  }, [look]);
  useEffect(() => {
    if (!waits) {
      return;
    }
    const timer = setInterval(() => void look(), LOOK);
    return () => clearInterval(timer);
  }, [waits, look]);

  // Two borrowers may be at the door at the same time: nobody signs for the other.
  const waiting = crate?.waiting ?? [];
  const mine = waiting.length === 1 ? waiting : waiting.filter((one) => one.id === chosen);

  if (!crate) {
    return (
      <main className="crate">
        <p className="stencil">Remise</p>
        {error ? <Problem>{error}</Problem> : <p role="status">Reading the crate…</p>}
      </main>
    );
  }
  return (
    <main className="crate">
      <p className="stencil">{crate.label}</p>
      <p className="hint">
        {crate.item}, {crate.shed}
      </p>
      {error && <Problem>{error}</Problem>}
      {signed ? (
        <div role="status" className="done">
          <h1>Signed. Thank you, {signed}.</h1>
          <p>The keeper has the count. You can close this page.</p>
        </div>
      ) : crate.waiting.length === 0 ? (
        <div role="status">
          <h1>Nothing to sign for now</h1>
          <p>
            As soon as the keeper has counted the equipment, the count shows up here. Keep this page
            open.
          </p>
        </div>
      ) : mine.length === 0 ? (
        <>
          <h1>Who are you signing for?</h1>
          <div className="buttons choice">
            {waiting.map((one) => (
              <button key={one.id} onClick={() => setChosen(one.id)}>
                {one.borrower}
              </button>
            ))}
          </div>
        </>
      ) : (
        mine.map((one) => (
          <section key={one.id} className="panel">
            <h1>
              {one.kind === "departure" ? "You are taking" : "You are giving back"}{" "}
              <small>{one.borrower}</small>
            </h1>
            <ul className="count-lines large">
              {one.lines.map((line) => (
                <li key={line.item}>
                  <strong>{counted(line)}</strong> {line.item}
                </li>
              ))}
            </ul>
            {one.note && <p>Note of the keeper: {one.note}</p>}
            {one.kind === "departure" && (
              <p>
                To give back by <strong>{long(one.last_day)}</strong>.
              </p>
            )}
            <SignForm
              sign={async (body) => {
                await call("POST", `/crate/${one.id}/sign`, body);
                setSigned(body.signer);
              }}
            />
            <p className="hint">
              Your name, the time and this count are kept with the loan. Your name is erased 30 days
              after the return. Nothing checks who you are.
            </p>
          </section>
        ))
      )}
    </main>
  );
}
