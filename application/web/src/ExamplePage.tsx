// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

import type { Client, Example, Trade } from "./client";
import { Results } from "./Results";
import { Summary } from "./Summary";
import { errorOf } from "./words";

/** An invented firm and invented notices, sorted by the real rules. */
export function ExamplePage({ client, trades }: { client: Client; trades: Trade[] }) {
  const [example, setExample] = useState<Example>();
  const [problem, setProblem] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    client
      .example(controller.signal)
      .then(setExample)
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setProblem(errorOf(error));
        }
      });
    return () => controller.abort();
  }, [client]);

  return (
    <div className="results">
      <h1 className="results-title">The example</h1>
      <p className="notice-bar">
        The firm, the towns and the notices are invented. The rules of the sorting are the real
        ones. The notices are in French, as the real ones are. <a href="#">Try with your trade</a>
      </p>
      {problem && (
        <p className="error" role="alert">
          {problem}
        </p>
      )}
      {!example && !problem && <p role="status">Loading…</p>}
      {example && (
        <>
          <blockquote className="told">{example.text}</blockquote>
          <Summary profile={example.profile} trades={trades} />
          <Results answer={example.answer} profile={example.profile} />
        </>
      )}
    </div>
  );
}
