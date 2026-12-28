// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { fetchApiState, fetchPerson, type Person, send, signOut } from "../api";
import { ISSUE, LINKS, OWNER, PROJECTS, TITLE } from "../about";
import type { AppConfig } from "../config";
import { forgetGuest, lastGuest, rememberGuest } from "./visit";

/**
 * What the console prints. Only texts, and addresses that this app wrote: nothing that somebody
 * typed, or that a server answered, is ever read as HTML.
 */
export type Block =
  | { kind: "text"; text: string; indented?: boolean }
  /** Drawn with characters: a screen reader does not read it. */
  | { kind: "drawing"; text: string }
  /** What was typed after a prompt. */
  | { kind: "line"; name: string; text: string }
  /** A text with a word that types itself at the login when it is pressed. */
  | { kind: "login"; before: string; login: string; after: string }
  | { kind: "link"; before: string; text: string; url: string }
  /** Two columns. */
  | { kind: "rows"; label: string; rows: Row[]; stacked?: boolean; gap?: number };

export interface Row {
  name: string;
  value: string;
  url?: string;
  /** Which of the two leads to the address. */
  linked?: "name" | "value";
  /** For the tests of the whole application. */
  id?: string;
}

/** Something that is asked for, in a real field that a password manager can fill. */
export interface Question {
  prompt: string;
  label: string;
  field: "username" | "password" | "code";
  /** A password that is chosen now: a password manager offers a new one. */
  fresh?: boolean;
  /** What the field of the name holds: whose password it is, or nothing yet. */
  login?: string;
}

/** What a command may use and change. */
export interface Terminal {
  config: AppConfig;
  /** Who is in the shell. */
  name: string;
  /** The commands that were typed, the oldest first. */
  typed: readonly string[];
  print: (...blocks: Block[]) => void;
  clear: () => void;
  /** Never answers when the command is interrupted. */
  ask: (question: Question) => Promise<string>;
  /** Leaves for a page of this site, or of the accounts. */
  go: (address: string) => void;
  /** Opens the shell with this name, and leaves it for the login screen. */
  enter: (name: string) => void;
  leave: () => void;
}

export interface Command {
  name: string;
  /** Another name for the same thing. */
  alias?: string;
  summary: string;
  usage: string;
  /** The rest of its manual. */
  details?: string;
  /** The words that may come after the ones that are there. */
  words?: (before: string[]) => string[];
  /** What else may follow its name. Any other word is neither shown nor kept: see shown. */
  takes?: (word: string) => boolean;
  run: (terminal: Terminal, words: string[]) => void | Promise<void>;
}

export const text = (line: string): Block => ({ kind: "text", text: line });

export const GUEST = "guest";
export const NO_ACCOUNTS = "No accounts are configured on this server: only guest logs in.";
export const AWAY = "The accounts do not answer now. Try again in a few minutes.";
const TOO_MANY = "Too many attempts. Wait a few minutes, then try again.";

const isEmail = (word: string) => /^[^@\s]+@[^@\s]+$/.test(word);
const sentence = (words: string) => `${words[0].toUpperCase()}${words.slice(1)}.`;
/** The accounts give this site no name: the start of the identifier stands for it. */
const nameOf = (person: Person) => person.id.slice(0, 8);

/** Before the login. */
export function issue(): Block[] {
  return [
    text(ISSUE),
    text(""),
    {
      kind: "login",
      before: "No account? Log in as ",
      login: GUEST,
      after: ", without a password.",
    },
    text(""),
  ];
}

/** After it: who runs this, and what to type. */
export function motd({ signUp }: AppConfig, name: string): Block[] {
  const more = signUp && name === GUEST ? ", or adduser to open an account" : "";
  const rows: Row[] = LINKS.map(({ name, url }) => ({ name, value: url, url, linked: "value" }));
  return [
    { kind: "drawing", text: TITLE },
    text(""),
    text(OWNER.join("\n")),
    text(""),
    { kind: "rows", label: "Links", rows },
    text(""),
    text(`Type help to list the commands${more}.`),
  ];
}

/** The start: the shell for who is known, and the login screen for the others. */
export async function boot(terminal: Terminal, token: string): Promise<void> {
  const { config, enter, print } = terminal;
  if (token) {
    await openAccount(terminal, token);
    print(text(""));
    return loginScreen(terminal);
  }
  const person = config.signUp === null ? null : await fetchPerson().catch(() => null);
  if (person) {
    print(text("Type help to list the commands, or cat /etc/motd."));
    return enter(nameOf(person));
  }
  const last = lastGuest();
  if (!last) {
    return loginScreen(terminal);
  }
  rememberGuest();
  const [day, month, date, year] = last.toDateString().split(" ");
  const time = last.toTimeString().slice(0, 8);
  print(
    text(`Last login: ${day} ${month} ${date} ${time} ${year} from this browser`),
    text("Type help to list the commands, or cat /etc/motd."),
  );
  enter(GUEST);
}

function loginScreen(terminal: Terminal): Promise<void> {
  terminal.print(...issue());
  return login(terminal);
}

/** Asks who it is until somebody comes in. */
export async function login(terminal: Terminal): Promise<void> {
  const { ask, config, enter, go, print } = terminal;
  for (;;) {
    const label = "Login: an email address, or guest";
    const question: Question = { prompt: "vps login: ", label, field: "username", login: "" };
    const name = (await ask(question)).trim();
    if (!name) {
      continue;
    }
    if (name === GUEST) {
      return enterAsGuest(terminal);
    }
    if (config.signUp === null) {
      print(text(NO_ACCOUNTS));
      continue;
    }
    if (!config.onPage) {
      print(text("The password is typed on the page of the accounts. Going there."));
      return go("/sign-in");
    }
    const said = await authenticate(terminal, name).catch(() => AWAY);
    if (said === null) {
      return;
    }
    if (said instanceof Object) {
      print(...motd(config, nameOf(said)));
      forgetGuest();
      return enter(nameOf(said));
    }
    print(text(said));
    if (said === INCORRECT) {
      print({
        kind: "link",
        before: "Forgotten password, or a passkey: ",
        text: "the page of the accounts",
        url: "/sign-in",
      });
    }
  }
}

/** Nothing is asked to the server: a guest is somebody who reads the page. */
async function enterAsGuest({ config, enter, go, name, print }: Terminal): Promise<void> {
  if (name !== GUEST) {
    // Somebody signed in, and types login then guest: their session does not stay behind.
    try {
      const next = await signOut();
      if (next) {
        rememberGuest();
        return go(next);
      }
    } catch {
      return print(text(AWAY));
    }
  }
  rememberGuest();
  print(...motd(config, GUEST));
  enter(GUEST);
}

const INCORRECT = "Login incorrect";

/** Who it is, or why it is nobody. Null when the page goes elsewhere. */
async function authenticate(terminal: Terminal, name: string): Promise<Person | string | null> {
  const { ask, go, print } = terminal;
  const accounts = () => {
    print(text("This account signs in on the page of the accounts. Going there."));
    go("/sign-in");
    return null;
  };
  const label = "Password. Nothing shows while you type.";
  const password = await ask({ prompt: "Password: ", label, field: "password" });
  if (!isEmail(name) || !password) {
    // The server has nothing to say of it.
    return INCORRECT;
  }
  let answer = await send("/sign-in/password", { email: name, password });
  while (answer.result === "code") {
    const factors = answer.factors ?? [];
    if (!factors.some((one) => one === "authenticator" || one === "recovery-code")) {
      return accounts();
    }
    const label = "Code of your application, or recovery code";
    const code = await ask({ prompt: "Verification code: ", label, field: "code" });
    if (!code.trim()) {
      return INCORRECT;
    }
    const next = await send("/sign-in/code", { code: code.trim() });
    if (next.result === "refused") {
      print(text("Wrong code"));
    } else {
      answer = next;
    }
  }
  switch (answer.result) {
    case "done":
      return (await fetchPerson()) ?? AWAY;
    case "accounts":
      return accounts();
    case "refused":
      return INCORRECT;
    case "too-many":
      return TOO_MANY;
    case "over":
      return "Login timed out";
    default:
      return AWAY;
  }
}

async function logout(terminal: Terminal): Promise<void> {
  const { go, leave, name, print } = terminal;
  if (name !== GUEST) {
    try {
      const next = await signOut();
      if (next) {
        return go(next);
      }
    } catch {
      return print(text(AWAY));
    }
  }
  forgetGuest();
  leave();
  return loginScreen(terminal);
}

async function askForAccount(terminal: Terminal, given: string): Promise<void> {
  const { ask, print, go } = terminal;
  const question: Question = { prompt: "Email: ", label: "Email", field: "username", login: "" };
  const email = (given || (await ask(question))).trim();
  if (!email) {
    return;
  }
  const { result } = await send("/sign-up/email", { email });
  switch (result) {
    case "sent":
      return print(
        text(`An email goes to ${email}: its link comes back here, to choose the password.`),
      );
    case "accounts":
      print(text("Going to the page of the accounts."));
      return go("/sign-up");
    case "refused":
      return print(text(`adduser: '${email}' is not an email address`));
    default:
      return print(text(result === "too-many" ? TOO_MANY : AWAY));
  }
}

/** What follows the link of the email of adduser. */
async function openAccount({ ask, print }: Terminal, token: string): Promise<void> {
  const over = text("This link is over, or was used. Log in as guest, then type adduser.");
  try {
    const link = await send("/sign-up/link", { token });
    if (link.result !== "link") {
      return print(link.result === "over" ? over : text(AWAY));
    }
    const { email = "" } = link;
    const choose = (prompt: string, label: string) =>
      ask({ prompt, label, field: "password", fresh: true, login: email });
    print(text(`Opening the account of ${email}. An empty password leaves.`));
    for (;;) {
      const password = await choose("New password: ", "New password. Nothing shows.");
      if (!password) {
        return;
      }
      if (password !== (await choose("Retype new password: ", "The same password again."))) {
        print(text("Sorry, passwords do not match."));
        continue;
      }
      const { result, reason } = await send("/sign-up/password", { token, password });
      if (result === "weak") {
        print(text(reason || "Choose another password."));
        continue;
      }
      const said = result === "done" ? text("The account is open. Log in with it.") : over;
      return print(result === "done" || result === "over" ? said : text(AWAY));
    }
  } catch {
    print(text(AWAY));
  }
}

/** All of the files. They are texts of this app: nothing is read anywhere. */
const FILES: Record<string, (config: AppConfig, name: string) => Block[]> = {
  "/etc/issue": issue,
  "/etc/motd": motd,
  projects: () => {
    const rows: Row[] = PROJECTS.map(({ name, url, about }) => ({
      name,
      value: about,
      url,
      linked: "name",
    }));
    return [{ kind: "rows", label: "Projects", rows, stacked: true }];
  },
};

const UNITS = ["api", "ssr", "web"];

/** A service as systemctl shows it, with what is known of it and nothing more. */
async function unit(name: string, { apiUrl, ssrVersion }: AppConfig): Promise<Block[]> {
  const show = (mark: string, about: string, active: string, version: string): Block[] => [
    text(`${mark} ${name}.service - ${about}`),
    {
      kind: "rows",
      label: `${name}.service`,
      gap: 1,
      rows: [
        { name: "     Active:", value: active, id: `${name}-active` },
        { name: "    Version:", value: version, id: `${name}-version` },
      ],
    },
  ];
  // They run: this page came from one, and is the other.
  if (name === "web") {
    return show("●", "Console of goabonga", "active (running in this browser)", __APP_VERSION__);
  }
  if (name === "ssr") {
    return show("●", "Server of the page", "active (it rendered this page)", ssrVersion);
  }
  const about = "API of the application";
  try {
    const { healthy, version } = await fetchApiState(apiUrl);
    const active = healthy ? "active (healthy)" : "failed (it says that it is not healthy)";
    return show(healthy ? "●" : "×", about, active, version || "unknown");
  } catch {
    return show("○", about, "unknown (it does not answer)", "unknown");
  }
}

const KEYS: Row[] = [
  { name: "Up, Down", value: "the commands typed before" },
  { name: "Tab", value: "complete; twice, list what fits" },
  { name: "Ctrl+C", value: "leave the line, or the command" },
  { name: "Ctrl+D", value: "logout, on an empty line" },
  { name: "Ctrl+L", value: "clear the screen" },
  { name: "Ctrl+A, E", value: "go to the start, to the end" },
  { name: "Ctrl+U, K", value: "delete to the start, to the end" },
  { name: "Esc, Tab", value: "leave the command line with the keyboard" },
];

export const COMMANDS: Command[] = [
  {
    name: "adduser",
    alias: "useradd",
    summary: "open an account, for a guest",
    usage: "adduser [email]",
    details:
      "Sends an email to the address. Its link comes back to this console, that asks for the " +
      "password of the new account: it is never taken on the line.",
    takes: isEmail,
    run: (terminal, [email]) => {
      const { config, go, print } = terminal;
      if (config.signUp === null) {
        return print(text(NO_ACCOUNTS));
      }
      if (!config.signUp) {
        return print(text("adduser: this server does not take new accounts"));
      }
      if (config.onPage) {
        const given = email !== undefined && isEmail(email) ? email : "";
        return askForAccount(terminal, given).catch(() => print(text(AWAY)));
      }
      print(text("Going to the page of the accounts."));
      go("/sign-up");
    },
  },
  {
    name: "cat",
    summary: "show a file",
    usage: "cat file...",
    details: "Shows the files that ls lists: there is no other one.",
    takes: () => true,
    words: () => Object.keys(FILES),
    run: ({ config, name: who, print }, names) => {
      if (names.length === 0) {
        return print(text("usage: cat file..."));
      }
      for (const name of names) {
        const file = Object.hasOwn(FILES, name) ? FILES[name](config, who) : null;
        print(...(file ?? [text(`cat: ${name}: No such file or directory`)]));
      }
    },
  },
  {
    name: "clear",
    summary: "clear the screen",
    usage: "clear",
    run: ({ clear }) => clear(),
  },
  {
    name: "help",
    summary: "list the commands, or explain one",
    usage: "help [command]",
    takes: () => true,
    words: (before) => (before.length === 0 ? names() : []),
    run: ({ print }, [name]) => {
      if (name === undefined) {
        const rows = COMMANDS.map(({ name, alias, summary }) => ({
          name: alias ? `${name}, ${alias}` : name,
          value: summary,
        }));
        return print(
          text("Type man and a name to find out more about a command."),
          text(""),
          { kind: "rows", label: "Commands", rows },
          text(""),
          { kind: "rows", label: "Keys", rows: KEYS },
        );
      }
      const command = find(name);
      if (!command) {
        return print(text(`bash: help: no help topics match \`${name}'`));
      }
      const about = sentence(command.summary);
      print(text(`${name}: ${command.usage}`), { kind: "text", text: about, indented: true });
    },
  },
  {
    name: "history",
    summary: "list the commands typed since the login",
    usage: "history",
    run: ({ print, typed }) => {
      const lines = typed.map((line, index) => `${String(index + 1).padStart(5)}  ${line}`);
      print(text(lines.join("\n")));
    },
  },
  {
    name: "login",
    summary: "log in as somebody else",
    usage: "login [--web]",
    details:
      "Asks for the email and the password, then for a code when the account has a second factor. " +
      "The password is not shown, and is never taken on the line.\n\n" +
      "--web  on the page of the accounts, for a passkey or a forgotten password",
    words: (before) => (before.length === 0 ? ["--web"] : []),
    run: (terminal, [option]) => {
      if (option !== "--web") {
        return login(terminal);
      }
      if (terminal.config.signUp === null) {
        return terminal.print(text(NO_ACCOUNTS));
      }
      terminal.print(text("Going to the page of the accounts."));
      terminal.go("/sign-in");
    },
  },
  {
    name: "logout",
    alias: "exit",
    summary: "end your session, and go back to the login",
    usage: "logout",
    run: logout,
  },
  {
    name: "ls",
    summary: "list the files that cat shows",
    usage: "ls",
    run: ({ print }) => print(text(Object.keys(FILES).join("  "))),
  },
  {
    name: "man",
    summary: "read the manual of a command",
    usage: "man command",
    takes: () => true,
    words: (before) => (before.length === 0 ? names() : []),
    run: ({ print }, [name]) => {
      if (name === undefined) {
        return print(text("What manual page do you want?\nFor example, try 'man login'."));
      }
      const command = find(name);
      if (!command) {
        return print(text(`man: No manual entry for ${name}`));
      }
      const { summary, usage, details = sentence(summary) } = command;
      const parts = [
        ["NAME", `${name} - ${summary}`],
        ["SYNOPSIS", usage],
        ["DESCRIPTION", details],
      ];
      print(
        ...parts.flatMap(([title, body], index): Block[] => [
          ...(index ? [text("")] : []),
          text(title),
          { kind: "text", text: body, indented: true },
        ]),
      );
    },
  },
  {
    name: "systemctl",
    summary: "show the state of what runs here",
    usage: "systemctl status [service...]",
    details: "Shows the health and the versions of the api, of the ssr and of the web app.",
    takes: () => true,
    words: (before) => (before.length === 0 ? ["status"] : before[0] === "status" ? UNITS : []),
    run: async ({ config, print }, [verb, ...wanted]) => {
      if (verb !== "status") {
        const usage = "usage: systemctl status [service...]";
        return print(text(verb ? `Unknown command verb '${verb}'.` : usage));
      }
      // In development, nothing rendered the page.
      const known = config.ssrVersion ? UNITS : UNITS.filter((name) => name !== "ssr");
      const all = wanted.length ? wanted.map((name) => name.replace(/\.service$/, "")) : known;
      const blocks = await Promise.all(
        all.map((name) =>
          known.includes(name)
            ? unit(name, config)
            : [text(`Unit ${name}.service could not be found.`)],
        ),
      );
      print(...blocks.flatMap((block, index) => (index ? [text(""), ...block] : block)));
    },
  },
  {
    name: "whoami",
    summary: "say who is logged in",
    usage: "whoami",
    run: ({ name, print }) => print(text(name)),
  },
];

const names = () => COMMANDS.flatMap(({ name, alias }) => (alias ? [name, alias] : [name])).sort();

export function find(name: string): Command | undefined {
  return COMMANDS.find((command) => command.name === name || command.alias === name);
}

/** The names that this console had. */
const MEANT: Record<string, string> = {
  "sign-in": "login",
  "sign-out": "logout",
  "sign-up": "adduser",
};
const meant = (name: string) => (Object.hasOwn(MEANT, name) ? MEANT[name] : undefined);

/**
 * What is shown and kept of a line. The words that a command does not take are dropped: somebody
 * may have typed a password after "login".
 */
export function shown(line: string): string {
  const [name = "", ...words] = line.trim().split(/\s+/);
  const command = find(name);
  if (!command && !meant(name)) {
    return line;
  }
  const known = command?.words?.([]) ?? [];
  const kept = words.filter((word) => known.includes(word) || command?.takes?.(word));
  return [name, ...kept].join(" ");
}

export async function run(line: string, terminal: Terminal): Promise<void> {
  const [name = "", ...words] = line.trim().split(/\s+/);
  const command = find(name);
  if (command) {
    await command.run(terminal, words);
  } else if (name) {
    const hint = meant(name);
    terminal.print(
      text(`bash: ${name}: command not found${hint ? `\nDid you mean: ${hint}` : ""}`),
    );
  }
}

/** As bash: the line that Tab makes of this one, and what fits when it cannot choose. */
export function complete(line: string): { line: string; fits: string[] } {
  const [, before, word] = /^(.*?)(\S*)$/s.exec(line) as unknown as string[];
  const [name, ...words] = before.trim().split(/\s+/).filter(Boolean);
  const all = name === undefined ? names() : (find(name)?.words?.(words) ?? []);
  const fits = all.filter((one) => one.startsWith(word));
  if (fits.length === 0) {
    return { line, fits };
  }
  let common = fits[0];
  while (!fits.every((one) => one.startsWith(common))) {
    common = common.slice(0, -1);
  }
  return { line: `${before}${common}${fits.length === 1 ? " " : ""}`, fits };
}
