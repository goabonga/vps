// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useCallback, useEffect, useState } from "react";

import type { Account, Api, Asked, Consumption, Key, Offer } from "../api";
import { explain } from "../api";
import { credits, day, moment, seconds } from "../format";
import { go } from "../route";
import { useAction } from "../action";
import { Command, Dialog, Notice } from "../ui";
import { Begin } from "./Begin";

type Refresh = () => Promise<void>;

function stateOf({ subscription }: Account, offer: Offer): { title: string; text: string } {
  const until = subscription.until ? day(subscription.until) : "";
  const plan = offer.plans.find((one) => one.name === subscription.plan)?.title ?? "Subscription";
  switch (subscription.state) {
    case "active":
      return { title: plan, text: `It renews every ${subscription.period}, next on ${until}.` };
    case "ending":
      return { title: `${plan}, cancelled`, text: `Everything stays open until ${until}.` };
    case "unpaid":
      return {
        title: "Payment needed",
        text: "Your last payment failed. Your keys are refused until it is paid.",
      };
    case "blocked":
      return {
        title: "Subscription suspended",
        text: "The payment was refunded or disputed. Write to us if this is a mistake.",
      };
    case "withdrawn":
      return {
        title: "Withdrawal recorded",
        text: "The contract has ended. The refund goes to the means of payment that you used.",
      };
    case "ended":
      return { title: "Subscription ended", text: "Your keys are refused." };
    default:
      return { title: "No subscription yet", text: "Your keys need one to work." };
  }
}

function SubscriptionPart({
  api,
  account,
  offer,
  leave,
}: {
  api: Api;
  account: Account;
  offer: Offer;
  leave: (url: string) => void;
}) {
  const { busy, run, failure } = useAction();
  const { subscription } = account;
  const { title, text } = stateOf(account, offer);
  const runs = ["active", "ending", "unpaid", "blocked"].includes(subscription.state);
  const portal = () =>
    run(async () => leave((await api.post<{ url: string }>("/chevetre/portal")).url));
  return (
    <section aria-labelledby="subscription" className={`state ${subscription.state}`}>
      <h2 id="subscription">{title}</h2>
      <p>{text}</p>
      <p className="actions">
        {!runs && offer.open.payment && (
          <a className="button" href="#/subscribe">
            See the plans
          </a>
        )}
        {subscription.state !== "none" && (
          <button type="button" className="quiet" disabled={busy} onClick={portal}>
            Card, invoices, change of plan
          </button>
        )}
        {["active", "unpaid"].includes(subscription.state) && (
          <a href="#/cancel">Cancel your contract</a>
        )}
        {subscription.may_withdraw && <a href="#/withdraw">Withdraw from contract here</a>}
      </p>
      {failure}
    </section>
  );
}

function KeyLine({ api, line, refresh }: { api: Api; line: Key; refresh: Refresh }) {
  const { busy, run, failure } = useAction();
  const revoke = () =>
    run(async () => {
      await api.delete(`/inference/keys/${line.id}`);
      await refresh();
    });
  return (
    <li>
      <span>
        <strong>{line.name}</strong>, ends with <code>{line.hint}</code>. {credits(line.used)}{" "}
        {line.monthly_limit === null ? "" : `of ${line.monthly_limit} `}
        credits this month, {line.used_on ? `last used on ${day(line.used_on)}` : "never used"}
      </span>
      {line.revoked ? (
        <span className="note">Revoked</span>
      ) : (
        <button type="button" className="quiet" disabled={busy} onClick={revoke}>
          Revoke<span className="unseen"> {line.name}</span>
        </button>
      )}
      {failure}
    </li>
  );
}

function Keys({ api, keys, refresh }: { api: Api; keys: Key[]; refresh: Refresh }) {
  const [name, setName] = useState("");
  const [limit, setLimit] = useState("");
  const [secret, setSecret] = useState("");
  const { busy, run, failure } = useAction();

  function create(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const wanted = { name, monthly_limit: limit ? Number(limit) : null };
      setSecret((await api.post<{ secret: string }>("/inference/keys", wanted)).secret);
      setName("");
      setLimit("");
      await refresh();
    });
  }

  return (
    <section aria-labelledby="keys">
      <h2 id="keys">Your keys</h2>
      <p>
        One for each program, so that you can revoke it alone. <a href="#/docs">How to use them</a>
      </p>
      {keys.length > 0 && (
        <ul className="keys">
          {keys.map((line) => (
            <KeyLine key={line.id} api={api} line={line} refresh={refresh} />
          ))}
        </ul>
      )}
      {secret && (
        <Notice>
          <p>Copy this key now: it will not be shown again.</p>
          <Command text={secret} label="Your key" />
        </Notice>
      )}
      <form onSubmit={create} className="inline">
        <label>
          Name of the key
          <input
            required
            maxLength={60}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        <label>
          Credits a month at most (optional)
          <input
            type="number"
            min={1}
            max={10_000_000}
            value={limit}
            onChange={(event) => setLimit(event.target.value)}
          />
        </label>
        <button className="quiet" disabled={busy}>
          Create a key
        </button>
      </form>
      {failure}
    </section>
  );
}

function Month({ month, closed }: Pick<Consumption, "month" | "closed">) {
  if (!month) {
    return <p>{closed?.code === "not_begun" ? "The service has not started." : "No credits."}</p>;
  }
  return (
    <>
      <p>
        <strong>
          {credits(month.used)} of {credits(month.limit)} credits
        </strong>{" "}
        used. They are renewed on {day(month.ends_at)}.
      </p>
      <meter
        min={0}
        max={month.limit}
        value={month.used}
        high={month.limit * 0.8}
        aria-label="Credits used"
      />
    </>
  );
}

const STATES = { reserved: "Running", done: "Done", cut: "Stopped by you", failed: "Failed" };

function History({ api }: { api: Api }) {
  const [page, setPage] = useState(0);
  const [found, setFound] = useState<{ requests: Asked[]; more: boolean }>();
  const { busy, run, failure } = useAction();
  const show = (number: number) =>
    run(async () => {
      setFound(await api.get(`/inference/history?page=${number}`));
      setPage(number);
    });
  return (
    <>
      {!found && (
        <button type="button" className="quiet" disabled={busy} onClick={() => show(0)}>
          Show each request
        </button>
      )}
      {failure}
      {found && (
        <>
          <div className="scroll" tabIndex={0} role="region" aria-label="Your requests">
            <table>
              <thead>
                <tr>
                  <th scope="col">When</th>
                  <th scope="col">Key</th>
                  <th scope="col">Model</th>
                  <th scope="col">Result</th>
                  <th scope="col">Credits</th>
                  <th scope="col">Waited</th>
                  <th scope="col">Work</th>
                </tr>
              </thead>
              <tbody>
                {found.requests.map((one) => (
                  <tr key={one.at + one.model}>
                    <td>{moment(one.at)}</td>
                    <td>{one.key ?? "This page"}</td>
                    <td>{one.model}</td>
                    <td>
                      {STATES[one.state]}
                      {one.error && ` (${one.error})`}
                    </td>
                    <td>{credits(one.credits)}</td>
                    <td>{seconds(one.waited_ms)}</td>
                    <td>{seconds(one.took_ms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="actions">
            {page > 0 && (
              <button
                type="button"
                className="quiet"
                disabled={busy}
                onClick={() => show(page - 1)}
              >
                Newer
              </button>
            )}
            {found.more && (
              <button
                type="button"
                className="quiet"
                disabled={busy}
                onClick={() => show(page + 1)}
              >
                Older
              </button>
            )}
          </p>
        </>
      )}
    </>
  );
}

function Farewell({
  api,
  account,
  onClose,
  onSignedOut,
}: {
  api: Api;
  account: Account;
  onClose: () => void;
  onSignedOut: () => void;
}) {
  const [email, setEmail] = useState("");
  const { busy, run, failure } = useAction();
  function submit(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      await api.delete("/chevetre/account", { email });
      onSignedOut();
      go("/");
    });
  }
  return (
    <Dialog title="Delete your account" onClose={onClose}>
      <p>
        Your address, your keys, your jobs and your history are deleted at once, and a running
        subscription stops without a refund. The invoices stay at Stripe, because the law requires
        keeping them.
      </p>
      <form onSubmit={submit}>
        <label>
          To confirm, write {account.email}
          <input
            type="email"
            autoComplete="off"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </label>
        {failure}
        <p className="actions">
          <button className="danger" disabled={busy}>
            Delete my account
          </button>
          <button type="button" className="quiet" onClick={onClose}>
            Keep it
          </button>
        </p>
      </form>
    </Dialog>
  );
}

export function AccountPage({
  api,
  offer,
  account,
  refresh,
  onSignedOut,
  leave = (url) => window.location.assign(url),
}: {
  api: Api;
  offer: Offer;
  account: Account;
  refresh: Refresh;
  onSignedOut: () => void;
  leave?: (url: string) => void;
}) {
  const [consumption, setConsumption] = useState<Consumption>();
  const [error, setError] = useState("");
  const [leaving, setLeaving] = useState(false);
  const { busy, run, failure } = useAction();
  const read = useCallback(async () => {
    try {
      setConsumption(await api.get<Consumption>("/inference/consumption"));
    } catch (problem) {
      setError(explain(problem));
    }
  }, [api]);
  useEffect(() => {
    void Promise.resolve().then(read);
  }, [read]);

  const signOut = (everywhere: boolean) =>
    run(async () => {
      await api.delete(`/chevetre/session?everywhere=${everywhere}`);
      onSignedOut();
      go("/");
    });
  const begun = async () => {
    await refresh();
    await read();
  };
  return (
    <>
      <header className="page">
        <h1>Your account</h1>
        <p>{account.email}</p>
      </header>
      <SubscriptionPart api={api} account={account} offer={offer} leave={leave} />
      {account.subscription.must_ask_delivery && <Begin api={api} refresh={begun} />}
      {error && <Notice kind="error">{error}</Notice>}
      {consumption && (
        <>
          <section aria-labelledby="consumption">
            <h2 id="consumption">This month</h2>
            <Month {...consumption} />
            {consumption.days.length > 0 && (
              <div className="scroll" tabIndex={0} role="region" aria-label="The last 31 days">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Day</th>
                      <th scope="col">Model</th>
                      <th scope="col">Requests</th>
                      <th scope="col">Failed</th>
                      <th scope="col">Credits</th>
                    </tr>
                  </thead>
                  <tbody>
                    {consumption.days.map((one) => (
                      <tr key={one.day + one.model}>
                        <td>{day(one.day)}</td>
                        <td>{one.model}</td>
                        <td>{one.requests}</td>
                        <td>{one.failed}</td>
                        <td>{credits(one.credits)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <History api={api} />
          </section>
          <Keys api={api} keys={consumption.keys} refresh={read} />
        </>
      )}
      <section aria-labelledby="data">
        <h2 id="data">Your data</h2>
        <p className="actions">
          <a href={`${api.url}/api/chevetre/account/export`}>Download my data</a>
          <button type="button" className="link" disabled={busy} onClick={() => signOut(false)}>
            Sign out
          </button>
          <button type="button" className="link" disabled={busy} onClick={() => signOut(true)}>
            Sign out everywhere
          </button>
          <button type="button" className="link danger" onClick={() => setLeaving(true)}>
            Delete my account
          </button>
        </p>
        {failure}
      </section>
      {leaving && (
        <Farewell
          api={api}
          account={account}
          onClose={() => setLeaving(false)}
          onSignedOut={onSignedOut}
        />
      )}
    </>
  );
}

const TRIES = 20;

/** The return from the page of Stripe. Only its webhook opens the subscription: it is waited for. */
export function Paid({
  account,
  refresh,
  every = 1500,
}: {
  account: Account;
  refresh: Refresh;
  every?: number;
}) {
  const [tries, setTries] = useState(0);
  const { opens } = account.subscription;
  useEffect(() => {
    if (opens || tries >= TRIES) {
      return;
    }
    const timer = window.setTimeout(() => {
      void refresh().finally(() => setTries(tries + 1));
    }, every);
    return () => window.clearTimeout(timer);
  }, [opens, tries, refresh, every]);

  return (
    <section className="narrow" role="status">
      {opens ? (
        <>
          <h1>Your subscription is open</h1>
          <p>The confirmation of your contract is on its way by email.</p>
          <a className="button" href="#/account">
            Start the service
          </a>
        </>
      ) : tries < TRIES ? (
        <>
          <h1>Waiting for the confirmation of the payment</h1>
          <p>It takes a few seconds. This page updates by itself.</p>
        </>
      ) : (
        <>
          <h1>The confirmation is late</h1>
          <p>
            Do not pay a second time. Some means of payment need more time: the subscription will
            open by itself, and you will receive an email.
          </p>
          <a href="#/account">See your account</a>
        </>
      )}
    </section>
  );
}
