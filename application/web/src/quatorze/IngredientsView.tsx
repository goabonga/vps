// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import { ConfirmCard } from "./ConfirmView";
import { fold } from "./parts";
import { goOn, kitchenPath } from "./route";
import { useKitchen } from "./state";
import { formatDate, t } from "./texts";
import { Allergens, Field, Problem, StateTag, Title } from "./ui";

export function IngredientsView() {
  const { whole, secret } = useKitchen();
  const [search, setSearch] = useState("");
  const shown = whole.ingredients.filter((ingredient) =>
    fold(`${ingredient.name} ${ingredient.supplier}`).includes(fold(search)),
  );
  return (
    <>
      <Title>{t.tabs.ingredients}</Title>
      {whole.ingredients.length === 0 ? (
        <p className="soft">{t.noIngredient}</p>
      ) : (
        <>
          <p className="soft">{t.ingredientsHelp}</p>
          <Field label={t.search} type="search" value={search} onChange={setSearch} />
          <ul className="tickets">
            {shown.map((ingredient) => (
              <li key={ingredient.id}>
                <h2>
                  <a href={kitchenPath(secret, "ingredient", ingredient.id)}>{ingredient.name}</a>
                </h2>
                {ingredient.confirmed_at ? (
                  <span className="soft">
                    {[ingredient.supplier, t.confirmedOn(formatDate(ingredient.confirmed_at))]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                ) : (
                  <StateTag state="to_check" />
                )}
                <Allergens contains={ingredient.contains} traces={ingredient.traces} />
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

export function IngredientView({ id }: { id: string }) {
  const { whole, secret, act, busy } = useKitchen();
  const ingredient = whole.ingredients.find((candidate) => candidate.id === id);
  if (!ingredient) return <Problem>{t.errors.unknown_ingredient}</Problem>;
  const users = whole.recipes.filter((recipe) =>
    recipe.parts.some((part) => part.ingredient === id),
  );
  const leave = () =>
    goOn(kitchenPath(secret, "ingredient", id), kitchenPath(secret, "ingredients"));
  const { name, supplier, contains, traces } = ingredient;
  return (
    <>
      <Title>{name}</Title>
      <p className="soft">
        {users.length ? t.usedIn(users.map((user) => user.name).join(", ")) : t.usedNowhere}
      </p>
      {ingredient.confirmed_at && users.length > 0 && (
        <p>
          <button
            type="button"
            className="warn"
            disabled={busy}
            onClick={() =>
              void act((api) =>
                api.changeIngredient(id, { name, supplier, contains, traces, confirmed: false }),
              )
            }
          >
            {t.productChanged}
          </button>{" "}
          <span className="soft">{t.productChangedHelp}</span>
        </p>
      )}
      <ConfirmCard key={ingredient.confirmed_at} ingredient={ingredient} editName onDone={leave} />
      {users.length === 0 && (
        <button
          type="button"
          className="danger"
          disabled={busy}
          onClick={() =>
            void act((api) => api.removeIngredient(id)).then((done) => {
              if (done) leave();
            })
          }
        >
          {t.deleteIngredient}
        </button>
      )}
    </>
  );
}
