// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { Result } from "./RecipeView";
import { kitchenPath } from "./route";
import { useKitchen } from "./state";
import { t } from "./texts";
import { Title } from "./ui";

/** Every dish that a change touched, to read again one by one. */
export function ReviewView() {
  const { whole, secret } = useKitchen();
  const waiting = whole.recipes.filter((recipe) => recipe.review_causes.length > 0);
  return (
    <>
      <Title>{t.reviewTitle}</Title>
      {waiting.length ? (
        <>
          <p>{t.reviewHelp}</p>
          <p className="count" role="status">
            {t.confirmLeft(waiting.length)}
          </p>
          {waiting.map((recipe) => (
            <article key={recipe.id} className="review">
              <h2>{recipe.name}</h2>
              <Result recipe={recipe} />
              <a href={kitchenPath(secret, "recipe", recipe.id)}>{t.openRecipe}</a>
            </article>
          ))}
        </>
      ) : (
        <>
          <p role="status">{t.reviewNothing}</p>
          <a className="button strong" href={kitchenPath(secret)}>
            {t.backToMenu}
          </a>
        </>
      )}
    </>
  );
}
