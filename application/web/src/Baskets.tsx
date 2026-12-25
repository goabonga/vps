// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type KeyboardEvent, useEffect, useRef } from "react";

import { type Basket, isHeld, type Result } from "./client";
import { Tag } from "./ui";
import { dayOf, monthOf, named, numberOf } from "./weeks";
import { kilos, type Names, reason, STATES } from "./words";

function spoken(basket: Basket): string {
  const { count, state } = basket.expected;
  const promised = basket.items.length;
  return `Week ${numberOf(basket.week)}, of ${dayOf(basket.week)}: ${count} of ${promised} promised, ${STATES[state].word} basket`;
}

/** Every basket of the season, one column a week, one tile a vegetable. */
export function BasketStrip({
  result,
  variety,
  names,
  selected,
  onSelect,
}: {
  result: Result;
  variety: number;
  names: Names;
  selected: string;
  onSelect: (week: string) => void;
}) {
  const list = useRef<HTMLDivElement>(null);
  const { baskets } = result;
  const current = Math.max(
    0,
    baskets.findIndex((basket) => basket.week === selected),
  );
  const highest = Math.max(variety, ...baskets.map((basket) => basket.items.length));

  // On a phone, the chosen week may be out of sight.
  useEffect(() => {
    const strip = list.current;
    const chosen = strip?.querySelectorAll<HTMLElement>("button")[current];
    if (strip?.parentElement && chosen) {
      strip.parentElement.scrollLeft =
        chosen.offsetLeft - (strip.parentElement.clientWidth - chosen.offsetWidth) / 2;
    }
  }, [current]);

  // One stop for the Tab key, then the arrows, as in a list.
  const onKeyDown = (event: KeyboardEvent) => {
    const steps: Record<string, number> = {
      ArrowRight: current + 1,
      ArrowLeft: current - 1,
      Home: 0,
      End: baskets.length - 1,
    };
    const next = baskets[steps[event.key] ?? -1];
    if (next) {
      event.preventDefault();
      onSelect(next.week);
      list.current?.querySelectorAll<HTMLElement>("button")[baskets.indexOf(next)]?.focus();
    }
  };

  return (
    <div className="strip-scroll">
      <div
        className="strip"
        ref={list}
        role="toolbar"
        aria-label="The baskets, week by week"
        style={{ "--variety": variety, "--highest": highest }}
        onKeyDown={onKeyDown}
      >
        {baskets.map((basket, index) => (
          <button
            key={basket.week}
            type="button"
            tabIndex={index === current ? 0 : -1}
            aria-pressed={index === current}
            aria-label={spoken(basket)}
            className={`basket ${basket.expected.state}`}
            onClick={() => onSelect(basket.week)}
          >
            <span className="tiles">
              {[...basket.items]
                .sort((one, other) => Number(isHeld(other)) - Number(isHeld(one)))
                .map((item) => (
                  <Tag
                    key={item.line}
                    crop={names.crop(item.line)}
                    className={isHeld(item) ? "" : "missing"}
                  />
                ))}
            </span>
            <span className="count" aria-hidden="true">
              {STATES[basket.expected.state].mark} {basket.expected.count}
            </span>
            <span className="number" aria-hidden="true">
              {numberOf(basket.week)}
            </span>
            <span className="month" aria-hidden="true">
              {index === 0 || monthOf(basket.week) !== monthOf(baskets[index - 1]?.week ?? "")
                ? monthOf(basket.week)
                : ""}
            </span>
            {basket.week === result.now && <span className="now">now</span>}
          </button>
        ))}
      </div>
    </div>
  );
}

/** What a basket holds, and why something is missing. */
export function BasketDetail({ basket, names }: { basket: Basket; names: Names }) {
  const { count, state } = basket.expected;
  return (
    <section className="detail" aria-live="polite">
      <h2>
        Basket of {named(basket.week)}: {STATES[state].word}
        <small>
          {" "}
          {count} of {basket.items.length} promised, {STATES[state].long}.
        </small>
      </h2>
      {basket.items.length === 0 && <p>Nothing is promised in that week.</p>}
      <ul className="contents">
        {basket.items.map((item) => (
          <li key={item.line} className={isHeld(item) ? "" : "missing"}>
            <Tag crop={names.crop(item.line)} className={isHeld(item) ? "" : "missing"} />
            <div>
              <strong>{names.line(item.line)}</strong>{" "}
              {isHeld(item)
                ? kilos(item.need)
                : `${kilos(item.expected)} expected of ${kilos(item.need)}`}
              {!isHeld(item) && isHeld({ ...item, expected: item.planned }) && (
                <em className="moved"> planned, lost since</em>
              )}
              {item.causes.map((cause) => (
                <p key={JSON.stringify(cause)}>{reason(cause, names)}</p>
              ))}
              {!isHeld(item) && item.causes.length === 0 && (
                <p>What was harvested already went to another week.</p>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
