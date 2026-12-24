// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { Lexer, type Token, type Tokens } from "marked";
import { Fragment, type ReactNode } from "react";

/** The text of an element: marked keeps the entities of HTML, that React writes by itself. */
const ENTITIES: Record<string, string> = {
  "&amp;": "&",
  "&lt;": "<",
  "&gt;": ">",
  "&quot;": '"',
  "&#39;": "'",
};

function plain(text: string): string {
  return text.replace(/&(?:amp|lt|gt|quot|#39);/g, (entity) => ENTITIES[entity]);
}

/** Only an address of the web, or another page of the same documentation. */
function link(href: string, docs: string): string | null {
  const page = /^(?:docs\/)?([a-z0-9-]+)\.md$/.exec(href);
  if (page) {
    return `${docs}/${page[1]}`;
  }
  return /^https?:\/\//.test(href) ? href : null;
}

function nodes(tokens: Token[] | undefined, docs: string): ReactNode {
  return tokens?.map((token, index) => <Fragment key={index}>{node(token, docs)}</Fragment>);
}

function node(token: Token, docs: string): ReactNode {
  switch (token.type) {
    case "heading": {
      // The page has its own title, and only one.
      const { depth, tokens } = token as Tokens.Heading;
      const Heading = `h${Math.max(depth, 2)}` as "h2";
      return <Heading>{nodes(tokens, docs)}</Heading>;
    }
    case "paragraph":
      return <p>{nodes(token.tokens, docs)}</p>;
    case "list": {
      const { ordered, start, items } = token as Tokens.List;
      const lines = items.map((item, index) => <li key={index}>{nodes(item.tokens, docs)}</li>);
      return ordered ? <ol start={start || 1}>{lines}</ol> : <ul>{lines}</ul>;
    }
    case "code":
      return (
        // It scrolls: the keyboard must reach it.
        <pre tabIndex={0}>
          <code>{token.text}</code>
        </pre>
      );
    case "blockquote":
      return <blockquote>{nodes(token.tokens, docs)}</blockquote>;
    case "table": {
      const { header, rows } = token as Tokens.Table;
      return (
        <div className="scroll" tabIndex={0} role="region" aria-label="Table">
          <table>
            <thead>
              <tr>
                {header.map((cell, index) => (
                  <th key={index} scope="col">
                    {nodes(cell.tokens, docs)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={index}>
                  {row.map((cell, at) => (
                    <td key={at}>{nodes(cell.tokens, docs)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    case "strong":
      return <strong>{nodes(token.tokens, docs)}</strong>;
    case "em":
      return <em>{nodes(token.tokens, docs)}</em>;
    case "codespan":
      return <code>{plain(token.text)}</code>;
    case "br":
      return <br />;
    case "hr":
      return <hr />;
    case "link": {
      const href = link(token.href, docs);
      const text = nodes(token.tokens, docs);
      return href ? <a href={href}>{text}</a> : text;
    }
    case "space":
    case "def":
      return null;
    default: {
      // What is not known, HTML included, is shown as it is written.
      const { tokens, text, raw } = token as Tokens.Generic;
      return tokens?.length ? nodes(tokens, docs) : plain((text as string | undefined) ?? raw);
    }
  }
}

/** A text in Markdown, as elements: no HTML of it is ever run. */
export function Markdown({ text, docs = "" }: { text: string; docs?: string }) {
  return <div className="prose">{nodes(new Lexer({ gfm: true }).lex(text), docs)}</div>;
}
