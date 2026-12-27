// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useEffect, useState } from "react";

import { type ApiState, fetchApiState } from "./api";
import type { AppConfig } from "./config";
import { type Reference, fetchReference, secretIn } from "./decalage/client";
import { type Curve, buildCurve, fillFromDays } from "./decalage/curve";
import { DEMO_HABITS, demoFiles } from "./decalage/demo";
import type { Habit } from "./decalage/habit";
import { Home, MAX_FILES } from "./decalage/Home";
import { Kept } from "./decalage/Kept";
import { FileError, type MeterFile, readMeterFile } from "./decalage/meter";
import { type Opened, Report } from "./decalage/Report";
import { wallAt } from "./decalage/time";
import { PROBLEMS } from "./decalage/words";

/** The versions of what runs, for who looks after it. */
function Status({ config }: { config: AppConfig }) {
  // undefined while the api has not answered, null when it cannot be reached.
  const [api, setApi] = useState<ApiState | null>();

  useEffect(() => {
    const controller = new AbortController();
    fetchApiState(config.apiUrl, controller.signal)
      .then(setApi)
      .catch(() => {
        if (!controller.signal.aborted) setApi(null);
      });
    return () => controller.abort();
  }, [config.apiUrl]);

  const health = api === undefined ? "…" : api?.healthy ? "healthy" : "unavailable";
  return (
    <dl className="status">
      <dt>api</dt>
      <dd data-testid="api-health">{health}</dd>
      <dt>api version</dt>
      <dd data-testid="api-version">{api === undefined ? "…" : api?.version || "unknown"}</dd>
      <dt>web version</dt>
      <dd data-testid="web-version">{__APP_VERSION__}</dd>
      <dt>ssr version</dt>
      <dd data-testid="ssr-version">{config.ssrVersion || "development"}</dd>
    </dl>
  );
}

const inWords = (error: unknown) =>
  PROBLEMS[error instanceof FileError ? error.problem : "unreadable"];

/** Reads the files one after the other: a year of them must not fill the memory. */
async function open(
  files: { name: string; read: () => Promise<ArrayBuffer> }[],
): Promise<{ curve: Curve; refused: string[] }> {
  if (files.length > MAX_FILES) throw new FileError("too_many");
  const read: MeterFile[] = [];
  const refused: string[] = [];
  let problem: unknown;
  for (const file of files) {
    try {
      read.push(await readMeterFile(new Uint8Array(await file.read())));
    } catch (error) {
      problem ??= error;
      refused.push(`${file.name}: ${inWords(error)}`);
    }
  }
  if (!read.length) throw problem ?? new FileError("empty");
  const curve = fillFromDays(buildCurve(read));
  if (curve.wh.every(Number.isNaN)) throw new FileError("empty");
  return { curve, refused };
}

export function App({ config }: { config: AppConfig }) {
  const [reference, setReference] = useState<Reference | null>();
  const [attempt, setAttempt] = useState(0);
  const [today] = useState(() => wallAt(Date.now()).date);
  const [opened, setOpened] = useState<Opened>();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [secret, setSecret] = useState(() => secretIn(window.location.hash));

  useEffect(() => {
    let current = true;
    fetchReference(config.apiUrl).then(
      (found) => current && setReference(found),
      () => current && setReference(null),
    );
    return () => {
      current = false;
    };
  }, [config.apiUrl, attempt]);

  useEffect(() => {
    const follow = () => setSecret(secretIn(window.location.hash));
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);

  const show = async (
    files: { name: string; read: () => Promise<ArrayBuffer> }[],
    habits: Habit[],
    demo: boolean,
  ) => {
    if (!files.length) return;
    setBusy(true);
    setProblem("");
    try {
      const { curve, refused } = await open(files);
      setOpened({ curve, refused, habits, demo, kva: demo ? 9 : 6 });
      window.scrollTo?.({ top: 0 });
    } catch (error) {
      setProblem(
        error instanceof FileError && error.problem === "empty" && files.length === 1
          ? "I need at least a week of the load curve: the daily energy alone does not tell the hours."
          : inWords(error),
      );
    } finally {
      setBusy(false);
    }
  };
  const showFiles = (files: File[]) =>
    show(
      files.map((file) => ({ name: file.name, read: () => file.arrayBuffer() })),
      [],
      false,
    );
  const showDemo = (kind: "year" | "five") => {
    const encode = (text: string) => new TextEncoder().encode(text).buffer as ArrayBuffer;
    return show(
      demoFiles(kind).map(({ name, text }) => ({ name, read: async () => encode(text) })),
      DEMO_HABITS,
      true,
    );
  };
  const goHome = () => {
    window.history.replaceState(null, "", window.location.pathname);
    setSecret(undefined);
    setOpened(undefined);
  };

  return (
    <>
      <header className="top">
        <a
          href="#"
          className="brand"
          onClick={(event) => {
            event.preventDefault();
            goHome();
          }}
        >
          Décalage
        </a>
        <span>which tariff, at which hours</span>
      </header>
      <main>
        {problem && (
          <p className="note warn problem" role="alert">
            {problem}
          </p>
        )}
        {reference === null && (
          <p className="note warn problem" role="alert">
            The prices could not be read.{" "}
            <button
              type="button"
              className="quiet"
              onClick={() => {
                setReference(undefined);
                setAttempt(attempt + 1);
              }}
            >
              Try again
            </button>
          </p>
        )}
        {secret && reference ? (
          <Kept
            key={secret}
            apiUrl={config.apiUrl}
            secret={secret}
            reference={reference}
            onClose={goHome}
          />
        ) : opened && reference ? (
          <Report
            apiUrl={config.apiUrl}
            reference={reference}
            opened={opened}
            today={today}
            onClose={() => setOpened(undefined)}
          />
        ) : (
          !secret && <Home busy={busy} onFiles={showFiles} onDemo={showDemo} />
        )}
      </main>
      <footer>
        <p>
          <span lang="fr">Décalage</span> is the French word for a shift in time. The page has no
          link with a supplier or with the company that runs the network, and recommends no offer.
          No account, no cookie, no audience measurement.
        </p>
        <Status config={config} />
      </footer>
    </>
  );
}
