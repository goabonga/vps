// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useRef, useState } from "react";

import { type Checked, checkUses } from "./check";
import { ApiError } from "./api";
import { EXAMPLE } from "./example";
import { Commit, CopyButton, Waiting } from "./parts";
import { actionLink } from "./route";
import { day, moment, t } from "./texts";
import { useRegister } from "./useAnswer";
import { pinWorkflow, readWorkflow } from "./workflow";

const MAX_LENGTH = 200_000;
const ALARMING = ["moved", "deleted", "mislabelled"];

function detailOf({ use, verdict, lookup }: Checked): string {
  const tag = lookup?.tag;
  const versions = lookup?.commit_tags.slice(0, 3).join(", ") ?? "";
  switch (verdict) {
    case "unknown":
      if (lookup?.similar) {
        return t.details.similar(lookup.similar);
      }
      return lookup && /^[0-9a-f]{40,64}$/i.test(use.reference)
        ? t.details.unknownCommit
        : t.details.unknownTag;
    case "steady":
      return t.details.steady(day(tag?.first_seen_at ?? ""));
    case "floating":
      return t.details.floating(tag?.movements ?? 0, day(tag?.first_seen_at ?? ""));
    case "moved":
    case "deleted":
      return t.details[verdict](moment(tag?.changed_at ?? ""));
    case "pinned":
      return t.details.pinned(versions);
    case "mislabelled":
      return t.details.mislabelled(use.comment, versions);
    default:
      return t.details[verdict];
  }
}

function CheckedLine({ checked }: { checked: Checked }) {
  const { use, verdict, pin, lookup } = checked;
  const followed = lookup !== null;
  return (
    <li>
      <span className="margin" aria-label={t.line(use.line + 1)}>
        {use.line + 1}
      </span>
      <div>
        <p>
          {followed ? (
            <a className="name" href={actionLink(use.action, lookup.tag?.name)}>
              {use.action}
            </a>
          ) : (
            <span className="name">{use.action || use.value}</span>
          )}{" "}
          {use.reference && (
            <b className="tag">
              {/^[0-9a-f]{40,64}$/i.test(use.reference)
                ? use.reference.slice(0, 10)
                : use.reference}
            </b>
          )}{" "}
          <span className={`stamp ${ALARMING.includes(verdict) ? "alarming" : verdict}`}>
            {t.verdicts[verdict]}
          </span>
        </p>
        <p className="quiet">{detailOf(checked)}</p>
        {pin && verdict !== "moved" && (
          <p className="pin">
            <span className="quiet">{t.pinTo}</span>{" "}
            <code>
              {use.value.slice(0, use.value.length - use.reference.length)}
              {pin.commit} # {pin.version}
            </code>{" "}
            <CopyButton
              text={`${use.value.slice(0, use.value.length - use.reference.length)}${pin.commit} # ${pin.version}`}
            />
          </p>
        )}
        {pin && verdict === "moved" && (
          <p className="quiet">
            <Commit action={use.action} sha={pin.commit} />
          </p>
        )}
      </div>
    </li>
  );
}

/** The box where a workflow is pasted, and what the register says of it. */
export function Paste() {
  const register = useRegister();
  const [text, setText] = useState("");
  const [problem, setProblem] = useState("");
  const [error, setError] = useState<ApiError>();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ text: string; lines: Checked[] }>();
  const title = useRef<HTMLHeadingElement>(null);

  const check = async (content: string) => {
    setResult(undefined);
    setError(undefined);
    const uses = content.length > MAX_LENGTH ? [] : readWorkflow(content);
    setProblem(content.length > MAX_LENGTH ? t.tooLong : uses.length ? "" : t.nothing);
    if (!uses.length) {
      return;
    }
    setBusy(true);
    try {
      setResult({ text: content, lines: await checkUses(register, uses) });
      // Where the answer starts, for the keyboard and the screen readers.
      requestAnimationFrame(() => title.current?.focus());
    } catch (reason) {
      setError(reason instanceof ApiError ? reason : new ApiError(500));
    }
    setBusy(false);
  };

  const pins = new Map(
    (result?.lines ?? []).flatMap(({ use, pin, verdict }) =>
      pin && verdict !== "moved" ? [[use, pin] as const] : [],
    ),
  );
  const pinned = result && pins.size ? pinWorkflow(result.text, pins) : "";

  return (
    <section className="paste">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void check(text);
        }}
      >
        <label htmlFor="workflow">{t.paste}</label>
        <textarea
          id="workflow"
          value={text}
          onChange={(event) => setText(event.target.value)}
          rows={9}
          spellCheck={false}
          autoCapitalize="off"
          autoCorrect="off"
          aria-describedby="paste-help paste-problem"
          aria-invalid={problem !== ""}
          placeholder={"steps:\n  - uses: actions/checkout@v4"}
        />
        <p id="paste-help" className="quiet">
          {t.pasteHelp}
        </p>
        <p id="paste-problem" className="problem" role="alert">
          {problem}
        </p>
        <div className="buttons">
          <button type="submit" className="main" disabled={busy}>
            {busy ? t.checking : t.check}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              setText(EXAMPLE);
              void check(EXAMPLE);
            }}
          >
            {t.example}
          </button>
          {text && (
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setText("");
                setProblem("");
                setResult(undefined);
                setError(undefined);
              }}
            >
              {t.clear}
            </button>
          )}
        </div>
      </form>
      {error && <Waiting error={error} retry={() => void check(text)} />}
      {result && (
        <div className="result">
          <h2 ref={title} tabIndex={-1}>
            {t.found(result.lines.length)}
          </h2>
          <ol className="ledger">
            {result.lines.map((checked) => (
              <CheckedLine key={checked.use.line} checked={checked} />
            ))}
          </ol>
          {pinned && (
            <details>
              <summary>{t.pinned}</summary>
              <p className="quiet">{t.pinnedHelp(pins.size)}</p>
              <CopyButton text={pinned} />
              <pre tabIndex={0}>{pinned}</pre>
            </details>
          )}
        </div>
      )}
    </section>
  );
}
