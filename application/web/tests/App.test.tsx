// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import pkg from "../package.json";
import { App } from "../src/App";
import { account, catalogue, nobody, Refusal, serve } from "./shop";

const config = { apiUrl: "http://api.test", ssrVersion: "1.2.3" };

function open(address = "#/", signedIn = false) {
  window.location.hash = address;
  if (signedIn) {
    localStorage.setItem("chevetre:signed-in", "1");
  }
  return render(<App config={config} />);
}

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("scrollTo", vi.fn());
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
    const away = { "GET /api/health": undefined, "GET /api/version": undefined };
    serve({ ...away, "GET /catalogue": undefined });
    open();

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("unknown");
    expect(await screen.findByRole("alert")).toBeVisible();
  });

  it("does not call an api healthy when it says that it is not", async () => {
    serve({ "GET /api/health": { status: "failing" } });
    open();

    await waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("unavailable"));
    expect(screen.getByTestId("api-version")).toHaveTextContent("9.9.9");
  });

  it("says that it runs in development when no server rendered the page", async () => {
    serve({});
    render(<App config={{ apiUrl: "", ssrVersion: "" }} />);

    expect(screen.getByTestId("ssr-version")).toHaveTextContent("development");
    await screen.findByText("healthy");
  });
});

describe("the catalogue", () => {
  it("shows the solutions, the two prices and what the year saves", async () => {
    const { fetchMock } = serve({});
    open();

    const list = await screen.findByRole("heading", { name: "The catalogue" });
    const section = list.closest("section")!;
    expect(within(section).getAllByRole("listitem")).toHaveLength(2);
    expect(within(section).getByText("1.10.0")).toBeVisible();
    expect(screen.getByText(/€38 less/)).toBeVisible();
    expect(screen.getByText("Example prices.")).toBeVisible();
    // A visitor who never signed in is not asked about.
    const urls = fetchMock.mock.calls.map(([url]) => url);
    expect(urls.some((url) => url.includes("/account"))).toBe(false);
  });

  it("gives the free solution without an account", async () => {
    serve({});
    open("#/solution/ubuntu-server");

    expect(await screen.findByRole("link", { name: /Download 1.0.0/ })).toHaveAttribute(
      "href",
      "http://api.test/api/chevetre/samples/ubuntu-server/1.0.0",
    );
  });

  it("does not offer to pay while the payment is closed", async () => {
    serve({ "GET /catalogue": { ...catalogue, open: { accounts: false, payment: false } } });
    open();

    expect(await screen.findByText(/The payment is not open/)).toBeVisible();
    expect(screen.queryByRole("link", { name: "Choose the year" })).toBeNull();
    window.location.hash = "#/subscribe";
    expect(await screen.findByText(/nobody can subscribe/)).toBeVisible();
    window.location.hash = "#/sign-in";
    expect(await screen.findByText(/The accounts are not open yet/)).toBeVisible();
  });

  it("gives the commands that check a package", async () => {
    serve({});
    open("#/solution/ubuntu-server");

    const commands = await screen.findByLabelText("Check version 1.0.0");
    expect(commands).toHaveTextContent('chevetre namespaces="chevetre" ssh-ed25519 AAAAkey');
    expect(commands).toHaveTextContent("-s ubuntu-server-1.0.0.zip.sig < ubuntu-server-1.0.0.zip");
  });

  it("knows the pages that do not exist", async () => {
    serve({});
    open("#/solution/ailleurs");

    expect(await screen.findByText("This page does not exist")).toBeVisible();
  });
});

describe("the sign-in", () => {
  it("sends a link, and never says whether the address has an account", async () => {
    const { sent } = serve({ "POST /links": { minutes: 15 } });
    open("#/account");

    fireEvent.change(await screen.findByLabelText("Email address"), {
      target: { value: "you@customer.example" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send me a link" }));

    expect(await screen.findByRole("heading", { name: "Check your email" })).toBeVisible();
    expect(sent("POST", "/links")).toEqual([{ email: "you@customer.example" }]);
  });

  it("only uses the link when the button is pressed, then goes where the visitor was", async () => {
    localStorage.setItem("chevetre:after", "/subscribe/month");
    const { sent } = serve({ "POST /session": { email: "a" }, "GET /account": nobody });
    open("#/sign-in/a-secret-of-an-email");

    const button = await screen.findByRole("button", { name: "Sign in" });
    expect(sent("POST", "/session")).toEqual([]);
    fireEvent.click(button);

    expect(await screen.findByLabelText(/€19 per month/)).toBeChecked();
    expect(sent("POST", "/session")).toEqual([{ secret: "a-secret-of-an-email" }]);
  });

  it("explains a link that was used", async () => {
    serve({ "POST /session": new Refusal(403, "link") });
    open("#/sign-in/a-secret-of-an-email");

    fireEvent.click(await screen.findByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("This link was already used");
  });

  it("asks to sign in again when the session is over", async () => {
    serve({ "GET /account": new Refusal(401, "signed-out") });
    open("#/account", true);

    expect(await screen.findByLabelText("Email address")).toBeVisible();
    expect(localStorage.getItem("chevetre:signed-in")).toBeNull();
  });
});

describe("the order", () => {
  it("sends what the customer saw and agreed to", async () => {
    const { sent } = serve({
      "GET /account": nobody,
      "POST /checkout": new Refusal(409, "changed"),
    });
    open("#/subscribe/year", true);

    const order = await screen.findByRole("button", {
      name: "Order with obligation to pay",
    });
    expect(screen.getByLabelText(/terms of sale/)).not.toBeChecked();
    expect(screen.getByLabelText(/as a consumer/)).not.toBeChecked();
    fireEvent.click(order);
    expect(sent("POST", "/checkout")).toEqual([]);

    fireEvent.click(screen.getByLabelText(/as a consumer/));
    fireEvent.click(screen.getByLabelText(/terms of sale/));
    fireEvent.click(order);

    expect(await screen.findByRole("alert")).toHaveTextContent("The price or the terms");
    expect(sent("POST", "/checkout")).toEqual([
      {
        period: "year",
        amount: 19000,
        terms_version: "2026-12-24",
        accepts_terms: true,
        as_business: false,
      },
    ]);
  });

  it("waits for the webhook after the payment", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const answers = [nobody, nobody, account()];
    serve({ "GET /account": () => (answers.length > 1 ? answers.shift() : answers[0]) });
    open("#/account/payment", true);

    expect(await screen.findByText(/Waiting for the confirmation/)).toBeVisible();
    for (let tries = 0; tries < 3; tries += 1) {
      await act(() => vi.advanceTimersByTimeAsync(1600));
    }

    expect(await screen.findByText("Your subscription is open")).toBeVisible();
    vi.useRealTimers();
  });
});

describe("the account", () => {
  it("shows what is new since the last download", async () => {
    const downloads = [
      {
        slug: "k3s-server",
        number: "1.9.0",
        at: "2026-12-24T10:00:00+00:00",
        via: "page" as const,
      },
    ];
    serve({ "GET /account": account({}, { downloads }) });
    open("#/account", true);

    expect(await screen.findByText("New")).toBeVisible();
    expect(screen.getByText("What changes in 1.10.0.")).toBeVisible();
    expect(screen.queryByText("What changes in 1.9.0.")).toBeNull();
  });

  it("asks for the agreement before the first paid delivery", async () => {
    let asked = false;
    const { sent } = serve({
      "GET /account": () => account({ must_ask_delivery: !asked, may_withdraw: !asked }),
      "POST /delivery": () => {
        asked = true;
        return { done: true };
      },
      "POST /downloads": { path: "/api/chevetre/downloads/x", seconds: 60 },
    });
    // jsdom has no dialog, and no download.
    HTMLDialogElement.prototype.showModal = function () {
      this.open = true;
    };
    HTMLDialogElement.prototype.close = function () {
      this.open = false;
    };
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockReturnValue();
    open("#/account", true);

    fireEvent.click(await screen.findByRole("button", { name: /Download 1.10.0/ }));
    const dialog = await screen.findByRole("dialog");
    const deliver = within(dialog).getByRole("button", { name: "Deliver now" });
    expect(deliver).toBeDisabled();
    expect(sent("POST", "/downloads")).toEqual([]);

    fireEvent.click(within(dialog).getByRole("checkbox"));
    fireEvent.click(deliver);

    await waitFor(() => expect(click).toHaveBeenCalled());
    expect(sent("POST", "/delivery")).toHaveLength(1);
    expect(sent("POST", "/downloads")).toEqual([{ slug: "k3s-server", number: "1.10.0" }]);
    click.mockRestore();
  });

  it.each([
    ["ended", "Subscription ended", "Subscribe to download it"],
    ["blocked", "Subscription suspended", "Subscribe to download it"],
  ] as const)("does not offer the paid files when it is %s", async (state, title, link) => {
    serve({ "GET /account": account({ state, opens: false }) });
    open("#/account", true);

    expect(await screen.findByRole("heading", { name: title })).toBeVisible();
    expect(screen.getByRole("link", { name: link })).toBeVisible();
    expect(screen.queryByRole("button", { name: /Download 1.10.0/ })).toBeNull();
  });

  it("shows a token once", async () => {
    serve({ "GET /account": account(), "POST /tokens": { id: "1", token: "chv_secret" } });
    open("#/account", true);

    fireEvent.change(await screen.findByLabelText("Name of the token"), {
      target: { value: "ci" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create a token" }));

    expect(await screen.findByLabelText("Your token")).toHaveTextContent("chv_secret");
  });
});

describe("leaving", () => {
  it("cancels with one button, and says until when it is open", async () => {
    const { sent } = serve({
      "GET /account": account(),
      "POST /cancellation": { ends_at: "2027-01-24T10:00:00+00:00" },
    });
    open("#/cancel", true);

    fireEvent.click(await screen.findByRole("button", { name: "Notify the cancellation" }));

    expect(await screen.findByText(/It ends on 24 January 2027/)).toBeVisible();
    expect(sent("POST", "/cancellation")).toHaveLength(1);
  });

  it("can be reached by who is not signed in", async () => {
    serve({ "POST /links": { minutes: 15 } });
    open("#/cancel");

    fireEvent.change(await screen.findByLabelText("Email address"), {
      target: { value: "you@customer.example" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send me a link" }));

    await screen.findByRole("heading", { name: "Check your email" });
    expect(localStorage.getItem("chevetre:after")).toBe("/cancel");
  });

  it("withdraws while it is possible, and says why it is not", async () => {
    serve({ "GET /account": account({ may_withdraw: true }), "POST /withdrawal": { ok: true } });
    const first = open("#/withdraw", true);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm withdrawal" }));
    expect(await screen.findByText("Your withdrawal is recorded")).toBeVisible();
    first.unmount();

    serve({ "GET /account": account() });
    open("#/withdraw", true);
    expect(await screen.findByText(/It is too late to withdraw/)).toBeVisible();
  });
});

describe("the documentation", () => {
  it("is read on the page, with its other pages", async () => {
    const doc = { title: "Installation", text: "# Installation\n\nRead [this](settings.md)." };
    serve({ "GET /docs/ubuntu-server/1.0.0/installation": doc });
    open("#/solution/ubuntu-server/1.0.0/installation");

    expect(await screen.findByRole("link", { name: "this" })).toHaveAttribute(
      "href",
      "#/solution/ubuntu-server/1.0.0/settings",
    );
    expect(screen.getAllByRole("heading", { name: "Installation" })).toHaveLength(1);
  });

  it("says how to open it when it is for the subscribers", async () => {
    serve({ "GET /docs/k3s-server/1.10.0/installation": new Refusal(401, "signed-out") });
    open("#/solution/k3s-server/1.10.0/installation");

    expect(await screen.findByText(/for subscribers/)).toBeVisible();
  });
});

it("marks what the owner must write in the legal pages", async () => {
  serve({});
  open("#/legal");

  expect((await screen.findAllByText(/TO COMPLETE/)).length).toBeGreaterThan(3);
});
