// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";

import { ConfirmView } from "./ConfirmView";
import { ApiError, type KitchenApi, openKitchen } from "./client";
import { IngredientView, IngredientsView } from "./IngredientsView";
import { MenuView } from "./MenuView";
import { forget, remember, setCurrentSecret } from "./memory";
import { messageOf } from "./messages";
import { RecipeView } from "./RecipeView";
import { RecipesView } from "./RecipesView";
import { ReviewView } from "./ReviewView";
import { kitchenPath } from "./route";
import { SettingsView, StartView } from "./SettingsView";
import { KitchenContext } from "./state";
import { t } from "./texts";
import type { Whole } from "./types";
import { Mark, Problem, Waiting } from "./ui";

/** An open kitchen: its data, its tabs, and the view of the address. */
export function Kitchen({
  apiUrl,
  secret,
  view,
  id,
}: {
  apiUrl: string;
  secret: string;
  view: string;
  id: string;
}) {
  const api = useMemo(() => openKitchen(apiUrl, secret), [apiUrl, secret]);
  const [whole, setWhole] = useState<Whole>();
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    (signal?: AbortSignal) =>
      api
        .read(signal)
        .then((answer) => {
          setWhole(answer);
          setError(undefined);
          setCurrentSecret(secret);
          remember({ secret, name: answer.kitchen.name });
        })
        .catch((problem: unknown) => {
          if (signal?.aborted) return;
          if (problem instanceof ApiError && problem.code === "unknown_kitchen") forget(secret);
          setError(problem);
        }),
    [api, secret],
  );

  // Again when someone comes back to the page: another phone may have changed the kitchen.
  useEffect(() => {
    const controller = new AbortController();
    const again = () => {
      if (document.visibilityState === "visible") void load(controller.signal);
    };
    void load(controller.signal);
    document.addEventListener("visibilitychange", again);
    return () => {
      controller.abort();
      document.removeEventListener("visibilitychange", again);
    };
  }, [load]);

  // A message is about the view where it came.
  const [shown, setShown] = useState(`${view}/${id}`);
  if (shown !== `${view}/${id}`) {
    setShown(`${view}/${id}`);
    if (whole) setError(undefined);
  }

  const act = useCallback(
    async (change: (api: KitchenApi) => Promise<Whole>) => {
      setBusy(true);
      setError(undefined);
      try {
        setWhole(await change(api));
        return true;
      } catch (problem) {
        // What this phone shows is old.
        if (problem instanceof ApiError && problem.code === "changed") await load();
        // The card of the ingredient asks about this one by itself.
        const asked = problem instanceof ApiError && problem.code === "suggestion_dropped";
        if (!asked) setError(problem);
        return false;
      } finally {
        setBusy(false);
      }
    },
    [api, load],
  );

  if (!whole) {
    return (
      <Frame>
        {error === undefined ? (
          <Waiting />
        ) : (
          <>
            <Problem>{messageOf(error)}</Problem>
            <p className="buttons">
              <button type="button" onClick={() => void load()}>
                {t.retry}
              </button>
              <a className="button" href="#/">
                {t.home}
              </a>
            </p>
          </>
        )}
      </Frame>
    );
  }

  const tabs = [
    ["menu", t.tabs.menu],
    ["recipes", t.tabs.recipes],
    ["ingredients", t.tabs.ingredients],
    ["settings", t.tabs.settings],
  ] as const;
  const parents: Record<string, string> = { recipe: "recipes", ingredient: "ingredients" };
  const current = parents[view] ?? view;
  return (
    <KitchenContext value={{ secret, api, whole, act, busy }}>
      <Frame name={whole.kitchen.name} example={whole.kitchen.example}>
        {error !== undefined && <Problem>{messageOf(error)}</Problem>}
        <View view={view} id={id} />
      </Frame>
      <nav className="tabs" aria-label={whole.kitchen.name}>
        {tabs.map(([tab, label]) => (
          <a
            key={tab}
            href={kitchenPath(secret, tab)}
            aria-current={tab === current ? "page" : undefined}
          >
            {label}
          </a>
        ))}
      </nav>
    </KitchenContext>
  );
}

function View({ view, id }: { view: string; id: string }) {
  switch (view) {
    case "start":
      return <StartView />;
    case "recipes":
      return <RecipesView />;
    case "recipe":
      return <RecipeView key={id} id={id} />;
    case "confirm":
      return <ConfirmView />;
    case "review":
      return <ReviewView />;
    case "ingredients":
      return <IngredientsView />;
    case "ingredient":
      return <IngredientView key={id} id={id} />;
    case "settings":
      return <SettingsView />;
    default:
      return <MenuView id={id} />;
  }
}

function Frame({
  name,
  example,
  children,
}: {
  name?: string;
  example?: boolean;
  children: ReactNode;
}) {
  return (
    <div className="kitchen">
      <header className="cloth">
        <a href="#/" aria-label={t.home}>
          <Mark />
        </a>
        {name && <p className="name">{name}</p>}
      </header>
      {example && <aside className="example">{t.example}</aside>}
      <main>{children}</main>
    </div>
  );
}
