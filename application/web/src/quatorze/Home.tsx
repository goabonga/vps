// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import { openApi } from "./client";
import { type Known, knownKitchens, remember } from "./memory";
import { messageOf } from "./messages";
import { kitchenPath } from "./route";
import { t } from "./texts";
import { Field, Mark, Problem } from "./ui";

export function Home({ apiUrl }: { apiUrl: string }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const [known] = useState<Known[]>(knownKitchens);

  const open = async (create: () => Promise<{ secret: string }>, title: string, view: string) => {
    setBusy(true);
    setError(undefined);
    try {
      const { secret } = await create();
      remember({ secret, name: title });
      window.location.hash = kitchenPath(secret, view);
    } catch (problem) {
      setError(problem);
      setBusy(false);
    }
  };
  const start = (event: FormEvent) => {
    event.preventDefault();
    const menu = t.tabs.menu;
    void open(() => openApi(apiUrl).create(name, menu), name, "start");
  };

  return (
    <div className="home">
      <header className="cloth">
        <Mark />
      </header>
      <main>
        <p className="brand">Quatorze</p>
        <h1>{t.tagline}</h1>
        <p className="lead">{t.intro}</p>
        {known.length > 0 && (
          <section>
            <h2>{t.onThisDevice}</h2>
            <ul className="links">
              {known.map((kitchen) => (
                <li key={kitchen.secret}>
                  <a href={kitchenPath(kitchen.secret)}>{kitchen.name}</a>
                </li>
              ))}
            </ul>
          </section>
        )}
        <form className="card" onSubmit={start}>
          <Field
            label={t.kitchenName}
            placeholder={t.kitchenExample}
            value={name}
            onChange={setName}
            required
          />
          <button type="submit" className="strong" disabled={busy}>
            {t.start}
          </button>
          <p className="soft">{t.noAccount}</p>
          {error !== undefined && <Problem>{messageOf(error)}</Problem>}
        </form>
        <p className="aside">
          <button
            type="button"
            disabled={busy}
            onClick={() => void open(openApi(apiUrl).example, t.example, "menu")}
          >
            {t.seeExample}
          </button>{" "}
          <span className="soft">{t.exampleNote}</span>
        </p>
        <section>
          <h2>{t.how}</h2>
          <ol className="steps">
            {t.steps.map(([title, text]) => (
              <li key={title}>
                <strong>{title}</strong>
                <span>{text}</span>
              </li>
            ))}
          </ol>
        </section>
        <section>
          <h2>{t.lawTitle}</h2>
          <p>{t.law}</p>
          <p>{t.limits}</p>
          <p>{t.privacy}</p>
        </section>
      </main>
    </div>
  );
}
