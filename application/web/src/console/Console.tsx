// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import {
  type ChangeEvent,
  type KeyboardEvent,
  type MouseEvent,
  type SubmitEvent,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";

import type { AppConfig } from "../config";
import {
  type Block,
  boot,
  complete,
  GUEST,
  login,
  type Question,
  run,
  shown,
  type Terminal,
  text,
} from "./commands";
import { Field } from "./Field";
import { Output, Prompt } from "./Output";

interface Entry {
  id: number;
  block: Block;
}

/** The token of the link of an email. The fragment is not sent to any server, and is not kept. */
function takeToken(): string {
  const token = new URLSearchParams(window.location.hash?.slice(1)).get("token") ?? "";
  if (token) {
    window.history.replaceState(null, "", window.location.pathname);
  }
  return token;
}

export function Console({ config }: { config: AppConfig }) {
  const [entries, setEntries] = useState<Entry[]>([]);
  const [name, setName] = useState(GUEST);
  // Whether somebody is in the shell. Otherwise, it is the login screen.
  const [inside, setInside] = useState(false);
  const [typed, setTyped] = useState<string[]>([]);
  const [line, setLine] = useState("");
  const [user, setUser] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(true);
  const [question, setQuestion] = useState<Question | null>(null);
  // Where the arrows are in what was typed, and the line that they left.
  const place = useRef<number | null>(null);
  const draft = useRef("");
  const before = useRef("");
  const next = useRef(0);
  // On a phone, the keyboard would hide what the page says: only once somebody does something.
  const used = useRef(false);
  // The command that runs. What an older one prints or asks goes nowhere.
  const job = useRef(0);
  const answer = useRef<(text: string) => void>(() => {});
  const command = useRef<HTMLTextAreaElement>(null);
  const username = useRef<HTMLInputElement>(null);
  const password = useRef<HTMLInputElement>(null);
  const otp = useRef<HTMLInputElement>(null);
  const caret = useRef<number | null>(null);
  const end = useRef<HTMLDivElement>(null);

  const print = (...blocks: Block[]) => {
    const added = blocks.map((block) => ({ id: next.current++, block }));
    setEntries((all) => [...all, ...added]);
  };

  const asked = question?.field;
  const focusField = useCallback(() => {
    const field = { username, password, code: otp };
    (asked ? field[asked] : command).current?.focus();
  }, [asked]);

  useLayoutEffect(() => {
    if (used.current || window.matchMedia?.("(pointer: fine)").matches) {
      focusField();
    }
  }, [focusField, busy]);

  useLayoutEffect(() => {
    if (caret.current !== null) {
      command.current?.setSelectionRange(caret.current, caret.current);
      caret.current = null;
    }
  }, [line]);

  useLayoutEffect(() => {
    if (job.current) {
      end.current?.scrollIntoView?.({ block: "end" });
    }
  }, [entries, line, question]);

  const write = (value: string, at = value.length) => {
    if (value === line) {
      command.current?.setSelectionRange(at, at);
    } else {
      // Once the field has this text.
      caret.current = at;
      setLine(value);
    }
  };

  const start = async (work: (terminal: Terminal) => void | Promise<void>, all = typed) => {
    const mine = ++job.current;
    const live = () => job.current === mine;
    place.current = null;
    write("");
    setBusy(true);
    try {
      await work({
        config,
        typed: all,
        print: (...blocks) => live() && print(...blocks),
        clear: () => setEntries([]),
        ask: (asked) =>
          new Promise((resolve) => {
            if (live()) {
              answer.current = resolve;
              if (asked.login !== undefined) {
                setUser(asked.login);
              }
              setQuestion(asked);
            }
          }),
        go: (address) => live() && window.location.assign(address),
        name,
        enter: (name) => {
          if (live()) {
            setName(name);
            setInside(true);
          }
        },
        leave: () => {
          setEntries([]);
          setTyped([]);
          setName(GUEST);
          setInside(false);
        },
      });
    } finally {
      if (live()) {
        stop();
      }
    }
  };

  const execute = (line: string) => {
    const kept = shown(line);
    const all = kept.trim() ? [...typed, kept] : typed;
    print({ kind: "line", name, text: kept });
    setTyped(all);
    return start((terminal) => run(line, terminal), all);
  };

  // Once, and not at each rendering.
  const opened = useRef(false);
  useEffect(() => {
    if (!opened.current) {
      opened.current = true;
      const token = takeToken();
      void start((terminal) => boot(terminal, token));
    }
  });

  const stop = () => {
    setBusy(false);
    setQuestion(null);
    setUser("");
    setCode("");
  };

  const interrupt = () => {
    job.current++;
    if (question) {
      const written = { username: user, password: "", code };
      print(text(`${question.prompt}${written[question.field]}^C`));
    } else if (busy) {
      print(text("^C"));
    } else {
      print({ kind: "line", name, text: `${line}^C` });
    }
    place.current = null;
    write("");
    stop();
    if (!inside) {
      void start(login);
    }
  };

  const reply = (event: SubmitEvent) => {
    event.preventDefault();
    if (question) {
      const written = { username: user, password: password.current?.value ?? "", code };
      give(question, written[question.field]);
    }
  };

  const give = (question: Question, value: string) => {
    const field = password.current;
    if (question.field === "password" && field) {
      field.value = "";
    }
    // A password is not printed, nor how long it is.
    print(text(question.prompt + (question.field === "password" ? "" : value)));
    setQuestion(null);
    setCode("");
    answer.current(value);
  };

  const move = (by: number) => {
    const from = place.current ?? typed.length;
    const to = from + by;
    if (to < 0 || to > typed.length) {
      return;
    }
    if (from === typed.length) {
      draft.current = line;
    }
    place.current = to;
    write(to === typed.length ? draft.current : typed[to]);
  };

  /** True when the key is one of the shell, and not of the browser. */
  const control = (key: string, field: HTMLTextAreaElement): boolean => {
    const at = field.selectionStart;
    const start = line.slice(0, at);
    const rest = line.slice(field.selectionEnd);
    switch (key) {
      case "a":
        write(line, 0);
        return true;
      case "e":
        write(line);
        return true;
      case "u":
        write(rest, 0);
        return true;
      case "k":
        write(start);
        return true;
      case "w": {
        const kept = start.replace(/\S+\s*$/, "");
        write(kept + rest, kept.length);
        return true;
      }
      case "l":
        setEntries([]);
        return true;
    }
    return false;
  };

  const tab = (field: HTMLTextAreaElement, again: boolean) => {
    const at = field.selectionStart;
    const found = complete(line.slice(0, at));
    if (found.line !== line.slice(0, at)) {
      write(found.line + line.slice(at), found.line.length);
    } else if (again && found.fits.length > 1) {
      print({ kind: "line", name, text: line }, text(found.fits.join("  ")));
    }
  };

  const press = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    const { key } = event;
    const last = before.current;
    before.current = key;
    const only = !event.altKey && !event.metaKey && !event.shiftKey;
    // Escape gives the next Tab back to the browser: nobody is kept in the field.
    if (busy || event.nativeEvent.isComposing || (key === "Tab" && last === "Escape")) {
      return;
    }
    if (key === "Enter") {
      event.preventDefault();
      void execute(line);
    } else if (only && event.ctrlKey && key.toLowerCase() === "d" && !line) {
      event.preventDefault();
      void execute("logout");
    } else if (only && event.ctrlKey) {
      if (control(key.toLowerCase(), event.currentTarget)) {
        event.preventDefault();
      }
    } else if (only && key === "Tab") {
      event.preventDefault();
      tab(event.currentTarget, last === "Tab");
    } else if (only && (key === "ArrowUp" || key === "ArrowDown")) {
      event.preventDefault();
      move(key === "ArrowUp" ? -1 : 1);
    }
  };

  const change = (event: ChangeEvent<HTMLTextAreaElement>) => {
    const { value } = event.target;
    if (busy) {
      return;
    }
    // The keyboard of some phones says it in this way only.
    if ((event.nativeEvent as InputEvent).inputType === "insertLineBreak") {
      void execute(line);
    } else {
      setLine(value.replace(/[\r\n]+/g, " "));
    }
  };

  const anywhere = (event: KeyboardEvent) => {
    const { key, ctrlKey, altKey, metaKey, shiftKey } = event;
    if (key.toLowerCase() !== "c" || !ctrlKey || altKey || metaKey || shiftKey) {
      return;
    }
    const field = event.target as HTMLInputElement;
    const selected = field.selectionStart !== field.selectionEnd;
    // With something selected, it is a copy.
    if (!selected && !window.getSelection()?.toString()) {
      event.preventDefault();
      interrupt();
    }
  };

  const focus = (event: MouseEvent) => {
    const other = (event.target as Element).closest("a, button, input, textarea");
    if (!other && !window.getSelection()?.toString()) {
      focusField();
    }
  };

  const type = (name: string) => question && give(question, name);

  const secret = asked === "password";
  return (
    <main
      onClick={focus}
      onKeyDownCapture={() => (used.current = true)}
      onPointerDown={() => (used.current = true)}
      onKeyDown={anywhere}
    >
      <h1 className="hidden">The console of goabonga</h1>
      <div role="log" aria-label="Output" aria-live="polite" aria-busy={busy && !question}>
        {entries.map(({ id, block }) => (
          <Output
            block={block}
            key={id}
            type={asked === "username" && !inside ? type : undefined}
          />
        ))}
      </div>
      {question ? null : (
        <form onSubmit={(event) => event.preventDefault()}>
          <Field
            prompt={busy ? "" : <Prompt name={name} />}
            indent={busy ? 0 : name.length + "@vps:~$ ".length}
            label="Command. Escape, then Tab, leaves the line."
            value={line}
            control={command}
            wraps
            attributes={{
              autoComplete: "off",
              enterKeyHint: "go",
              maxLength: 1000,
              onChange: change as never,
              onKeyDown: press as never,
              readOnly: busy,
              value: line,
            }}
          />
        </form>
      )}
      {busy && (
        // The fields of the name and of the password stay together: a password manager fills both.
        <form className={question ? "asked" : "hidden"} onSubmit={reply} method="post">
          <div className={asked === "username" ? undefined : "hidden"}>
            <Field
              prompt={question?.prompt}
              indent={question?.prompt.length ?? 0}
              label={asked === "username" && question ? question.label : "Email"}
              value={user}
              control={username}
              attributes={{
                autoComplete: "username",
                inputMode: "email",
                maxLength: 320,
                name: "username",
                onChange: (event) => setUser((event.target as HTMLInputElement).value),
                readOnly: asked !== "username",
                tabIndex: asked === "username" ? 0 : -1,
                type: "text",
                value: user,
              }}
            />
          </div>
          <div className={secret ? undefined : "hidden"}>
            <Field
              prompt={question?.prompt}
              indent={question?.prompt.length ?? 0}
              label={secret && question ? question.label : "Password"}
              value=""
              control={password}
              attributes={{
                autoComplete: question?.fresh ? "new-password" : "current-password",
                maxLength: 1000,
                name: "password",
                tabIndex: secret ? 0 : -1,
                type: "password",
              }}
            />
          </div>
          {asked === "code" && (
            <Field
              prompt={question?.prompt}
              indent={question?.prompt.length ?? 0}
              label={question?.label ?? ""}
              value={code}
              control={otp}
              attributes={{
                autoComplete: "one-time-code",
                maxLength: 100,
                name: "code",
                onChange: (event) => setCode((event.target as HTMLInputElement).value),
                type: "text",
                value: code,
              }}
            />
          )}
          <button className="hidden" tabIndex={-1} type="submit">
            Enter
          </button>
        </form>
      )}
      <div ref={end} />
    </main>
  );
}
