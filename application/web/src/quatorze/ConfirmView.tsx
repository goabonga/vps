// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import { describe } from "./allergens";
import { ApiError } from "./client";
import { kitchenPath } from "./route";
import { useKitchen } from "./state";
import { t } from "./texts";
import type { Ingredient } from "./types";
import { AllergenPicker, Field, Title } from "./ui";

/** Every ingredient that nobody confirmed, one after the other. */
export function ConfirmView() {
  const { whole, secret } = useKitchen();
  // The ones that wait for later go last.
  const [later, setLater] = useState<string[]>([]);
  const waiting = whole.ingredients.filter((ingredient) => !ingredient.confirmed_at);
  const rank = (ingredient: Ingredient) => later.lastIndexOf(ingredient.id);
  const next = [...waiting].sort((a, b) => rank(a) - rank(b))[0];
  return (
    <>
      <Title>{t.confirmTitle}</Title>
      {next ? (
        <>
          <p className="count" role="status">
            {t.confirmLeft(waiting.length)}
          </p>
          <ConfirmCard
            // Again a new card when it comes back.
            key={`${next.id}/${later.length}`}
            ingredient={next}
            onLater={waiting.length > 1 ? () => setLater([...later, next.id]) : undefined}
          />
        </>
      ) : (
        <>
          <p role="status">{t.confirmNothing}</p>
          <a className="button strong" href={kitchenPath(secret)}>
            {t.backToMenu}
          </a>
        </>
      )}
    </>
  );
}

/** One ingredient: what is suggested is already chosen, and the button says in words what the
 * person is about to confirm. */
export function ConfirmCard({
  ingredient,
  onLater,
  onDone,
  editName = false,
}: {
  ingredient: Ingredient;
  onLater?: () => void;
  onDone?: () => void;
  editName?: boolean;
}) {
  const { act, busy } = useKitchen();
  const [name, setName] = useState(ingredient.name);
  const [supplier, setSupplier] = useState(ingredient.supplier);
  const [contains, setContains] = useState(ingredient.contains);
  const [traces, setTraces] = useState(ingredient.traces);
  // What the starter list expects, and that this person left out.
  const [dropped, setDropped] = useState<string[]>([]);
  const suggestion = ingredient.suggestion;

  const confirm = async (acknowledged: boolean) => {
    let missing: string[] = [];
    const done = await act((api) =>
      api
        .changeIngredient(ingredient.id, {
          name,
          supplier,
          contains,
          traces,
          confirmed: true,
          acknowledged,
        })
        .catch((error: unknown) => {
          if (error instanceof ApiError && error.code === "suggestion_dropped") {
            missing = error.names("missing");
          }
          throw error;
        }),
    );
    setDropped(missing);
    if (done) onDone?.();
  };
  const summary = describe(contains) || t.nothingDeclared;

  return (
    <article className="card confirm">
      {editName ? (
        <Field label={t.ingredientName} value={name} onChange={setName} required />
      ) : (
        <h2>{ingredient.name}</h2>
      )}
      {suggestion && (
        <p className="hint">
          {suggestion.contains.length
            ? t.suggested(describe(suggestion.contains))
            : suggestion.read_label
              ? t.unknownOrVaries
              : t.suggestedNone}{" "}
          {suggestion.read_label && suggestion.contains.length > 0 && t.dependsOnBrand}{" "}
          <strong>{t.readLabel}</strong>
        </p>
      )}
      <AllergenPicker legend={t.containsQuestion} value={contains} onChange={setContains} />
      <details open={traces.length > 0}>
        <summary>{t.tracesQuestion}</summary>
        <AllergenPicker legend={t.traces} help={t.tracesHelp} value={traces} onChange={setTraces} />
      </details>
      <Field label={t.supplier} value={supplier} onChange={setSupplier} />
      {dropped.length > 0 ? (
        <div className="ask" role="alert">
          <p>{t.dropped(describe(dropped))}</p>
          <button type="button" className="strong" onClick={() => setDropped([])}>
            {t.noGoBack}
          </button>
          <button type="button" disabled={busy} onClick={() => void confirm(true)}>
            {t.yesWithout(describe(dropped))}
          </button>
        </div>
      ) : (
        <p className="buttons stick">
          <button
            type="button"
            className="strong"
            disabled={busy || !name.trim()}
            onClick={() => void confirm(false)}
          >
            {t.iConfirm(summary)}
          </button>
          {onLater && (
            <button type="button" className="quiet" onClick={onLater}>
              {t.later}
            </button>
          )}
        </p>
      )}
    </article>
  );
}
