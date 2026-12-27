// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useEffect, useState } from "react";

import type { Choice, Client, Notice, Profile, Space, Trade } from "./client";
import { ProfileForm } from "./ProfileForm";
import { Results } from "./Results";
import { Summary } from "./Summary";
import { errorOf } from "./words";

/** What is kept behind a private link. */
export function SpacePage({
  client,
  link,
  trades,
}: {
  client: Client;
  link: string;
  trades: Trade[];
}) {
  const [space, setSpace] = useState<Space>();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    client
      .space(link, controller.signal)
      .then(setSpace)
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setProblem(errorOf(error));
        }
      });
    return () => controller.abort();
  }, [client, link]);

  const attempt = useCallback(async (work: () => Promise<void>) => {
    setBusy(true);
    setProblem("");
    try {
      await work();
    } catch (error) {
      setProblem(errorOf(error));
    } finally {
      setBusy(false);
    }
  }, []);

  function change(profile: Profile) {
    void attempt(async () => {
      await client.change(link, profile);
      setSpace(await client.space(link));
      setVersion((value) => value + 1);
    });
  }

  function choose(notice: Notice, choice: Choice) {
    void attempt(async () => {
      await client.choose(link, notice.id, choice);
      setSpace((old) => old && { ...old, choices: { ...old.choices, [notice.id]: choice } });
    });
  }

  function remove() {
    if (!window.confirm("Delete this description and your choices? This cannot be undone.")) {
      return;
    }
    void attempt(async () => {
      await client.remove(link);
      window.location.hash = "";
    });
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setCopied(true);
    } catch {
      setProblem("The copy failed: copy the address of the page by hand.");
    }
  }

  const fresh = space
    ? [...space.answer.evening, ...space.answer.ask].filter((notice) => notice.new).length
    : 0;

  return (
    <div className="results">
      <h1 className="results-title">Your evenings</h1>
      {problem && (
        <p className="error" role="alert">
          {problem} {!space && <a href="#">Back to the start</a>}
        </p>
      )}
      {!space && !problem && <p role="status">Loading…</p>}
      {space && (
        <>
          <Summary profile={space.profile} trades={trades} />
          <p>
            {fresh
              ? `${fresh} new ${fresh > 1 ? "notices" : "notice"} since your last visit.`
              : "Nothing new since your last visit."}
          </p>
          <details className="correct">
            <summary>Change the description</summary>
            <ProfileForm
              key={version}
              profile={space.profile}
              trades={trades}
              busy={busy}
              onSubmit={change}
            />
          </details>
          <div className="keep">
            <p>
              <b>Keep the address of this page.</b> It is the only key: whoever has it can read and
              change everything, and nobody can find it again. Without a visit for 180 days,
              everything is deleted.
            </p>
            <div className="actions">
              <button type="button" onClick={() => void copy()}>
                {copied ? "Link copied" : "Copy the link"}
              </button>
              <button type="button" className="quiet" disabled={busy} onClick={remove}>
                Delete everything
              </button>
            </div>
          </div>
          <Results
            answer={space.answer}
            reading={space.reading}
            profile={space.profile}
            choices={space.choices}
            onChoose={choose}
            onChange={change}
          />
        </>
      )}
    </div>
  );
}
