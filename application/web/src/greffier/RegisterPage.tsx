// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Round, Summary } from "./api";
import { CopyButton, Ledger, Waiting } from "./parts";
import { moment, number, t } from "./texts";
import { useAnswer, useRegister } from "./useAnswer";

const REPOSITORY = "https://github.com/goabonga/vps/tree/main/application/greffier";

function Head({ log }: { log: NonNullable<Summary["log"]> }) {
  const register = useRegister();
  const command = `uv run verify.py log copy \\\n  --key '${log.key}' \\\n  --from ${register.address("/log")}`;
  return (
    <>
      <section aria-labelledby="head">
        <h2 id="head">{t.head}</h2>
        <p>
          <b>{log.name}</b>, {t.entries(number(log.size))}, {moment(log.at)}.{" "}
          <a href={register.address("/log/checkpoint")}>checkpoint</a>
        </p>
        <p className="quiet">{t.key}</p>
        <pre tabIndex={0} aria-label={t.key}>
          {log.key}
        </pre>
      </section>
      <section aria-labelledby="verify">
        <h2 id="verify">{t.verify}</h2>
        <p>
          {t.verifyHelp} <a href={REPOSITORY}>verify.py</a>
        </p>
        <pre tabIndex={0} aria-label={t.verify}>
          {command}
        </pre>
        <CopyButton text={command} />
      </section>
    </>
  );
}

export function RegisterPage({ summary }: { summary: Summary | undefined }) {
  const register = useRegister();
  const { data, error, retry } = useAnswer<Round[]>("/rounds");
  return (
    <>
      <h1 tabIndex={-1}>{t.registerTitle}</h1>
      <p className="lead">{t.registerIntro}</p>
      {summary?.log && <Head log={summary.log} />}
      <div className="columns">
        <section aria-labelledby="proves">
          <h2 id="proves">{t.proves}</h2>
          <ul>
            {t.provesList.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </section>
        <section aria-labelledby="proves-not">
          <h2 id="proves-not">{t.provesNot}</h2>
          <ul>
            {t.provesNotList.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </section>
      </div>
      <section aria-labelledby="rounds">
        <h2 id="rounds">{t.rounds}</h2>
        {!data ? (
          <Waiting error={error} retry={retry} />
        ) : data.length ? (
          <Ledger label={t.rounds}>
            {data.map((round) => (
              <li key={round.position}>
                <a
                  className="margin"
                  href={register.address(`/log/entries/${round.position}`)}
                  aria-label={t.entry(number(round.position))}
                >
                  {number(round.position)}
                </a>
                <div>
                  <p>{moment(round.ended)}</p>
                  <p className="quiet">
                    {t.roundRead(round.read, number(round.tags))}
                    {round.failed.length > 0 && `. ${t.roundFailed(round.failed.join(", "))}`}
                  </p>
                </div>
              </li>
            ))}
          </Ledger>
        ) : (
          <p className="blank">{t.empty}</p>
        )}
      </section>
    </>
  );
}
