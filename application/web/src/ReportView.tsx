// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Content, Item, Others } from "./client";
import { Loom } from "./Loom";
import { headline, plural } from "./text";
import { Sentence } from "./ui";

export function ReportView({ content }: { content: Content }) {
  const { counts, others } = content;
  const elsewhere = counts.added + counts.removed + counts.changed;
  return (
    <article className="report">
      <h2>{headline(content)}</h2>
      <p className="lead">
        {content.verdict === "same" ? (
          "To a program, both descriptions say the same thing."
        ) : (
          <>
            Besides that, you can ignore{" "}
            <strong>
              {content.partial && "at least "}
              {plural(counts.ignored, "change")}
            </strong>{" "}
            in {counts.uses > 1 ? `your ${counts.uses} operations` : "your operation"} and{" "}
            <strong>{plural(elsewhere, "operation")}</strong> that you do not use.
          </>
        )}
      </p>
      <Loom threads={content.threads} before={content.old.version} after={content.new.version} />
      <Items title="Breaks" level="breaks" items={content.breaks} total={counts.breaks} />
      <Items title="To check" level="check" items={content.check} total={counts.check} />
      <Ignored content={content} />
      <Elsewhere others={others} counts={counts} />
    </article>
  );
}

const MEANING = {
  breaks: "What you do today will stop working, or will not always work.",
  check: "It depends on your values or on your code, which Accroc does not see.",
};

function Items({
  title,
  level,
  items,
  total,
}: {
  title: string;
  level: "breaks" | "check";
  items: Item[];
  total: number;
}) {
  if (!items.length) return null;
  return (
    <section className={`items ${level}`}>
      <h3>
        {title} <span className="count">{total}</span>
      </h3>
      <p className="hint">{MEANING[level]}</p>
      <ol>
        {items.map((item, index) => (
          <li key={index}>
            <p className="sentence">
              <Sentence text={item.sentence} />
            </p>
            {(item.before || item.after) && (
              <p className="change">
                <span className="was">
                  <span className="sr">Before: </span>
                  {item.before}
                </span>
                <span aria-hidden="true"> → </span>
                <span className="now">
                  <span className="sr">After: </span>
                  {item.after}
                </span>
              </p>
            )}
            <p className="advice">
              <Sentence text={item.advice} />
            </p>
            <ul className="where">
              {item.where.map((place, number) => (
                <li key={number}>
                  <code>{place.operation}</code> {place.field && <code>{place.field}</code>}
                  {place.touches.length > 0 && <> · affects {place.touches.join(", ")}</>}
                </li>
              ))}
              {item.places > item.where.length && (
                <li>and {plural(item.places - item.where.length, "other place")}</li>
              )}
            </ul>
          </li>
        ))}
      </ol>
      {total > items.length && <p className="hint">Only the first {items.length} are shown.</p>}
    </section>
  );
}

function Ignored({ content }: { content: Content }) {
  const { ignored, counts, reasons } = content;
  if (!ignored.length) return null;
  return (
    <details className="ignored">
      <summary>
        To ignore in your operations <span className="count">{counts.ignored}</span>
      </summary>
      <p className="hint">
        {Object.entries(reasons)
          .map(([reason, count]) => `${count}: ${reason}`)
          .join(" · ")}
      </p>
      <ul>
        {ignored.map((item, index) => (
          <li key={index}>
            <Sentence text={item.sentence} />{" "}
            <span className="hint">
              {item.reason} ({item.where[0]?.operation}
              {item.places > 1 && `, ${plural(item.places, "place")}`})
            </span>
          </li>
        ))}
      </ul>
      {counts.ignored > ignored.length && (
        <p className="hint">Only the first {ignored.length} are shown.</p>
      )}
    </details>
  );
}

const OTHERS: Record<keyof Others, string> = {
  removed: "Removed",
  changed: "Changed",
  added: "Added",
};

function Elsewhere({ others, counts }: { others: Others; counts: Content["counts"] }) {
  const kinds = (Object.keys(OTHERS) as (keyof Others)[]).filter((kind) => others[kind].length);
  if (!kinds.length) return null;
  return (
    <details className="ignored">
      <summary>
        Operations that you do not use{" "}
        <span className="count">{kinds.reduce((sum, kind) => sum + counts[kind], 0)}</span>
      </summary>
      {kinds.map((kind) => (
        <div key={kind}>
          <h4>
            {OTHERS[kind]} ({counts[kind]})
          </h4>
          <ul>
            {others[kind].map((name) => (
              <li key={name}>
                <code>{name}</code>
              </li>
            ))}
            {counts[kind] > others[kind].length && (
              <li>and {counts[kind] - others[kind].length} more</li>
            )}
          </ul>
        </div>
      ))}
    </details>
  );
}
