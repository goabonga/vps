// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useEffect, useState } from "react";

import type { Account, Api, Catalogue, Solution, Token } from "../api";
import { day, newer, perPeriod } from "../format";
import { Markdown } from "../markdown";
import { go } from "../route";
import { useAction } from "../action";
import { Command, Dialog, Notice } from "../ui";
import { Download } from "./Delivery";

type Refresh = () => Promise<void>;

function stateOf({ subscription }: Account): { title: string; text: string } {
  const until = subscription.until ? day(subscription.until) : "";
  switch (subscription.state) {
    case "active":
      return {
        title: "Subscription open",
        text: `It renews every ${subscription.period}, next on ${until}.`,
      };
    case "ending":
      return { title: "Subscription cancelled", text: `Everything stays open until ${until}.` };
    case "unpaid":
      return subscription.opens
        ? {
            title: "Payment needed",
            text: `Your last payment failed. Your solutions stay open until ${until}.`,
          }
        : {
            title: "Subscription suspended",
            text: "Your last payment failed. Pay it to open your solutions again.",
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
      return {
        title: "Subscription ended",
        text: "You keep your files and the right to use them. The new versions need a subscription.",
      };
    default:
      return { title: "No subscription yet", text: "The free solution is open to you." };
  }
}

function SubscriptionPart({
  api,
  account,
  catalogue,
  leave,
}: {
  api: Api;
  account: Account;
  catalogue: Catalogue;
  leave: (url: string) => void;
}) {
  const { busy, run, failure } = useAction();
  const { subscription } = account;
  const { title, text } = stateOf(account);
  const runs = ["active", "ending", "unpaid", "blocked"].includes(subscription.state);
  const portal = () => run(async () => leave((await api.post<{ url: string }>("/portal")).url));
  return (
    <section aria-labelledby="subscription" className={`state ${subscription.state}`}>
      <h2 id="subscription">{title}</h2>
      <p>{text}</p>
      <p className="actions">
        {!runs && catalogue.open.payment && (
          <a className="button" href="#/subscribe">
            Subscribe, from {perPeriod(catalogue.offer, "month")}
          </a>
        )}
        {subscription.state !== "none" && (
          <button type="button" className="quiet" disabled={busy} onClick={portal}>
            Card, invoices, month or year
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

function SolutionPart({
  api,
  account,
  catalogue,
  solution,
  refresh,
}: {
  api: Api;
  account: Account;
  catalogue: Catalogue;
  solution: Solution;
  refresh: Refresh;
}) {
  const { have, versions } = newer(solution, account.downloads);
  const last = solution.versions[0];
  return (
    <li>
      <div>
        <h3>
          <a href={`#/solution/${solution.slug}`}>{solution.title}</a>
        </h3>
        {!have && <p>Version {last.number}, not downloaded yet.</p>}
        {have && !versions.length && <p>You have the last version, {have}.</p>}
        {have && versions.length > 0 && (
          <>
            <p>
              <strong className="tag">New</strong> You have {have}. Since then:
            </p>
            {versions.map((version) => (
              <div key={version.number} className="new">
                <h4>
                  {version.number} <small>{day(version.published_at)}</small>
                </h4>
                <Markdown text={version.changelog} />
              </div>
            ))}
          </>
        )}
      </div>
      <div className="get">
        <Download
          api={api}
          catalogue={catalogue}
          solution={solution}
          account={account}
          refresh={refresh}
        />
        <a href={`#/solution/${solution.slug}/${last.number}/${last.docs[0]?.slug}`}>
          Documentation
        </a>
      </div>
    </li>
  );
}

function TokenLine({ api, token, refresh }: { api: Api; token: Token; refresh: Refresh }) {
  const { busy, run, failure } = useAction();
  const revoke = () =>
    run(async () => {
      await api.delete(`/tokens/${token.id}`);
      await refresh();
    });
  return (
    <li>
      <span>
        <strong>{token.name}</strong>,{" "}
        {token.used_on ? `used on ${day(token.used_on)}` : "never used"}, expires on{" "}
        {day(token.expires_at)}
      </span>
      <button type="button" className="quiet" disabled={busy} onClick={revoke}>
        Revoke<span className="unseen"> {token.name}</span>
      </button>
      {failure}
    </li>
  );
}

function Tokens({
  api,
  account,
  catalogue,
  refresh,
}: {
  api: Api;
  account: Account;
  catalogue: Catalogue;
  refresh: Refresh;
}) {
  const [name, setName] = useState("");
  const [secret, setSecret] = useState("");
  const { busy, run, failure } = useAction();
  const slug = (catalogue.solutions.find((one) => !one.free) ?? catalogue.solutions[0])?.slug;
  const origin = api.url || window.location.origin;

  function create(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const { token } = await api.post<{ token: string }>("/tokens", { name });
      setSecret(token);
      setName("");
      await refresh();
    });
  }

  return (
    <section aria-labelledby="tokens">
      <h2 id="tokens">Tokens for your scripts</h2>
      <p>
        A token downloads the new versions from a script or a pipeline. It opens nothing else of
        your account.
      </p>
      {account.tokens.length > 0 && (
        <ul className="tokens">
          {account.tokens.map((token) => (
            <TokenLine key={token.id} api={api} token={token} refresh={refresh} />
          ))}
        </ul>
      )}
      {secret && (
        <Notice>
          <p>Copy this token now: it will not be shown again.</p>
          <Command text={secret} label="Your token" />
          <p>This command downloads the last version, when it is newer than 1.0.0:</p>
          <Command
            text={`curl --fail --remote-header-name --remote-name --header "Authorization: Bearer $CHEVETRE_TOKEN" "${origin}/api/chevetre/updates/${slug}/file?have=1.0.0"`}
            label="Download from a script"
          />
        </Notice>
      )}
      <form onSubmit={create} className="inline">
        <label>
          Name of the token
          <input
            required
            maxLength={60}
            placeholder="ci-production"
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        <button className="quiet" disabled={busy}>
          Create a token
        </button>
      </form>
      {failure}
    </section>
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
      await api.delete("/account", { email });
      onSignedOut();
      go("/");
    });
  }
  return (
    <Dialog title="Delete your account" onClose={onClose}>
      <p>
        Your address, your downloads and your tokens are deleted at once, and a running subscription
        stops without a refund. The invoices stay at Stripe, because the law requires keeping them.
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
  catalogue,
  account,
  refresh,
  onSignedOut,
  leave = (url) => window.location.assign(url),
}: {
  api: Api;
  catalogue: Catalogue;
  account: Account;
  refresh: Refresh;
  onSignedOut: () => void;
  leave?: (url: string) => void;
}) {
  const [leaving, setLeaving] = useState(false);
  const { busy, run, failure } = useAction();
  const signOut = (everywhere: boolean) =>
    run(async () => {
      await api.delete(`/session?everywhere=${everywhere}`);
      onSignedOut();
      go("/");
    });
  return (
    <>
      <header className="page">
        <h1>Your account</h1>
        <p>{account.email}</p>
      </header>
      <SubscriptionPart api={api} account={account} catalogue={catalogue} leave={leave} />
      <section aria-labelledby="mine">
        <h2 id="mine">Your solutions</h2>
        <ul className="mine">
          {catalogue.solutions.map((solution) => (
            <SolutionPart
              key={solution.slug}
              api={api}
              account={account}
              catalogue={catalogue}
              solution={solution}
              refresh={refresh}
            />
          ))}
        </ul>
      </section>
      {account.downloads.length > 0 && (
        <section>
          <details>
            <summary>Your downloads ({account.downloads.length})</summary>
            <ul>
              {account.downloads.map((one) => (
                <li key={one.at}>
                  {day(one.at)}: {one.slug} {one.number}
                  {one.via === "token" && ", by a token"}
                </li>
              ))}
            </ul>
          </details>
        </section>
      )}
      <Tokens api={api} account={account} catalogue={catalogue} refresh={refresh} />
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
            See your solutions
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
