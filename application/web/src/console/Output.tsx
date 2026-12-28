// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Block, Row } from "./commands";

export function Prompt({ name }: { name: string }) {
  return (
    <>
      <span className="who">{name}@vps</span>:<span className="where">~</span>${" "}
    </>
  );
}

function Cells({ row }: { row: Row }) {
  const link = (words: string) => <a href={row.url}>{words}</a>;
  return (
    <>
      <th scope="row">{row.linked === "name" ? link(row.name) : row.name}</th>
      <td data-testid={row.id}>{row.linked === "value" ? link(row.value) : row.value}</td>
    </>
  );
}

interface Props {
  block: Block;
  /** Types a name at the login. Nothing when it does not ask for one. */
  type?: (name: string) => void;
}

export function Output({ block, type }: Props) {
  switch (block.kind) {
    case "line":
      return (
        <p>
          <Prompt name={block.name} />
          {block.text}
        </p>
      );
    case "drawing":
      return <p aria-hidden="true">{block.text}</p>;
    case "login":
      return (
        <p>
          {block.before}
          <button type="button" disabled={!type} onClick={() => type?.(block.login)}>
            {block.login}
          </button>
          {block.after}
        </p>
      );
    case "link":
      return (
        <p>
          {block.before}
          <a href={block.url}>{block.text}</a>
        </p>
      );
    case "text":
      return <p className={block.indented ? "indented" : undefined}>{block.text}</p>;
    case "rows": {
      // The first column is as wide as its longest word, and the space after it.
      const width = Math.max(...block.rows.map((row) => row.name.length)) + (block.gap ?? 2);
      return (
        <table aria-label={block.label} className={block.stacked ? "stacked" : undefined}>
          <colgroup>
            <col style={{ width: `${width}ch` }} />
            <col />
          </colgroup>
          <tbody>
            {block.rows.map((row) => (
              <tr key={row.name}>
                <Cells row={row} />
              </tr>
            ))}
          </tbody>
        </table>
      );
    }
  }
}
