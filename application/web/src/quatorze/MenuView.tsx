// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import { describe } from "./allergens";
import { Ticket } from "./RecipesView";
import { absolute, kitchenPath, printPath, publicPath } from "./route";
import { bySection } from "./sections";
import { useKitchen } from "./state";
import { formatDate, t } from "./texts";
import type { Change, Menu, MenuDish } from "./types";
import { DangerButton, Field, QrCode, Title } from "./ui";

/** A menu: its dishes, its sheet, its public page and its past versions. */
export function MenuView({ id }: { id: string }) {
  const { whole, secret } = useKitchen();
  const [organising, setOrganising] = useState(false);
  const menu = whole.menus.find((candidate) => candidate.id === id) ?? whole.menus[0];
  if (!menu) return <NewMenu />;
  const recipes = new Map(whole.recipes.map((recipe) => [recipe.id, recipe]));
  const add = (
    <a className="button" href={kitchenPath(secret, "recipe", `new-${menu.id}`)}>
      {t.addDish}
    </a>
  );
  return (
    <>
      <Title>{menu.name}</Title>
      {menu.event_date && <p>{t.forEvent(formatDate(menu.event_date))}</p>}
      {whole.menus.length > 1 && (
        <nav className="menus" aria-label={t.chooseMenu}>
          {whole.menus.map((other) => (
            <a
              key={other.id}
              href={kitchenPath(secret, "menu", other.id)}
              aria-current={other === menu ? "true" : undefined}
            >
              {other.name}
            </a>
          ))}
        </nav>
      )}
      {menu.dishes.length === 0 ? (
        <section className="card empty">
          <h2>{t.menuEmpty}</h2>
          <p>{t.menuEmptyHelp}</p>
          {add}
        </section>
      ) : (
        <SheetPanel menu={menu} />
      )}
      {organising ? (
        <Organise key={menu.id} menu={menu} />
      ) : (
        bySection(menu.dishes).map(([section, dishes]) => (
          <section key={section}>
            <h2>{section || t.noSection}</h2>
            <ul className="tickets">
              {dishes.map((dish) => {
                const recipe = recipes.get(dish.recipe);
                return recipe && <Ticket key={dish.recipe} recipe={recipe} />;
              })}
            </ul>
          </section>
        ))
      )}
      <p className="buttons">
        {menu.dishes.length > 0 && add}
        {whole.recipes.some((recipe) => recipe.dish) && (
          <button
            type="button"
            aria-expanded={organising}
            onClick={() => setOrganising(!organising)}
          >
            {organising ? t.organiseDone : t.organise}
          </button>
        )}
      </p>
      {menu.sheets.length > 0 && <PublicPage menu={menu} />}
      {menu.sheets.length > 0 && <History menu={menu} />}
      <OtherMenu key={`other/${menu.id}`} menu={menu} />
    </>
  );
}

/** Where the sheet is: what blocks it, what it would change, or that it is up to date. */
function SheetPanel({ menu }: { menu: Menu }) {
  const { whole, secret, act, busy } = useKitchen();
  const mine = new Set(menu.dishes.map((dish) => dish.recipe));
  const dishes = whole.recipes.filter((recipe) => mine.has(recipe.id));
  const unconfirmed = new Set(dishes.flatMap((dish) => dish.unconfirmed));
  const empty = new Set(dishes.flatMap((dish) => dish.empty));
  const toReview = dishes.filter((dish) => dish.review_causes.length > 0);
  const blocked = dishes.some((dish) => dish.state !== "ready");
  const last = menu.sheets[0];
  return (
    <section className={`card sheet ${blocked || !menu.current ? "late" : ""}`}>
      <h2>{t.publishTitle}</h2>
      <p>
        {last ? t.published(last.number, formatDate(last.published_at)) : t.neverPublished}{" "}
        {last && (menu.current && !blocked ? t.upToDate : <strong>{t.outdated}</strong>)}
      </p>
      {blocked && (
        <>
          <p>{t.blocked}</p>
          <ul className="todo">
            {unconfirmed.size > 0 && (
              <li>
                <a className="button strong" href={kitchenPath(secret, "confirm")}>
                  {t.toConfirm(unconfirmed.size)}
                </a>
              </li>
            )}
            {empty.size > 0 && <li>{t.emptyRecipes([...empty].join(", "))}</li>}
            {toReview.length > 0 && (
              <li>
                <a className="button" href={kitchenPath(secret, "review")}>
                  {t.toReview(toReview.length)}
                </a>
              </li>
            )}
          </ul>
        </>
      )}
      {!blocked && !menu.current && (
        <>
          {last ? <Changes changes={menu.changes} /> : <p>{t.firstSheet}</p>}
          <p className="soft">{t.attest}</p>
          <button
            type="button"
            className="strong"
            disabled={busy}
            onClick={() => void act((api) => api.publish(menu.id, menu.digest))}
          >
            {t.publish((last?.number ?? 0) + 1)}
          </button>
        </>
      )}
      {!blocked && menu.current && last && (
        <>
          <p className="buttons">
            <a className="button strong" href={printPath(menu.id, last.number)}>
              {t.printTable}
            </a>
          </p>
          {last.number > 1 && <p className="soft">{t.replacePaper}</p>}
        </>
      )}
    </section>
  );
}

function Changes({ changes }: { changes: Change[] }) {
  if (!changes.length) return <p>{t.noAllergenChange}</p>;
  const say = (codes: string[]) => {
    const traces = codes
      .filter((code) => code.startsWith("traces/"))
      .map((code) => code.slice("traces/".length));
    const contains = codes.filter((code) => !code.startsWith("traces/"));
    return [contains.length && describe(contains), traces.length && t.tracesOf(describe(traces))]
      .filter(Boolean)
      .join(", ");
  };
  return (
    <ul className="changes">
      {changes.map((change, index) => (
        <li key={index}>
          <strong>{change.name}</strong> {change.kind === "new" && t.newDish}
          {change.kind === "gone" && t.goneDish}
          {change.added && change.added.length > 0 && <span>+ {say(change.added)} </span>}
          {change.removed && change.removed.length > 0 && <span>− {say(change.removed)}</span>}
        </li>
      ))}
    </ul>
  );
}

/** The order of the dishes, and the ones that are on the menu. */
function Organise({ menu }: { menu: Menu }) {
  const { whole, act, busy } = useKitchen();
  const names = new Map(whole.recipes.map((recipe) => [recipe.id, recipe.name]));
  const others = whole.recipes.filter(
    (recipe) => recipe.dish && !menu.dishes.some((dish) => dish.recipe === recipe.id),
  );
  const save = (dishes: MenuDish[]) =>
    void act((api) =>
      api.changeMenu(menu.id, { name: menu.name, event_date: menu.event_date }, dishes),
    );
  const swap = (from: number, to: number) => {
    const dishes = [...menu.dishes];
    const [moved, other] = [dishes[from], dishes[to]];
    if (!moved || !other) return;
    // Past the end of its section, a dish takes the next one.
    dishes[from] = other;
    dishes[to] = other.section === moved.section ? moved : { ...moved, section: other.section };
    save(dishes);
  };
  return (
    <section>
      <h2>{t.organise}</h2>
      <ol className="organise">
        {menu.dishes.map((dish, index) => {
          const name = names.get(dish.recipe) ?? "";
          return (
            <li key={dish.recipe}>
              <span>
                {name}
                <input
                  aria-label={t.sectionOf(name)}
                  defaultValue={dish.section}
                  key={dish.section}
                  maxLength={120}
                  placeholder={t.section}
                  onBlur={(event) => {
                    const section = event.target.value.trim();
                    if (section === dish.section) return;
                    save(
                      menu.dishes.map((other) => (other === dish ? { ...dish, section } : other)),
                    );
                  }}
                />
              </span>
              <button
                type="button"
                aria-label={t.up(name)}
                disabled={busy || index === 0}
                onClick={() => swap(index, index - 1)}
              >
                ↑
              </button>
              <button
                type="button"
                aria-label={t.down(name)}
                disabled={busy || index === menu.dishes.length - 1}
                onClick={() => swap(index, index + 1)}
              >
                ↓
              </button>
              <button
                type="button"
                aria-label={t.takeOff(name)}
                disabled={busy}
                onClick={() => save(menu.dishes.filter((other) => other !== dish))}
              >
                ✕
              </button>
            </li>
          );
        })}
      </ol>
      {others.length > 0 && (
        <>
          <h3>{t.otherDishes}</h3>
          <ul className="organise">
            {others.map((recipe) => (
              <li key={recipe.id}>
                <span>{recipe.name}</span>
                <button
                  type="button"
                  aria-label={t.putOn(recipe.name)}
                  disabled={busy}
                  onClick={() => save([...menu.dishes, { recipe: recipe.id, section: "" }])}
                >
                  +
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function PublicPage({ menu }: { menu: Menu }) {
  return (
    <section className="public-link">
      <h2>{t.qrTitle}</h2>
      <QrCode text={absolute(publicPath(menu.code))} label={t.qrLabel(menu.name)} />
      <div>
        <p>{t.qrHelp}</p>
        <a className="button" href={publicPath(menu.code)} target="_blank" rel="noreferrer">
          {t.openPublic}
        </a>
      </div>
    </section>
  );
}

function History({ menu }: { menu: Menu }) {
  return (
    <details>
      <summary>{t.history}</summary>
      <ul className="links">
        {menu.sheets.map((sheet) => (
          <li key={sheet.number}>
            <a href={printPath(menu.id, sheet.number)}>
              {t.version(sheet.number, formatDate(sheet.published_at))}
            </a>
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Its name and its date, a copy for an event, and its end. */
function OtherMenu({ menu }: { menu: Menu }) {
  const { whole, secret, act } = useKitchen();
  const change = (name: string, event_date: string | null) =>
    act((api) => api.changeMenu(menu.id, { name, event_date }, menu.dishes));
  const copy = (name: string, event_date: string | null) => {
    const before = new Set(whole.menus.map((other) => other.id));
    let made = "";
    return act(async (api) => {
      const after = await api.copyMenu(menu.id, { name, event_date });
      made = after.menus.find((other) => !before.has(other.id))?.id ?? "";
      return after;
    }).then((done) => {
      if (done) window.location.hash = kitchenPath(secret, "menu", made);
      return done;
    });
  };
  return (
    <>
      <details>
        <summary>{t.otherMenus}</summary>
        <p>{t.copyMenuHelp}</p>
        <MenuForm name="" date="" label={t.copyMenu} onSave={copy} />
      </details>
      <details>
        <summary>{t.editMenu}</summary>
        <MenuForm name={menu.name} date={menu.event_date ?? ""} label={t.save} onSave={change} />
        <DangerButton
          label={t.deleteMenu}
          warning={t.deleteMenuConfirm}
          onConfirm={() => {
            void act((api) => api.removeMenu(menu.id)).then((done) => {
              if (done) window.location.hash = kitchenPath(secret);
            });
          }}
        />
      </details>
    </>
  );
}

function NewMenu() {
  const { act } = useKitchen();
  return (
    <>
      <Title>{t.menuEmpty}</Title>
      <MenuForm
        name={t.tabs.menu}
        date=""
        label={t.add}
        onSave={(name, event_date) => act((api) => api.addMenu({ name, event_date }))}
      />
    </>
  );
}

function MenuForm({
  name: firstName,
  date: firstDate,
  label,
  onSave,
}: {
  name: string;
  date: string;
  label: string;
  onSave: (name: string, date: string | null) => Promise<boolean>;
}) {
  const { busy } = useKitchen();
  const [name, setName] = useState(firstName);
  const [date, setDate] = useState(firstDate);
  const save = (event: FormEvent) => {
    event.preventDefault();
    void onSave(name, date || null);
  };
  return (
    <form onSubmit={save}>
      <Field label={t.menuName} value={name} onChange={setName} required />
      <Field label={t.eventDate} type="date" value={date} onChange={setDate} />
      <button type="submit" disabled={busy}>
        {label}
      </button>
    </form>
  );
}
