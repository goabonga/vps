// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";
import { COMMANDS, NO_ACCOUNTS } from "../src/console/commands";

const alone = { apiUrl: "http://api.test", ssrVersion: "1.2.3", signUp: null, onPage: false };
const accounts = { apiUrl: "", ssrVersion: "1.2.3", signUp: true, onPage: true };
const running = { "/api/health": { status: "ok" }, "/api/version": { version: "9.9.9" } };
const SECRET = "a-sentence-that-nobody-sees";

type Reply = (init?: RequestInit) => Response | Promise<Response>;

/** Answers each path with a body or with what a function gives, or with an error. */
function serve(bodies: Record<string, unknown>) {
  const asked = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async (url, init) => {
    const body = bodies[new URL(url, "http://page.test").pathname];
    return typeof body === "function"
      ? (body as Reply)(init)
      : Response.json(body ?? {}, { status: body ? 200 : 503 });
  });
  vi.stubGlobal("fetch", asked);
  return asked;
}

const field = () => screen.getByLabelText<HTMLTextAreaElement>(/^Command\./);
const output = () => screen.getByRole("log");
const lines = () => [...output().children].map((one) => one.textContent);

function press(key: string, more: object = {}) {
  return fireEvent.keyDown(document.activeElement ?? document.body, { key, ...more });
}

function write(text: string) {
  field().focus();
  press("x");
  fireEvent.change(field(), { target: { value: text } });
}

async function type(text: string) {
  write(text);
  await act(async () => void press("Enter"));
}

/** The field of what is asked now. */
function asked(label: RegExp): Promise<HTMLInputElement> {
  return waitFor(() => {
    const input = screen.getByLabelText<HTMLInputElement>(label);
    expect(input.tabIndex).toBe(0);
    return input;
  });
}

async function reply(label: RegExp, text: string) {
  const input = await asked(label);
  input.focus();
  fireEvent.keyDown(input, { key: "a" });
  fireEvent.change(input, { target: { value: text } });
  await act(async () => void fireEvent.submit(input));
}

const LOGIN = /^Login/;
const ME = "me@mail.test";

async function open(config: typeof accounts | typeof alone = alone, name = "guest") {
  render(<App config={config} />);
  await reply(LOGIN, name);
}

/** The page of somebody who has a session. */
async function openSignedIn() {
  render(<App config={accounts} />);
  await waitFor(() => expect(document.body).toHaveTextContent("01234567@vps:~$"));
}

const nobody = () => new Response("{}", { status: 401 });
const somebody = { id: "0123456789abcdef", roles: ["editor"] };

/** The accounts, that somebody has a session with after an answer "done". */
function serveAccounts(bodies: Record<string, unknown> = {}, signedIn = false) {
  let me: Reply = signedIn ? () => Response.json(somebody) : nobody;
  return serve({
    "/api/me": () => me(),
    "/sign-in/password": () => {
      me = () => Response.json(somebody);
      return Response.json({ result: "done" });
    },
    "/sign-out": () => {
      me = nobody;
      return Response.json({ next: "" });
    },
    ...bodies,
  });
}

beforeEach(() => window.localStorage.clear());
afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

describe("the login screen", () => {
  it("lets a guest in without asking anything to a server", async () => {
    const calls = serve({});
    await open();

    expect(lines()).toContain("No account? Log in as guest, without a password.");
    expect(lines()).toContain("vps login: guest");
    expect(output()).toHaveTextContent("DevOps");
    expect(lines().at(-1)).toBe("Type help to list the commands.");
    await type("whoami");
    expect(lines().slice(-2)).toEqual(["guest@vps:~$ whoami", "guest"]);
    expect(calls).not.toHaveBeenCalled();
    expect(screen.getAllByRole("link")[0]).toHaveAttribute("href", "https://github.com/goabonga");
  });

  it("lets a guest in who presses the word", async () => {
    render(<App config={alone} />);
    const word = await screen.findByRole("button", { name: "guest" });
    await act(async () => void fireEvent.click(word));

    expect(field()).toBeInTheDocument();
    expect(word).toBeDisabled();
  });

  it("asks a guest once, and keeps nothing else", async () => {
    await open();
    cleanup();
    expect(Object.keys(window.localStorage)).toEqual(["guest"]);
    render(<App config={alone} />);

    expect(await screen.findByLabelText(/^Command/)).toBeInTheDocument();
    expect(output()).toHaveTextContent(/^Last login: \w{3} \w{3} \d\d \d\d:\d\d:\d\d \d{4}/);
    expect(output()).not.toHaveTextContent("DevOps");
  });

  it("works in a browser that keeps nothing", async () => {
    vi.stubGlobal("localStorage", undefined);
    await open();
    await type("whoami");

    expect(lines().at(-1)).toBe("guest");
  });

  it("still lets a guest in when the accounts do not answer", async () => {
    serve({});
    await open(accounts, ME);
    await reply(/^Password\./, SECRET);
    await waitFor(() => expect(lines().at(-1)).toContain("do not answer"));
    await reply(LOGIN, "guest");

    expect(field()).toBeInTheDocument();
  });

  it("signs in without showing nor keeping the password", async () => {
    const calls = serveAccounts();
    await open(accounts, ME);
    const input = await asked(/^Password\./);
    expect(input).toHaveAttribute("type", "password");
    expect(input).toHaveAttribute("autocomplete", "current-password");
    expect(input.form?.elements.namedItem("username")).toHaveValue(ME);
    await reply(/^Password\./, SECRET);

    await waitFor(() => expect(document.body).toHaveTextContent("01234567@vps:~$"));
    expect(output()).toHaveTextContent("DevOps");
    expect(output()).not.toHaveTextContent("adduser");
    const call = calls.mock.calls.find(([url]) => url === "/sign-in/password");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ email: ME, password: SECRET });
    expect(call?.[1]?.headers).toHaveProperty("X-Vps-Page", "1");
    await type("history");
    expect(document.documentElement.outerHTML).not.toContain(SECRET);
    expect(window.localStorage).toHaveLength(0);
  });

  it("goes straight to the shell of who has a session", async () => {
    serveAccounts({}, true);
    await openSignedIn();

    expect(output()).not.toHaveTextContent("login:");
  });

  it("asks again after an empty name", async () => {
    await open(alone, "");
    await asked(LOGIN);

    expect(lines().at(-1)).toBe("vps login: ");
  });

  it("does not tell the server a name that cannot be one", async () => {
    const calls = serveAccounts();
    await open(accounts, "root");
    await reply(/^Password\./, SECRET);

    await waitFor(() => expect(lines()).toContain("Login incorrect"));
    expect(calls.mock.calls.map(([url]) => url)).toEqual(["/api/me"]);
  });

  it("says the same of every refusal, and where a password is recovered", async () => {
    serveAccounts({ "/sign-in/password": { result: "refused" } });
    await open(accounts, ME);
    await reply(/^Password\./, SECRET);

    await waitFor(() => expect(lines().at(-2)).toBe("Login incorrect"));
    expect(screen.getByRole("link")).toHaveAttribute("href", "/sign-in");
    await asked(LOGIN);
  });

  it("asks for a code, and again when it is wrong", async () => {
    const codes = [{ result: "refused" }, { result: "done" }];
    let me: Reply = nobody;
    const calls = serve({
      "/api/me": () => me(),
      "/sign-in/password": { result: "code", factors: ["authenticator", "recovery-code"] },
      "/sign-in/code": () => {
        me = () => Response.json(somebody);
        return Response.json(codes.shift());
      },
    });
    await open(accounts, ME);
    await reply(/^Password\./, SECRET);
    await reply(/^Code/, "111111");
    await waitFor(() => expect(lines()).toContain("Wrong code"));
    await reply(/^Code/, "222222");

    await screen.findByLabelText(/^Command/);
    expect(calls.mock.calls.filter(([url]) => url === "/sign-in/code")).toHaveLength(2);
  });

  it.each([
    [{ result: "too-many" }, "Too many attempts"],
    [{ result: "away" }, "do not answer"],
    [{ result: "over" }, "Login timed out"],
    [{}, "do not answer"],
  ])("says why nobody came in: %o", async (body, said) => {
    serveAccounts({ "/sign-in/password": body });
    await open(accounts, ME);
    await reply(/^Password\./, SECRET);

    await waitFor(() => expect(lines().at(-1)).toContain(said));
    await asked(LOGIN);
  });

  it("starts again with Ctrl+C", async () => {
    await open(accounts, ME);
    const input = await asked(/^Password\./);
    fireEvent.change(input, { target: { value: SECRET } });
    input.focus();
    press("c", { ctrlKey: true });

    expect(lines().at(-1)).toBe("Password: ^C");
    expect(await asked(LOGIN)).toHaveValue("");
  });

  it("does not ask for a password that it cannot use", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { assign });
    await open(alone, ME);
    await waitFor(() => expect(lines().at(-1)).toBe(NO_ACCOUNTS));
    cleanup();

    serveAccounts();
    await open({ ...accounts, onPage: false }, ME);
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/sign-in"));
  });

  it("goes to the accounts for a passkey alone", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { assign });
    serveAccounts({ "/sign-in/password": { result: "code", factors: ["passkey"] } });
    await open(accounts, ME);
    await reply(/^Password\./, SECRET);

    await waitFor(() => expect(assign).toHaveBeenCalledWith("/sign-in"));
  });
});

describe("the shell", () => {
  it("lists every command, and explains each one", async () => {
    await open();
    await type("help");

    const table = screen.getByRole("table", { name: "Commands" });
    for (const { name, alias, summary, usage } of COMMANDS) {
      expect(table).toHaveTextContent(`${alias ? `${name}, ${alias}` : name}${summary}`);
      await type(`help ${name}`);
      expect(lines().at(-2)).toBe(`${name}: ${usage}`);
      await type(`man ${name}`);
      const page = lines().slice(-8, -1);
      expect(page.slice(0, 2)).toEqual(["NAME", `${name} - ${summary}`]);
      expect(page.slice(3, 5)).toEqual(["SYNOPSIS", usage]);
    }
    await type("help nothing");
    expect(lines().at(-1)).toBe("bash: help: no help topics match `nothing'");
    await type("man nothing");
    expect(lines().at(-1)).toBe("man: No manual entry for nothing");
  });

  it("shows the files that it has, and no other one", async () => {
    await open();
    await type("ls");
    expect(lines().at(-1)).toBe("/etc/issue  /etc/motd  projects");
    await type("clear");
    await type("cat /etc/motd /etc/issue projects");
    expect(output()).toHaveTextContent("DevOps");
    expect(output()).toHaveTextContent("No account?");
    expect(screen.getByRole("link", { name: "multicz" })).toBeInTheDocument();
    await type("cat /etc/passwd");
    expect(lines().at(-1)).toBe("cat: /etc/passwd: No such file or directory");
    await type("cat constructor");
    expect(lines().at(-1)).toBe("cat: constructor: No such file or directory");
  });

  it("answers as bash to what it does not know, and to nothing", async () => {
    await open();
    await type("<b>foo</b> bar");
    expect(lines().slice(-2)).toEqual([
      "guest@vps:~$ <b>foo</b> bar",
      "bash: <b>foo</b>: command not found",
    ]);
    expect(document.querySelector("b")).toBeNull();

    await type("");
    expect(lines().at(-1)).toBe("guest@vps:~$ ");
    await type("constructor");
    expect(lines().at(-1)).toBe("bash: constructor: command not found");
  });

  it.each([
    ["sign-in", "login"],
    ["sign-up", "adduser"],
    ["sign-out", "logout"],
  ])("says the name of today for %s", async (old, name) => {
    await open();
    await type(`${old} ${SECRET}`);

    expect(lines().slice(-2)).toEqual([
      `guest@vps:~$ ${old}`,
      `bash: ${old}: command not found\nDid you mean: ${name}`,
    ]);
    expect(COMMANDS.map((command) => command.name)).not.toContain(old);
  });

  it("goes through the commands with the arrows, and gives the draft back", async () => {
    await open();
    await type("whoami");
    await type("");
    await type("help");
    write("dra");

    const seen = ["ArrowUp", "ArrowUp", "ArrowUp", "ArrowDown", "ArrowDown", "ArrowDown"].map(
      (key) => {
        press(key);
        return field().value;
      },
    );
    expect(seen).toEqual(["help", "whoami", "whoami", "help", "dra", "dra"]);
    await type("history");
    expect(lines().at(-1)).toBe("    1  whoami\n    2  help\n    3  history");
  });

  it("completes with Tab, lists with the second one, and lets Escape then Tab leave", async () => {
    await open();
    write("add");
    expect(press("Tab")).toBe(false);
    expect(field()).toHaveValue("adduser ");

    const count = lines().length;
    write("man log");
    press("Tab");
    press("Tab");
    expect(lines().slice(count)).toEqual(["guest@vps:~$ man log", "login  logout"]);
    for (const [start, whole] of [
      ["cat /etc/m", "cat /etc/motd "],
      ["systemctl s", "systemctl status "],
      ["systemctl status a", "systemctl status api "],
      ["whoami x", "whoami x"],
    ]) {
      write(start);
      press("Tab");
      expect(field()).toHaveValue(whole);
    }

    press("Escape");
    expect(press("Tab")).toBe(true);
    expect(press("Tab", { shiftKey: true })).toBe(true);
  });

  it("edits the line with the keys of a shell", async () => {
    await open();
    const after = (text: string, at: number, key: string) => {
      write(text);
      field().setSelectionRange(at, at);
      expect(press(key, { ctrlKey: true })).toBe(false);
      return [field().value, field().selectionStart];
    };
    expect(after("one two", 3, "a")).toEqual(["one two", 0]);
    expect(after("one two", 3, "e")).toEqual(["one two", 7]);
    expect(after("one two", 3, "u")).toEqual([" two", 0]);
    expect(after("one two", 3, "k")).toEqual(["one", 3]);
    expect(after("one two three", 8, "w")).toEqual(["one three", 4]);

    write("one");
    press("c", { ctrlKey: true });
    expect(lines().at(-1)).toBe("guest@vps:~$ one^C");
    expect(field()).toHaveValue("");
    write("kept");
    press("l", { ctrlKey: true });
    expect(lines()).toEqual([]);
    expect(field()).toHaveValue("kept");
  });

  it("leaves the caret after the first letter of a new line", async () => {
    await open();
    for (const key of ["l", "u"]) {
      press(key, { ctrlKey: true });
      write("h");
      expect(field().selectionStart).toBe(1);
      write("");
    }
  });

  it("puts the cursor where the caret is", async () => {
    await open();
    write("help");
    field().setSelectionRange(1, 1);
    fireEvent.select(field());

    expect(document.querySelector("form:not(.hidden) .cursor")).toHaveTextContent("e");
  });

  it("clears the screen", async () => {
    await open();
    await type("clear");

    expect(lines()).toEqual([]);
    expect(field()).toHaveFocus();
  });

  it("forgets the command that Ctrl+C left", async () => {
    let answer = () => {};
    serve({
      ...running,
      "/api/health": () => new Promise((resolve) => (answer = () => resolve(new Response()))),
    });
    await open();
    await type("systemctl status");
    press("c", { ctrlKey: true });
    await act(async () => answer());

    expect(lines().at(-1)).toBe("^C");
  });
});

describe("systemctl", () => {
  const shown = (id: string) => screen.findByTestId(id);

  it("shows the health and the versions of the configured api", async () => {
    const calls = serve(running);
    await open();
    await type("systemctl status");

    expect(await shown("api-active")).toHaveTextContent("active (healthy)");
    expect(await shown("api-version")).toHaveTextContent("9.9.9");
    expect(await shown("web-version")).toHaveTextContent(pkg.version);
    expect(await shown("ssr-version")).toHaveTextContent("1.2.3");
    const urls = calls.mock.calls.map(([url]) => url);
    expect(urls).toEqual(["http://api.test/api/health", "http://api.test/api/version"]);
  });

  it("says when the api does not answer, and when nothing rendered the page", async () => {
    serve({});
    await open({ ...alone, ssrVersion: "" });
    await type("systemctl status");

    expect(await shown("api-active")).toHaveTextContent("unknown (it does not answer)");
    expect(await shown("api-version")).toHaveTextContent("unknown");
    expect(screen.queryByTestId("ssr-version")).toBeNull();
    await type("systemctl status ssr");
    expect(lines().at(-1)).toBe("Unit ssr.service could not be found.");
  });

  it("does not call an api healthy when it says that it is not", async () => {
    serve({ ...running, "/api/health": { status: "failing" } });
    await open();
    await type("systemctl status api.service");

    expect(await shown("api-active")).toHaveTextContent(/^failed/);
    expect(screen.queryByTestId("web-version")).toBeNull();
  });

  it("only knows how to show", async () => {
    await open();
    await type("systemctl stop api");

    expect(lines().at(-1)).toBe("Unknown command verb 'stop'.");
  });
});

describe("logout", () => {
  const leave: [string, () => Promise<void>][] = [
    ["logout", () => type("logout")],
    ["exit", () => type("exit")],
    ["Ctrl+D", async () => act(async () => void press("d", { ctrlKey: true }))],
  ];

  it.each(leave)("goes back to the login screen with %s, for a guest too", async (_, out) => {
    const calls = serveAccounts();
    await open(accounts);
    field().focus();
    await out();

    await asked(LOGIN);
    expect(lines()[0]).toContain("vps");
    await reply(LOGIN, "guest");
    expect(lines().at(-1)).toContain("adduser to open an account");
    await type("exit");
    await asked(LOGIN);
    expect(output()).not.toHaveTextContent("DevOps");
    expect(window.localStorage).toHaveLength(0);
    expect(calls.mock.calls.map(([url]) => url)).not.toContain("/sign-out");
  });

  it("ends the session, and the one of the accounts when there is one", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { assign });
    const next = "https://auth.test/logout";
    const calls = serveAccounts({ "/sign-out": { next } }, true);
    await openSignedIn();
    await type("logout");

    await waitFor(() => expect(assign.mock.calls).toEqual([[next]]));
    const call = calls.mock.calls.find(([url]) => url === "/sign-out");
    expect(call?.[1]).toEqual({ method: "POST", headers: { "X-Vps-Page": "1" } });
  });

  it("forgets the name and the commands of who left", async () => {
    serveAccounts({}, true);
    await openSignedIn();
    await type("whoami");
    await type("logout");
    await reply(LOGIN, "guest");
    await type("history");

    expect(lines().at(-1)).toBe("    1  history");
    expect(document.body).not.toHaveTextContent("01234567");
  });

  it("does not say that it signed out when it did not", async () => {
    serveAccounts({ "/sign-out": undefined }, true);
    await openSignedIn();
    await type("logout");

    await waitFor(() => expect(lines().at(-1)).toContain("do not answer"));
    expect(document.body).toHaveTextContent("01234567@vps:~$");
  });

  it("leaves a line that is written alone", async () => {
    await open();
    write("help");
    expect(press("d", { ctrlKey: true })).toBe(true);
  });
});

describe("login", () => {
  it("asks who it is again, and Ctrl+C gives the shell back", async () => {
    await open();
    await type(`login ${SECRET}`);
    await asked(LOGIN);
    press("c", { ctrlKey: true });

    expect(field()).toBeInTheDocument();
    expect(document.documentElement.outerHTML).not.toContain(SECRET);
  });

  it("ends the session of who becomes a guest", async () => {
    const calls = serveAccounts({}, true);
    await openSignedIn();
    await type("login");
    await reply(LOGIN, "guest");

    await waitFor(() => expect(document.body).toHaveTextContent("guest@vps:~$"));
    expect(calls.mock.calls.map(([url]) => url)).toContain("/sign-out");
  });

  it("goes to the page of the accounts when it is asked to", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { assign });
    serveAccounts();
    await open(accounts);
    await type("login --web");

    expect(assign).toHaveBeenCalledWith("/sign-in");
  });
});

describe("adduser", () => {
  it("asks for the address, or takes it on the line, and never keeps another word", async () => {
    const calls = serveAccounts({ "/sign-up/email": { result: "sent" } });
    await open(accounts);
    await type(`adduser ${SECRET}`);
    await reply(/^Email/, "new@mail.test");
    await waitFor(() => expect(lines().at(-1)).toContain("An email goes to new@mail.test"));
    await type(`useradd other@mail.test ${SECRET}`);
    await waitFor(() => expect(lines().at(-1)).toContain("An email goes to other@mail.test"));

    const bodies = calls.mock.calls.flatMap(([, init]) => (init?.body ? [String(init.body)] : []));
    expect(bodies).toEqual(['{"email":"new@mail.test"}', '{"email":"other@mail.test"}']);
    await type("history");
    expect(document.documentElement.outerHTML).not.toContain(SECRET);
  });

  it("says when nobody can have an account", async () => {
    serveAccounts();
    await open({ ...accounts, signUp: false });
    await type("adduser");
    expect(lines().at(-1)).toContain("does not take new accounts");
    cleanup();
    window.localStorage.clear();

    await open(alone);
    await type("useradd");
    expect(lines().at(-1)).toBe(NO_ACCOUNTS);
  });

  it("goes to the accounts when nothing is typed here", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { assign });
    serveAccounts();
    await open({ ...accounts, onPage: false });
    await type("adduser");

    expect(assign).toHaveBeenCalledWith("/sign-up");
  });

  it("asks for the password after the link of the email", async () => {
    window.history.replaceState(null, "", "/#token=abc");
    const answers = [{ result: "weak", reason: "Too short." }, { result: "done" }];
    const calls = serveAccounts({
      "/sign-up/link": { result: "link", email: "new@mail.test" },
      "/sign-up/password": () => Response.json(answers.shift()),
    });
    render(
      <StrictMode>
        <App config={accounts} />
      </StrictMode>,
    );
    expect(window.location.href).not.toContain("abc");

    const input = await asked(/^New password/);
    expect(input).toHaveAttribute("autocomplete", "new-password");
    expect(input.form?.elements.namedItem("username")).toHaveValue("new@mail.test");
    await reply(/^New password/, SECRET);
    await reply(/^The same/, "another");
    await waitFor(() => expect(lines().at(-1)).toContain("do not match"));
    for (const said of ["Too short.", "The account is open."]) {
      await reply(/^New password/, SECRET);
      await reply(/^The same/, SECRET);
      await waitFor(() => expect(output()).toHaveTextContent(said));
    }
    await asked(LOGIN);
    const sent = calls.mock.calls.filter(([url]) => url === "/sign-up/password");
    expect(JSON.parse(String(sent[0][1]?.body))).toEqual({ token: "abc", password: SECRET });
    expect(document.documentElement.outerHTML).not.toContain(SECRET);
  });

  it("says when the link is over", async () => {
    window.history.replaceState(null, "", "/#token=abc");
    serveAccounts({ "/sign-up/link": { result: "over" } });
    render(<App config={accounts} />);

    await asked(LOGIN);
    expect(lines()[0]).toContain("This link is over");
  });
});
