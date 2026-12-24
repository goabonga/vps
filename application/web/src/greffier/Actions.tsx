// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useState } from "react";

import type { Action } from "./api";
import { Waiting } from "./parts";
import { actionLink } from "./route";
import { number, t } from "./texts";
import { useAnswer } from "./useAnswer";

export function Actions() {
  const { data, error, retry } = useAnswer<Action[]>("/actions");
  const [text, setText] = useState("");
  const wanted = text.trim().toLowerCase();
  const found = (data ?? []).filter((action) => action.name.toLowerCase().includes(wanted));
  return (
    <>
      <h1 tabIndex={-1}>{t.actionsTitle}</h1>
      <p className="field">
        <label htmlFor="search">{t.search}</label>
        <input
          id="search"
          type="search"
          value={text}
          onChange={(event) => setText(event.target.value)}
          autoCapitalize="off"
          spellCheck={false}
        />
      </p>
      {!data ? (
        <Waiting error={error} retry={retry} />
      ) : (
        <>
          <p className="quiet" role="status">
            {found.length || !wanted ? t.count(found.length) : t.noAction(text.trim())}
          </p>
          <ul className="index">
            {found.map((action) => (
              <li key={action.name}>
                <a href={actionLink(action.name)}>{action.name}</a>
                <span className="quiet">
                  {number(action.tags)}
                  <span className="hidden"> tags</span>
                </span>
                {action.exact_movements > 0 && (
                  <span className="stamp alarming">{t.exactMoves(action.exact_movements)}</span>
                )}
                {action.failure && <span className="stamp">{t.unread}</span>}
              </li>
            ))}
          </ul>
          <p className="quiet">{t.propose}</p>
        </>
      )}
    </>
  );
}
