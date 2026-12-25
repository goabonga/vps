// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useDeferredValue, useState } from "react";

import {
  type ActionDetail,
  ApiError,
  type Event,
  type Kind,
  type PastCommit,
  type Tag,
} from "./api";
import { Commit, CopyButton, EventLine, Ledger, Movements, Waiting } from "./parts";
import { moment, number, t } from "./texts";
import { useAnswer, useRegister } from "./useAnswer";

const PAGE = 25;

function Past({ action, first, read }: { action: string; first: string; read: string }) {
  const register = useRegister();
  const [tag, setTag] = useState(first);
  // The last reading: later, the register does not know yet.
  const [date, setDate] = useState(() => new Date(read).toISOString().slice(0, 19));
  const [answer, setAnswer] = useState<{ tag: string; date: string; past: PastCommit }>();
  const [problem, setProblem] = useState("");

  const ask = async () => {
    setAnswer(undefined);
    setProblem("");
    // The field leaves out the seconds when there are none.
    const at = `${date.length === 16 ? `${date}:00` : date}Z`;
    try {
      const past = await register.get<PastCommit>(`/actions/${action}/at`, {
        tag: tag.trim(),
        date: at,
      });
      setAnswer({ tag: tag.trim(), date: at, past });
    } catch (error) {
      const status = error instanceof ApiError ? error.status : 500;
      const texts: Record<number, string> = {
        0: t.errors.network,
        404: t.pastAnswers.unknown,
        422: t.pastAnswers.future,
        429: t.errors.busy,
      };
      setProblem(texts[status] ?? t.errors.server);
    }
  };

  const past = answer?.past;
  const words =
    past &&
    (past.status === "certain" && !past.commit ? t.pastAnswers.gone : t.pastAnswers[past.status]);
  return (
    <section aria-labelledby="past" className="past">
      <h2 id="past">{t.past}</h2>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void ask();
        }}
      >
        <p className="field">
          <label htmlFor="past-tag">{t.tag}</label>
          <input
            id="past-tag"
            required
            maxLength={250}
            value={tag}
            onChange={(event) => setTag(event.target.value)}
            autoCapitalize="off"
            spellCheck={false}
          />
        </p>
        <p className="field">
          <label htmlFor="past-date">{t.date}</label>
          <input
            id="past-date"
            type="datetime-local"
            step={1}
            required
            value={date}
            onChange={(event) => setDate(event.target.value)}
          />
        </p>
        <button type="submit" className="main">
          {t.ask}
        </button>
      </form>
      <div aria-live="polite">
        {problem && <p className="blank">{problem}</p>}
        {answer && past && (
          <div className="blank">
            <p>
              {t.pastAnswers.when(moment(answer.date))} <b className="tag">{answer.tag}</b> {words}{" "}
              {past.commit ? (
                <code>{past.commit}</code>
              ) : (
                past.status !== "certain" && t.pastAnswers.nothing
              )}
            </p>
            <p className="quiet">
              {past.commit && (
                <>
                  <CopyButton text={past.commit} />{" "}
                </>
              )}
              {t.proof}{" "}
              <a href={register.address(`/log/entries/${past.event.position}`)}>
                {t.entry(number(past.event.position))}
              </a>
              {past.next_event && (
                <>
                  {", "}
                  <a href={register.address(`/log/entries/${past.next_event.position}`)}>
                    {t.entry(number(past.next_event.position))}
                  </a>
                </>
              )}
            </p>
          </div>
        )}
      </div>
    </section>
  );
}

function TagHistory({ action, tag }: { action: string; tag: string }) {
  const register = useRegister();
  const { data, error, retry } = useAnswer<Event[]>(`/actions/${action}/history`, { tag });
  const page = `${window.location.origin}/#/actions/${action}?${new URLSearchParams({ tag }).toString()}`;
  const badge = `[![${tag}](${register.address(`/actions/${action}/badge.svg`, { tag })})](${page})`;
  return data ? (
    <>
      <Ledger label={t.historyOf(tag)}>
        {data.map((event) => (
          <EventLine key={event.position} event={event} named={false} />
        ))}
      </Ledger>
      <p className="quiet">
        {t.badge} <CopyButton text={badge} />
      </p>
    </>
  ) : (
    <Waiting error={error} retry={retry} />
  );
}

function TagLine({ action, tag, open }: { action: string; tag: Tag; open: boolean }) {
  const [shown, setShown] = useState(open);
  const id = `tag-${tag.position}`;
  return (
    <li>
      <div className="row">
        <b className="tag">{tag.name}</b>
        <span className="quiet">{t.kind[tag.kind]}</span>
        {tag.commit ? (
          <Commit action={action} sha={tag.commit} />
        ) : (
          <span className="stamp alarming">{t.gone}</span>
        )}
        <span className={tag.kind === "exact" && tag.movements ? "stamp alarming" : "quiet"}>
          {tag.movements ? t.moves(tag.movements) : t.steadyTag}
        </span>
        <button
          type="button"
          className="small"
          aria-expanded={shown}
          aria-controls={id}
          aria-label={t.historyOf(tag.name)}
          onClick={() => setShown(!shown)}
        >
          {t.history}
        </button>
      </div>
      <div id={id}>{shown && <TagHistory action={action} tag={tag.name} />}</div>
    </li>
  );
}

function Tags({ action, first }: { action: string; first: string }) {
  const [text, setText] = useState(first);
  const [kind, setKind] = useState<Kind | "">("");
  const [count, setCount] = useState(PAGE);
  const q = useDeferredValue(text.trim());
  const { data, error, retry } = useAnswer<{ total: number; tags: Tag[] }>(
    `/actions/${action}/tags`,
    {
      q,
      kind,
      count,
    },
  );
  return (
    <section aria-labelledby="tags">
      <h2 id="tags">{t.tagsTitle}</h2>
      <div className="filters">
        <p className="field">
          <label htmlFor="search-tag">{t.searchTag}</label>
          <input
            id="search-tag"
            type="search"
            maxLength={250}
            value={text}
            onChange={(event) => setText(event.target.value)}
            autoCapitalize="off"
            spellCheck={false}
          />
        </p>
        <p className="field">
          <label htmlFor="kind">{t.show}</label>
          <select
            id="kind"
            value={kind}
            onChange={(event) => setKind(event.target.value as Kind | "")}
          >
            <option value="">{t.all}</option>
            <option value="exact">{t.kinds.exact}</option>
            <option value="floating">{t.kinds.floating}</option>
            <option value="other">{t.kinds.other}</option>
          </select>
        </p>
      </div>
      {!data ? (
        <Waiting error={error} retry={retry} />
      ) : (
        <>
          <p className="quiet" role="status">
            {data.total
              ? t.tags(data.total).replace(String(data.total), number(data.total))
              : t.noTag}
          </p>
          <ul className="rows">
            {data.tags.map((tag) => (
              <TagLine key={tag.name} action={action} tag={tag} open={tag.name === first} />
            ))}
          </ul>
          {data.total > count && count < 200 && (
            <button type="button" onClick={() => setCount(200)}>
              {t.more}
            </button>
          )}
        </>
      )}
    </section>
  );
}

function LastMovements({ action }: { action: string }) {
  const register = useRegister();
  const { data } = useAnswer<Event[]>("/movements", { action, count: 100 });
  if (!data?.length) {
    return null;
  }
  return (
    <section aria-labelledby="movements">
      <div className="heading">
        <h2 id="movements">{t.movements}</h2>
        <a href={register.address("/feed.atom", { action })}>{t.feed}</a>
      </div>
      <Movements events={data} named={false} />
    </section>
  );
}

export function ActionPage({ name, tag }: { name: string; tag: string }) {
  const { data, error, retry } = useAnswer<ActionDetail>(`/actions/${name}`);
  return (
    <>
      <h1 tabIndex={-1} className="name">
        {data?.name ?? name}
      </h1>
      {error?.status === 404 ? (
        <div className="blank">
          <p>{t.noSuchAction}</p>
          <p>
            <a href="#/actions">{t.actionsTitle}</a>
          </p>
        </div>
      ) : !data ? (
        <Waiting error={error} retry={retry} />
      ) : (
        <>
          <p>
            {data.first_read_at &&
              data.last_read_at &&
              t.readSince(moment(data.first_read_at), moment(data.last_read_at))}{" "}
            <a href={`https://github.com/${data.name}`} rel="noreferrer">
              {t.onGithub}
            </a>
          </p>
          {!data.followed && <p className="notice">{t.unfollowed}</p>}
          {data.failure && <p className="notice">{t.readFailed(data.failure)}</p>}
          {data.last_read_at && <Past action={data.name} first={tag} read={data.last_read_at} />}
          <LastMovements action={data.name} />
          <Tags action={data.name} first={tag} />
        </>
      )}
    </>
  );
}
