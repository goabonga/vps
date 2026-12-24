// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Api, Catalogue, Solution } from "../api";
import { Drawing } from "../Drawing";
import { day, money, perPeriod, saving, size } from "../format";

function Line({ solution, api }: { solution: Solution; api: Api }) {
  const last = solution.versions[0];
  return (
    <li className="solution">
      <div>
        <h3>
          <a href={`#/solution/${solution.slug}`}>{solution.title}</a>
        </h3>
        <p>{solution.summary}</p>
      </div>
      <dl>
        <div>
          <dt>Version</dt>
          <dd>{last.number}</dd>
        </div>
        <div>
          <dt>Published on</dt>
          <dd>{day(last.published_at)}</dd>
        </div>
        <div>
          <dt>Access</dt>
          <dd>{solution.free ? <strong className="tag">Free</strong> : "Subscription"}</dd>
        </div>
      </dl>
      {solution.free && (
        <a className="button quiet" href={api.sampleUrl(solution.slug, last.number)}>
          Download the zip ({size(last.size)})
        </a>
      )}
    </li>
  );
}

export function Prices({ catalogue }: { catalogue: Catalogue }) {
  const { offer, open } = catalogue;
  return (
    <section aria-labelledby="prices" className="prices">
      <div>
        <h2 id="prices">One subscription, every solution</h2>
        <p>
          Every solution, every new version, all the documentation. You cancel online, and keep what
          you downloaded.
        </p>
        {offer.note && <p className="note">{offer.note}</p>}
        {!open.payment && (
          <p className="note">
            The payment is not open. The free solution can be downloaded without an account.
          </p>
        )}
      </div>
      <ul className="offers">
        <li>
          <h3>By the month</h3>
          <p className="price">{money(offer.month, offer.currency)}</p>
          <p>every month, with no commitment beyond the month you paid</p>
          {open.payment && <a href="#/subscribe/month">Choose the month</a>}
        </li>
        <li className="best">
          <h3>By the year</h3>
          <p className="price">{money(offer.year, offer.currency)}</p>
          <p>
            that is {money(Math.round(offer.year / 12), offer.currency)} per month:{" "}
            <strong>{money(saving(offer), offer.currency)} less</strong> than twelve months
          </p>
          {open.payment && (
            <a className="button" href="#/subscribe/year">
              Choose the year
            </a>
          )}
        </li>
      </ul>
    </section>
  );
}

export function Home({ catalogue, api }: { catalogue: Catalogue; api: Api }) {
  const { solutions, offer } = catalogue;
  const sample = solutions.find((solution) => solution.free);
  return (
    <>
      <section className="hero">
        <div>
          <h1>Your infrastructure, already cast.</h1>
          <p className="lead">
            Solutions ready to run on your servers: a zip file, its documentation, and a new version
            when something changes.
          </p>
          <p className="actions">
            {sample && (
              <a className="button" href={`#/solution/${sample.slug}`}>
                Open the free solution
              </a>
            )}
            <a href="#/subscribe">The whole catalogue for {perPeriod(offer, "month")}</a>
          </p>
        </div>
        <Drawing solutions={solutions} />
      </section>

      <section aria-labelledby="catalogue">
        <h2 id="catalogue">The catalogue</h2>
        {solutions.length ? (
          <ul className="solutions">
            {solutions.map((solution) => (
              <Line key={solution.slug} solution={solution} api={api} />
            ))}
          </ul>
        ) : (
          <p>No solution is published yet.</p>
        )}
      </section>

      <Prices catalogue={catalogue} />

      <section aria-labelledby="how" className="how">
        <h2 id="how">What you receive</h2>
        <dl>
          <div>
            <dt>Files that are yours</dt>
            <dd>
              Nothing depends on our servers, and nothing stops with the subscription. You read the
              code, change it and keep it.
            </dd>
          </div>
          <div>
            <dt>Versions that explain themselves</dt>
            <dd>
              Each version says what it changes and how to move to it. Your account shows what is
              new since your last download.
            </dd>
          </div>
          <div>
            <dt>A signature to check</dt>
            <dd>
              Each zip is signed. OpenSSH is enough to know that it comes from us and that nobody
              changed it.
            </dd>
          </div>
        </dl>
      </section>
    </>
  );
}
