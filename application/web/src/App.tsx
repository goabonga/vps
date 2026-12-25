// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { ApiError, Escales, type Refusal } from "./api";
import { Catalogue } from "./Catalogue";
import { fromServices, type Reading, toSend } from "./compose";
import type { AppConfig } from "./config";
import { Departure, Manifest } from "./Departure";
import { EXAMPLE } from "./example";
import { Keep, type Saving } from "./Keep";
import { toMarkdown } from "./markdown";
import { Route } from "./Route";
import { State } from "./State";
import { tasksOf } from "./tasks";
import { texts } from "./texts";
import type { Known, Plan } from "./types";

/** The secret of the address. What follows the # is not sent by the browser. */
function secretOfAddress(): string | null {
  return /^#\/s\/([\w-]{43})$/.exec(window.location.hash)?.[1] ?? null;
}

function withoutSecret(): string {
  return window.location.pathname + window.location.search;
}

const refusalOf = (error: unknown): Refusal => (error instanceof ApiError ? error.refusal : "away");

export function App({ config }: { config: AppConfig }) {
  const api = useMemo(() => new Escales(config.apiUrl), [config.apiUrl]);

  const [catalogue, setCatalogue] = useState<Known[] | null>(null);
  const [text, setText] = useState("");
  const [reading, setReading] = useState<Reading | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [done, setDone] = useState<ReadonlySet<string>>(new Set());
  const [secret, setSecret] = useState(secretOfAddress);
  const [keptUntil, setKeptUntil] = useState<string | null>(null);
  const [saving, setSaving] = useState<Saving | null>(null);
  const [removed, setRemoved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<Refusal | null>(null);
  // Goes up to load everything again, after an error or for another address.
  const [attempt, setAttempt] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    document.title = `${texts.title}: ${texts.tagline}`;
  }, []);

  // The catalogue, and the stack of the address when it has a secret.
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const load = async () => {
      const known = await api.catalogue(signal);
      setCatalogue(known);
      const opened = secretOfAddress();
      if (opened) {
        const stack = await api.open(opened, signal);
        const found = fromServices(stack.services, known);
        const route = await api.plan(toSend(found), signal);
        setReading({ found, ignored: [] });
        setDone(new Set(stack.done));
        setKeptUntil(stack.kept_until);
        setPlan(route);
      }
    };
    load().catch((error: unknown) => {
      if (!signal.aborted) {
        setRefusal(refusalOf(error));
      }
    });
    return () => controller.abort();
  }, [api, attempt]);

  // Another link pasted in the same tab.
  useEffect(() => {
    const change = () => {
      setSecret(secretOfAddress());
      setPlan(null);
      setReading(null);
      setDone(new Set());
      setRefusal(null);
      setAttempt((count) => count + 1);
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);

  // What is ticked is saved a moment later, and the last change always wins.
  const changed = useRef(false);
  useEffect(() => {
    if (!changed.current || !secret || !reading) {
      return;
    }
    let current = true;
    const timer = setTimeout(() => {
      changed.current = false;
      setSaving("saving");
      api.replace(secret, toSend(reading.found), [...done]).then(
        (stack) => {
          if (current) {
            setSaving("saved");
            setKeptUntil(stack.kept_until);
          }
        },
        (error: unknown) => {
          if (current) {
            setSaving("failed");
            setRefusal(refusalOf(error));
          }
        },
      );
    }, 400);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [api, secret, reading, done]);

  const tick = useCallback((task: string, on: boolean) => {
    changed.current = true;
    setRefusal(null);
    setDone((before) => {
      const after = new Set(before);
      if (on) {
        after.add(task);
      } else {
        after.delete(task);
      }
      return after;
    });
  }, []);

  const trace = async () => {
    if (!reading) {
      return;
    }
    setBusy(true);
    setRefusal(null);
    try {
      setPlan(await api.plan(toSend(reading.found)));
      // The keyboard and the screen readers follow.
      requestAnimationFrame(() => heading.current?.focus());
    } catch (error) {
      setRefusal(refusalOf(error));
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    if (!reading) {
      return;
    }
    setSaving("saving");
    setRefusal(null);
    try {
      const made = await api.save(toSend(reading.found), [...done]);
      window.history.replaceState(null, "", `${withoutSecret()}#/s/${made.secret}`);
      setSecret(made.secret);
      setKeptUntil(made.kept_until);
      setSaving("saved");
    } catch (error) {
      setSaving(null);
      setRefusal(refusalOf(error));
    }
  };

  const restart = () => {
    window.history.replaceState(null, "", withoutSecret());
    setSecret(null);
    setKeptUntil(null);
    setSaving(null);
    setPlan(null);
    setReading(null);
    setDone(new Set());
    setText("");
    setRefusal(null);
    if (!catalogue) {
      setAttempt((count) => count + 1);
    }
  };

  const remove = async () => {
    if (!secret) {
      return;
    }
    try {
      await api.remove(secret);
      restart();
      setRemoved(true);
    } catch (error) {
      setRefusal(refusalOf(error));
    }
  };

  const download = () => {
    if (!plan || !reading || !catalogue) {
      return;
    }
    const content = toMarkdown(plan, reading.found, done, catalogue);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([content], { type: "text/markdown" }));
    link.download = "escales.md";
    link.click();
    URL.revokeObjectURL(link.href);
  };

  const loading = refusal === null && (catalogue === null || (secret !== null && plan === null));
  const tasks =
    plan && reading ? plan.steps.flatMap((s) => tasksOf(s, reading.found[s.service])) : [];

  return (
    <>
      <header>
        <div className="frame">
          <p className="name">{texts.title}</p>
        </div>
      </header>
      <main className="frame">
        {!plan && (
          <div className="pitch">
            <h1>{texts.tagline}</h1>
            <p>{texts.pitch}</p>
          </div>
        )}
        {removed && !reading && (
          <p className="note" role="status">
            {texts.removed}
          </p>
        )}
        {refusal && (
          <div className="alert" role="alert">
            <p>{texts.refusals[refusal]}</p>
            {(!catalogue || (secret && !plan)) && (
              <div className="actions">
                {refusal !== "gone" && (
                  <button
                    type="button"
                    onClick={() => {
                      setRefusal(null);
                      setAttempt((count) => count + 1);
                    }}
                  >
                    {texts.retry}
                  </button>
                )}
                {secret && (
                  <button type="button" onClick={restart}>
                    {texts.restart}
                  </button>
                )}
              </div>
            )}
          </div>
        )}
        {loading && <p role="status">{secret ? texts.tracing : texts.loading}</p>}
        {catalogue && !secret && !reading && (
          <Departure
            catalogue={catalogue}
            text={text}
            onText={setText}
            onRead={(read) => {
              setRemoved(false);
              setReading(read);
            }}
          />
        )}
        {catalogue && !secret && reading && !plan && (
          <Manifest
            reading={reading}
            example={text === EXAMPLE}
            busy={busy}
            onChange={(found) => setReading({ ...reading, found })}
            onTrace={() => void trace()}
            onBack={() => {
              setReading(null);
              setRefusal(null);
            }}
          />
        )}
        {catalogue && plan && reading && (
          <section aria-labelledby="route">
            <div className="log">
              <h1 id="route" ref={heading} tabIndex={-1}>
                {texts.route}
              </h1>
              {tasks.length > 0 && (
                <>
                  <p>
                    {texts.stops(plan.steps.length)}.{" "}
                    {texts.progress(tasks.filter(({ id }) => done.has(id)).length, tasks.length)}.
                  </p>
                  <progress
                    aria-label={texts.route}
                    value={tasks.filter(({ id }) => done.has(id)).length}
                    max={tasks.length}
                  />
                </>
              )}
              <div className="actions">
                {!secret && (
                  <button type="button" onClick={() => setPlan(null)}>
                    {texts.back}
                  </button>
                )}
                <button type="button" onClick={download}>
                  {texts.markdown}
                </button>
                <button type="button" onClick={restart}>
                  {texts.restart}
                </button>
              </div>
            </div>
            {text === EXAMPLE && <p className="note">{texts.exampleNote}</p>}
            <Route
              plan={plan}
              services={reading.found}
              catalogue={catalogue}
              done={done}
              onTick={tick}
            />
            <Keep
              link={secret && `${window.location.origin}${withoutSecret()}#/s/${secret}`}
              keptUntil={keptUntil}
              saving={saving}
              onSave={() => void save()}
              onRemove={() => void remove()}
            />
          </section>
        )}
        {catalogue && !plan && !secret && <Catalogue catalogue={catalogue} />}
        <section aria-labelledby="limits">
          <h2 id="limits">{texts.limits}</h2>
          <ul>
            {texts.limitsList.map((limit) => (
              <li key={limit}>{limit}</li>
            ))}
          </ul>
        </section>
      </main>
      <footer className="frame">
        <State config={config} title={texts.state} />
      </footer>
    </>
  );
}
