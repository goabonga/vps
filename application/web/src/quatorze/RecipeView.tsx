// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useEffect, useId, useState } from "react";

import { type Draft, addParts, choices, fold, ofName, readParts, toChange } from "./parts";
import { goOn, kitchenPath } from "./route";
import { useKitchen } from "./state";
import { t } from "./texts";
import type { CatalogueEntry, Recipe, RecipeChange } from "./types";
import { AllergenPicker, DangerButton, Field, OriginList, Problem, StateTag, Title } from "./ui";

/** A recipe: what it holds, then how it is made. The id is "new" or "base" for a new one, or
 * "new-<menu>" for a dish that goes on a menu. */
export function RecipeView({ id }: { id: string }) {
  const { whole } = useKitchen();
  const recipe = whole.recipes.find((candidate) => candidate.id === id);
  const isNew = id === "base" || id.startsWith("new");
  if (!recipe && !isNew) return <Problem>{t.errors.unknown_recipe}</Problem>;
  const title = recipe?.name ?? (id === "base" ? t.newBaseTitle : t.newDishTitle);
  return (
    <>
      <Title>{title}</Title>
      {recipe && <Result recipe={recipe} />}
      <RecipeForm
        recipe={recipe}
        base={id === "base"}
        menu={id.startsWith("new-") ? id.slice("new-".length) : ""}
      />
    </>
  );
}

/** What the recipe holds, and whether someone must do something about it. */
export function Result({ recipe }: { recipe: Recipe }) {
  const { secret, act, busy } = useKitchen();
  const contains = Object.keys(recipe.contains);
  const traces = Object.keys(recipe.traces);
  return (
    <section className="card result">
      <h2>
        {t.result}{" "}
        {(recipe.dish || recipe.state === "to_check") && <StateTag state={recipe.state} />}
      </h2>
      {recipe.review_causes.length > 0 && <p>{t.changed(recipe.review_causes.join(", "))}</p>}
      <h3>{t.contains}</h3>
      {contains.length ? <OriginList origins={recipe.contains} /> : <p>{t.none}</p>}
      {traces.length > 0 && (
        <>
          <h3>{t.traces}</h3>
          <OriginList origins={recipe.traces} own={recipe.name} />
        </>
      )}
      {recipe.empty.length > 0 && (
        <p className="warning">{t.emptyRecipes(recipe.empty.join(", "))}</p>
      )}
      {recipe.unconfirmed.length > 0 && (
        <p className="buttons">
          <a className="button strong" href={kitchenPath(secret, "confirm")}>
            {t.confirmThese(recipe.unconfirmed.join(", "))}
          </a>
        </p>
      )}
      {recipe.state === "to_review" && (
        <p className="buttons">
          <button
            type="button"
            className="strong"
            disabled={busy}
            onClick={() => void act((api) => api.approveRecipe(recipe.id, contains, traces))}
          >
            {t.approve}
          </button>
        </p>
      )}
    </section>
  );
}

function RecipeForm({ recipe, base, menu }: { recipe?: Recipe; base: boolean; menu: string }) {
  const { whole, secret, act, busy } = useKitchen();
  const sectionList = useId();
  const dish = recipe?.dish ?? !base;
  const known = choices(whole, recipe?.id);
  const [name, setName] = useState(recipe?.name ?? "");
  const [section, setSection] = useState("");
  const [traces, setTraces] = useState(recipe?.own_traces ?? []);
  const [text, setText] = useState("");
  const [parts, setParts] = useState<Draft[]>(() =>
    (recipe?.parts ?? []).flatMap((part) =>
      known.filter((choice) => choice.key === (part.ingredient ?? part.recipe)),
    ),
  );

  const here = window.location.hash;
  const save = async (event: FormEvent) => {
    event.preventDefault();
    // What is still in the box counts: nobody must lose an ingredient for a missing tap.
    const all = addParts(parts, readParts(text, known));
    const change: RecipeChange = {
      name,
      dish,
      traces,
      parts: all.map(toChange),
    };
    const saved = await act((api) =>
      recipe ? api.changeRecipe(recipe.id, change) : api.addRecipe(change, menu, section),
    );
    if (saved) goOn(here, kitchenPath(secret, menu ? "menu" : "recipes", menu));
  };
  const sections = whole.menus.flatMap((other) => other.dishes.map(({ section }) => section));

  return (
    <form className="recipe" onSubmit={(event) => void save(event)}>
      <Field label={dish ? t.dishName : t.baseName} value={name} onChange={setName} required />
      {menu && (
        <>
          <Field label={t.section} value={section} onChange={setSection} list={sectionList} />
          <datalist id={sectionList}>
            {[...new Set([...t.sections, ...sections])].filter(Boolean).map((option) => (
              <option key={option} value={option} />
            ))}
          </datalist>
        </>
      )}
      <PartsField parts={parts} known={known} text={text} onText={setText} onParts={setParts} />
      <details open={traces.length > 0}>
        <summary>{t.kitchenTraces}</summary>
        <AllergenPicker
          legend={t.traces}
          help={t.kitchenTracesHelp}
          value={traces}
          onChange={setTraces}
        />
      </details>
      <p className="buttons stick">
        <button type="submit" className="strong" disabled={busy}>
          {t.save}
        </button>
      </p>
      {recipe && (
        <DangerButton
          label={t.deleteRecipe}
          warning={t.deleteRecipeConfirm}
          onConfirm={() => {
            void act((api) => api.removeRecipe(recipe.id)).then((done) => {
              if (done) goOn(here, kitchenPath(secret, "recipes"));
            });
          }}
        />
      )}
    </form>
  );
}

/** The quick entry: type, tap a suggestion or press Enter, and again. */
function PartsField({
  parts,
  known,
  text,
  onText,
  onParts,
}: {
  parts: Draft[];
  known: Draft[];
  text: string;
  onText: (text: string) => void;
  onParts: (parts: Draft[]) => void;
}) {
  const inputId = useId();
  const catalogue = useCatalogue();
  const comma = Math.max(text.lastIndexOf(","), text.lastIndexOf(";"));
  const typed = fold(text.slice(comma + 1));
  const taken = new Set(parts.map((part) => part.key));
  const names = new Set(known.map((choice) => fold(choice.label)));
  const starters = catalogue
    .map((entry) => ofName(entry.name))
    .filter((starter) => !names.has(fold(starter.label)));
  // The ones that begin with what was typed first, and the shortest first.
  const matches = typed
    ? [...known, ...starters]
        .filter((choice) => !taken.has(choice.key) && fold(choice.label).includes(typed))
        .sort(
          (a, b) =>
            Number(fold(b.label).startsWith(typed)) - Number(fold(a.label).startsWith(typed)) ||
            a.label.length - b.label.length,
        )
        .slice(0, 6)
    : [];

  const add = (last: Draft[]) => {
    const before = readParts(text.slice(0, comma + 1), known);
    onParts(addParts(parts, [...before, ...last]));
    onText("");
    document.getElementById(inputId)?.focus();
  };

  return (
    <fieldset className="parts">
      <legend>{t.parts}</legend>
      <label htmlFor={inputId}>{t.partInput}</label>
      <div className="entry">
        <input
          id={inputId}
          value={text}
          placeholder={t.partPlaceholder}
          autoComplete="off"
          autoCapitalize="none"
          enterKeyHint="done"
          onChange={(event) => onText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && text.trim()) {
              event.preventDefault();
              add(readParts(text.slice(comma + 1), known));
            }
          }}
        />
        <button type="button" onClick={() => add(readParts(text.slice(comma + 1), known))}>
          {t.add}
        </button>
      </div>
      {matches.length > 0 && (
        <ul className="matches" aria-label={t.matches}>
          {matches.map((match) => (
            <li key={match.key}>
              <button type="button" onClick={() => add([match])}>
                {match.label} {match.kind === "base" && <small>{t.base}</small>}
              </button>
            </li>
          ))}
        </ul>
      )}
      <p className="soft">{t.partsHelp}</p>
      {parts.length ? (
        <ul>
          {parts.map((part) => (
            <li key={part.key}>
              <span>
                {part.label}{" "}
                {part.kind !== "ingredient" && (
                  <small className="soft">{part.kind === "base" ? t.base : t.newPart}</small>
                )}
              </span>
              <button
                type="button"
                className="quiet"
                aria-label={t.removePart(part.label)}
                onClick={() => onParts(parts.filter((other) => other !== part))}
              >
                ✕
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="soft">{t.noPart}</p>
      )}
    </fieldset>
  );
}

/** The starter list, for its names only. Without it, one types a little more. */
function useCatalogue(): CatalogueEntry[] {
  const { api } = useKitchen();
  const [entries, setEntries] = useState<CatalogueEntry[]>([]);
  useEffect(() => {
    api
      .catalogue()
      .then(setEntries)
      .catch(() => {});
  }, [api]);
  return entries;
}
