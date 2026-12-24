// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { Api, ApiError, explain } from "../src/api";
import { App } from "../src/App";
import { AccountPage, Paid } from "../src/pages/AccountPage";
import { Playground } from "../src/pages/Playground";
import { Subscribe } from "../src/pages/Subscribe";
import { account, consumption, nobody, offer, Refusal, serve } from "./service";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };
const api = new Api("http://api.test");
const nothing = () => Promise.resolve();

function open(address = "#/", signedIn = false) {
  window.location.hash = address;
  if (signedIn) {
    localStorage.setItem("inference:signed-in", "1");
  }
  return render(<App config={config} />);
}

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("scrollTo", vi.fn());
  HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) {
    this.open = true;
  });
  HTMLDialogElement.prototype.close = vi.fn();
  URL.createObjectURL = vi.fn(() => "blob:picture");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => vi.unstubAllGlobals());

describe("the versions of the site", () => {
  it("shows the health and the version of the configured api", async () => {
    serve({});
    open();

    expect(await screen.findByText("healthy")).toBe(screen.getByTestId("api-health"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
    expect(screen.getByTestId("web-version")).toHaveTextContent(pkg.version);
    expect(screen.getByTestId("ssr-version")).toHaveTextContent("1.2.3");
  });

  it("says when the api does not answer", async () => {
    serve({
      "GET /health": undefined,
      "GET /version": undefined,
      "GET /inference/offer": undefined,
    });
    open();

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(await screen.findByRole("alert")).toBeVisible();
  });

  it("says that it runs in development when no server rendered the page", () => {
    serve({});
    render(<App config={{ apiUrl: "", ssrVersion: "" }} />);

    expect(screen.getByTestId("ssr-version")).toHaveTextContent("development");
  });
});

describe("the first page", () => {
  it("shows the plans, and each model with its price and its state", async () => {
    serve({});
    open();

    expect(await screen.findByText("€9")).toBeVisible();
    expect(screen.getByText("500 credits")).toBeVisible();
    expect(screen.getByRole("link", { name: "Choose Pro" })).toHaveAttribute(
      "href",
      "#/subscribe/pro",
    );
    expect(screen.getByText(/4 open now, 1 really run by us/)).toBeVisible();
    const lines = screen.getAllByRole("listitem").map((line) => line.textContent);
    expect(lines).toContainEqual(expect.stringMatching(/small-chat.*sees pictures.*Ready/));
    expect(lines).toContainEqual(expect.stringMatching(/large-chat.*20.0 GB.*On request/));
  });

  it("searches and filters the catalogue", async () => {
    serve({});
    open();
    const board = () =>
      screen.queryAllByRole("link", { name: /^Title of/ }).map((link) => link.textContent);

    fireEvent.change(await screen.findByLabelText("Search"), { target: { value: "CHAT small" } });
    expect(board()).toEqual(["Title of small-chat"]);
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "" } });
    for (const [label, value, count] of [
      ["Task", "chat", 3],
      ["Size", "large", 1],
      ["Licence", "MIT", 0],
    ] as const) {
      fireEvent.change(screen.getByLabelText(label), { target: { value } });
      expect(board()).toHaveLength(count);
    }
    fireEvent.click(screen.getByRole("button", { name: "Show all of them" }));
    fireEvent.change(screen.getByLabelText("State"), { target: { value: "tried" } });
    expect(board()).toEqual(["Title of small-chat"]);
    expect(screen.getByText("1 of 6 models")).toBeVisible();
  });

  it("offers nothing to buy while the payment is closed", async () => {
    serve({
      "GET /inference/offer": {
        ...offer,
        plans: [],
        models: [],
        open: { accounts: false, payment: false },
      },
    });
    open();

    expect(await screen.findByText("No plan is on sale for now.")).toBeVisible();
    expect(screen.getByText("0 of 0 models")).toBeVisible();
    expect(screen.queryByRole("link", { name: /Choose/ })).toBeNull();
  });
});

describe("the documentation", () => {
  it("only shows the requests of the models that are open", async () => {
    serve({});
    open("#/docs");

    expect(await screen.findByRole("heading", { name: "Embeddings" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Speech to text" })).toBeNull();
    expect(screen.getByLabelText("Embeddings, an example")).toHaveTextContent(
      "http://api.test/api/v1",
    );
  });
});

describe("the page of a model", () => {
  it("tells what was tried, and what was not", async () => {
    serve({});
    open("#/models/small-chat");
    expect(await screen.findByText("24 December 2026, 2 threads.")).toBeVisible();
    expect(screen.getByLabelText("Python")).toHaveTextContent('model="small-chat"');
    expect(screen.getByRole("link", { name: "See the plans" })).toBeVisible();
  });

  it("says why a model is closed, and takes a wish for one without a machine", async () => {
    const { sent } = serve({
      "GET /chevetre/account": account(),
      "POST /inference/wishes": { sent: true },
    });
    const { unmount } = open("#/models/closed-chat");
    expect(await screen.findByText(/licence forbids some uses/)).toBeVisible();
    unmount();

    open("#/models/large-chat", true);
    fireEvent.submit(await screen.findByRole("button", { name: "Ask for it" }));
    expect(await screen.findByText(/The seller will read it/)).toBeVisible();
    expect(sent("POST", "/wishes")).toEqual([{ model: "example/large-chat" }]);
    expect(screen.getByText(/Nobody|nobody ran it here/)).toBeVisible();
  });

  it("says that a model does not exist", async () => {
    serve({});
    open("#/models/unknown");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("no such model");
  });
});

describe("a try", () => {
  const picture = new File(["x"], "house.jpg", { type: "image/jpeg" });
  const one = (id: string) => offer.models.find((model) => model.id === id)!;

  function send() {
    fireEvent.submit(screen.getByRole("button", { name: "Send" }));
  }

  it("shows a chat as it is written, once the machine is awake", async () => {
    let turns = 0;
    const stream = ["Rome", " is"]
      .map((content) => `data: ${JSON.stringify({ choices: [{ delta: { content } }] })}\n\n`)
      .join("");
    const { sent } = serve({
      "POST /inference/try/chat/completions": () => {
        turns += 1;
        return turns < 3
          ? new Refusal(503, "model_starting", "the machine starts")
          : new Response(stream + "data: [DONE]\n\n");
      },
    });
    const wait = vi.fn(nothing);
    render(<Playground api={api} model={one("small-chat")} wait={wait} />);
    fireEvent.change(screen.getByLabelText("Your message"), { target: { value: "Italy?" } });
    send();

    expect(await screen.findByText("Rome is")).toBeVisible();
    expect(wait.mock.calls).toEqual([[7], [7]]);
    expect(sent("POST", "/chat/completions").at(-1)).toEqual({
      model: "small-chat",
      messages: [{ role: "user", content: "Italy?" }],
      stream: true,
    });
  });

  it("plays what a model says, with one of its voices", async () => {
    const { sent } = serve({ "POST /inference/try/audio/speech": () => new Response("RIFF") });
    render(<Playground api={api} model={one("some-voice")} />);
    fireEvent.change(screen.getByLabelText("What to say"), { target: { value: "Hello" } });
    fireEvent.change(screen.getByLabelText("Voice"), { target: { value: "paul" } });
    send();

    expect(await screen.findByLabelText("What the model said")).toHaveAttribute(
      "src",
      "blob:picture",
    );
    expect(sent("POST", "/audio/speech")).toEqual([
      { model: "some-voice", input: "Hello", voice: "paul" },
    ]);
  });

  it("compares a picture with the one that comes back", async () => {
    const { sent } = serve({ "POST /inference/try/images/sky": () => new Response("picture") });
    const { container } = render(<Playground api={api} model={one("sky")} />);
    fireEvent.change(screen.getByLabelText(/A picture/), { target: { files: [picture] } });
    send();

    fireEvent.change(await screen.findByRole("slider"), { target: { value: "20" } });
    expect(container.querySelector(".over")).toHaveStyle({ clipPath: "inset(0 80% 0 0)" });
    expect(sent("POST", "/images/sky")).toEqual([picture]);
  });

  it("says why a request is refused", async () => {
    serve({ "POST /inference/try/embeddings": new Refusal(400, "x", "the text is too long") });
    render(<Playground api={api} model={one("some-embedding")} />);
    fireEvent.change(screen.getByLabelText("A text"), { target: { value: "a" } });
    send();

    expect(await screen.findByRole("alert")).toHaveTextContent("The text is too long.");
  });
});

describe("an abuse", () => {
  it("is reported without an account", async () => {
    const { sent } = serve({ "POST /inference/reports": { sent: true } });
    open("#/report");
    fireEvent.change(await screen.findByLabelText(/What happened/), {
      target: { value: "a false voice" },
    });
    fireEvent.submit(screen.getByRole("button", { name: "Send the report" }));

    expect(await screen.findByText(/Your report is sent/)).toBeVisible();
    expect(sent("POST", "/reports")).toEqual([{ text: "a false voice", contact: "" }]);
  });
});

describe("the order", () => {
  it("sends the plan, the price that was shown and what was accepted", async () => {
    const { sent } = serve({ "POST /chevetre/checkout": { url: "https://pay.test/1" } });
    const leave = vi.fn();
    render(<Subscribe api={api} offer={offer} account={nobody} wanted="pro" leave={leave} />);
    fireEvent.click(screen.getByLabelText(/€290 per year/));
    fireEvent.click(screen.getByLabelText("for your business"));
    fireEvent.click(screen.getByLabelText(/I have read/));
    fireEvent.submit(screen.getByRole("button", { name: "Order with obligation to pay" }));

    await waitFor(() => expect(leave).toHaveBeenCalledWith("https://pay.test/1"));
    expect(sent("POST", "/checkout")).toEqual([
      {
        plan: "pro",
        period: "year",
        amount: 29000,
        terms_version: "2026-12-24",
        accepts_terms: true,
        as_business: true,
      },
    ]);
  });

  it("waits for the webhook of Stripe", async () => {
    const refresh = vi.fn(nothing);
    const { rerender } = render(<Paid account={nobody} refresh={refresh} every={1} />);
    await waitFor(() => expect(refresh).toHaveBeenCalled());
    rerender(<Paid account={account()} refresh={refresh} every={1} />);
    expect(screen.getByRole("heading")).toHaveTextContent("Your subscription is open");
  });
});

describe("the account", () => {
  function show(state = account()) {
    return render(
      <AccountPage
        api={api}
        offer={offer}
        account={state}
        refresh={nothing}
        onSignedOut={vi.fn()}
      />,
    );
  }

  it("shows what was used and by which key", async () => {
    serve({});
    show();

    expect(await screen.findByText("12.5 of 100 credits")).toBeVisible();
    expect(screen.getByText(/ends with/)).toHaveTextContent("12.5 of 50 credits this month");
    expect(screen.getByRole("row", { name: /24 December 2026/ })).toHaveTextContent("sky13112");
  });

  it("shows a new key once, and revokes one", async () => {
    const { sent, fetchMock } = serve({
      "POST /inference/keys": { secret: "llm_secret" },
      "DELETE /inference/keys/k1": { revoked: true },
    });
    show();
    fireEvent.change(await screen.findByLabelText("Name of the key"), {
      target: { value: "crm" },
    });
    fireEvent.submit(screen.getByRole("button", { name: "Create a key" }));
    expect(await screen.findByLabelText("Your key")).toHaveTextContent("llm_secret");
    expect(sent("POST", "/keys")).toEqual([{ name: "crm", monthly_limit: null }]);

    fireEvent.click(screen.getByRole("button", { name: /^Revoke/ }));
    await waitFor(() => expect(sent("DELETE", "/keys/k1")).toHaveLength(1));
    const [, options] = fetchMock.mock.calls.find(([, one]) => one?.method === "DELETE") ?? [];
    expect(options?.headers).toMatchObject({ "X-Chevetre": "1" });
  });

  it("asks for the agreement before the first request", async () => {
    const closed = { code: "not_begun", message: "" };
    const { sent } = serve({
      "GET /inference/consumption": { ...consumption, month: null, closed },
      "POST /chevetre/delivery": { state: "active" },
    });
    show(account({ must_ask_delivery: true, may_withdraw: true }));
    fireEvent.click(await screen.findByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Start now" }));

    await waitFor(() => expect(sent("POST", "/delivery")).toHaveLength(1));
    expect(screen.getByText("The service has not started.")).toBeVisible();
  });

  it("lists the requests when it is asked to", async () => {
    const request = {
      at: "2026-12-24T10:00:00+00:00",
      key: null,
      model: "sky",
      state: "failed",
      error: "unsure",
      credits: 0,
      waited_ms: 1500,
      took_ms: 7200,
    };
    serve({ "GET /inference/history": { requests: [request], more: false } });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Show each request" }));

    const table = await screen.findByRole("region", { name: "Your requests" });
    expect(within(table).getByRole("row", { name: /This page/ })).toHaveTextContent(
      "Failed (unsure)01.5 s7.2 s",
    );
  });

  it("is deleted once the address is written again", async () => {
    const { sent } = serve({
      "GET /chevetre/account": account(),
      "DELETE /chevetre/account": { ok: true },
    });
    open("#/account", true);
    fireEvent.click(await screen.findByRole("button", { name: "Delete my account" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByRole("textbox"), {
      target: { value: "you@customer.example" },
    });
    fireEvent.submit(within(dialog).getByRole("button", { name: "Delete my account" }));

    await waitFor(() => expect(sent("DELETE", "/account")).toHaveLength(1));
    expect(localStorage.getItem("inference:signed-in")).toBeNull();
  });
});

describe("the end of a contract", () => {
  it("is asked with one button", async () => {
    const { sent } = serve({
      "GET /chevetre/account": account(),
      "POST /chevetre/cancellation": { ends_at: "2027-01-24T10:00:00+00:00" },
    });
    open("#/cancel", true);
    expect(await screen.findByText(/Example Starter, €9 per month/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Notify the cancellation" }));

    expect(await screen.findByText(/It ends on 24 January 2027/)).toBeVisible();
    expect(sent("POST", "/cancellation")).toHaveLength(1);
  });
});

describe("the texts of the seller", () => {
  it.each(["terms", "legal", "privacy", "uses"])("marks what is missing in %s", async (page) => {
    serve({});
    open(`#/${page}`);

    expect((await screen.findAllByText(/TO COMPLETE/))[0]).toBeVisible();
  });
});

describe("the errors", () => {
  it("are told with the words of the page, then with the ones of the api", () => {
    expect(explain(new ApiError("signed-out"))).toBe("Sign in first.");
    expect(explain(new ApiError("busy_model", "too many requests"))).toBe("Too many requests.");
    expect(explain(new ApiError("unknown"))).toMatch(/Something went wrong/);
    expect(explain(new TypeError())).toMatch(/does not answer/);
  });
});
