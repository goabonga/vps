// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import { type SyntheticEvent, useEffect, useId, useState } from "react";

import { ask, type FoundTown } from "./client";
import { linkTo } from "./route";
import { plural } from "./words";

interface Found {
  count: number;
  towns: FoundTown[];
}

const WAIT = 250;

/** Finds a town by its name, in the list that the api holds. */
export function Search({ apiUrl }: { apiUrl: string }) {
  const id = useId();
  const [text, setText] = useState("");
  const [found, setFound] = useState<Found & { text: string }>();
  const [failed, setFailed] = useState(false);
  const query = text.trim();

  useEffect(() => {
    if (!query) {
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      ask<Found>(apiUrl, `/towns?q=${encodeURIComponent(query)}`, controller.signal)
        .then((answer) => {
          setFailed(false);
          setFound({ ...answer, text: query });
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            setFailed(true);
          }
        });
    }, WAIT);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [apiUrl, query]);

  const open = (event: SyntheticEvent) => {
    event.preventDefault();
    const only = found?.text === query ? found.towns[0] : undefined;
    if (only) {
      window.location.hash = linkTo(only.code);
    }
  };

  return (
    <form role="search" onSubmit={open} className="search">
      <label htmlFor={id}>Your town in France</label>
      <input
        id={id}
        type="search"
        value={text}
        maxLength={80}
        autoComplete="off"
        placeholder="Name or INSEE code"
        onChange={(event) => setText(event.target.value)}
      />
      <div aria-live="polite">
        {failed && <p>The list of towns does not answer. Try again in a moment.</p>}
        {query && found && !failed && (
          <>
            <p className="count">
              {found.count === 0
                ? "No town of this name in the published data. A postcode does not work: try the name."
                : found.count > found.towns.length
                  ? `${plural(found.count, "town")}, among them:`
                  : `${plural(found.count, "town")}:`}
            </p>
            <ul className="towns">
              {found.towns.map((town) => (
                <li key={town.code}>
                  <a href={linkTo(town.code)}>
                    {town.name} <small>{town.department}</small>
                  </a>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </form>
  );
}
