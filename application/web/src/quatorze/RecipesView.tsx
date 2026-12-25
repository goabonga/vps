// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { kitchenPath } from "./route";
import { useKitchen } from "./state";
import { t } from "./texts";
import type { Recipe } from "./types";
import { Allergens, StateTag, Title } from "./ui";

export function RecipesView() {
  const { whole, secret } = useKitchen();
  const dishes = whole.recipes.filter((recipe) => recipe.dish);
  const bases = whole.recipes.filter((recipe) => !recipe.dish);
  return (
    <>
      <Title>{t.tabs.recipes}</Title>
      <section>
        <h2>{t.dishes}</h2>
        <RecipeList recipes={dishes} empty={t.noDish} />
        <a className="button" href={kitchenPath(secret, "recipe", "new")}>
          {t.addDish}
        </a>
      </section>
      <section>
        <h2>{t.bases}</h2>
        <p className="soft">{t.recipesHelp}</p>
        <RecipeList recipes={bases} empty={t.noBase} />
        <a className="button" href={kitchenPath(secret, "recipe", "base")}>
          {t.addBase}
        </a>
      </section>
    </>
  );
}

function RecipeList({ recipes, empty }: { recipes: Recipe[]; empty: string }) {
  if (!recipes.length) return <p className="soft">{empty}</p>;
  return (
    <ul className="tickets">
      {recipes.map((recipe) => (
        <Ticket key={recipe.id} recipe={recipe} />
      ))}
    </ul>
  );
}

/** A recipe in a list: its name, its state and its allergens. */
export function Ticket({ recipe }: { recipe: Recipe }) {
  const { secret } = useKitchen();
  return (
    <li>
      <h3>
        <a href={kitchenPath(secret, "recipe", recipe.id)}>{recipe.name}</a>
      </h3>
      {(recipe.dish || recipe.state === "to_check") && <StateTag state={recipe.state} />}
      <Allergens contains={Object.keys(recipe.contains)} traces={Object.keys(recipe.traces)} />
    </li>
  );
}
