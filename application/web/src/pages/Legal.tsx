// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { ReactNode } from "react";

import type { Catalogue } from "../api";

/** What only the owner can write. It is made to be seen. */
function Todo({ children }: { children: ReactNode }) {
  return <mark>[TO COMPLETE: {children}]</mark>;
}

export function Contact() {
  return (
    <section className="narrow">
      <h2>No access to your email address?</h2>
      <p>
        Write to us: <Todo>postal address and email address of the seller</Todo>
      </p>
    </section>
  );
}

function Terms({ catalogue }: { catalogue: Catalogue }) {
  const { offer } = catalogue;
  return (
    <>
      <h1>Terms of sale</h1>
      <p>Version {offer.terms_version || <Todo>date of the version</Todo>}</p>
      <h2>What the site does</h2>
      <p>
        These points say how the subscription really works. They do not replace the terms of sale.
      </p>
      <ul>
        <li>The subscription renews by itself, and can be cancelled online at any time.</li>
        <li>A cancellation takes effect at the end of the period that is paid.</li>
        <li>
          A payment that fails leaves the access open for {offer.grace_days} days, then closes it
          until it is paid.
        </li>
        <li>
          A former subscriber keeps the files and the right to use them, but no longer has the
          downloads, the new versions or the documentation online.
        </li>
        <li>
          It is possible to withdraw for 14 days, as long as the delivery of a paid solution was not
          asked for.
        </li>
        <li>A payment that is refunded or disputed closes the access.</li>
      </ul>
      <h2>The terms</h2>
      <p>
        <Todo>
          text read by a lawyer: subject, price and taxes, right to use the files, legal guarantees,
          liability, withdrawal form, mediator, applicable law
        </Todo>
      </p>
    </>
  );
}

function Notices() {
  return (
    <>
      <h1>Legal notice</h1>
      <p>
        Publisher: <Todo>name, legal form, address, registration, VAT number</Todo>
      </p>
      <p>
        Contact: <Todo>email address and telephone</Todo>
      </p>
      <p>
        Person responsible for the publication: <Todo>name</Todo>
      </p>
      <p>
        Host: <Todo>name, address and telephone</Todo>
      </p>
      <p>
        Consumer mediator: <Todo>name and site</Todo>
      </p>
    </>
  );
}

function Privacy() {
  return (
    <>
      <h1>Your data</h1>
      <h2>What the site keeps</h2>
      <ul>
        <li>
          Your email address, the date when the account was created and the one of the last visit.
        </li>
        <li>
          Your orders: period, price, version of the terms that you accepted, dates of your
          requests.
        </li>
        <li>The state of your subscription, as Stripe gives it.</li>
        <li>Your downloads, to show you what is new, and your tokens.</li>
      </ul>
      <p>
        No password, no bank card, no tracking and no advertising. A single cookie, the one that
        keeps you signed in, lasts 30 days.
      </p>
      <h2>How long</h2>
      <p>
        You can download this data and delete your account yourself, from{" "}
        <a href="#/account">your account</a>. An account that never ordered anything is deleted
        after two years without a visit.
      </p>
      <h2>Who else</h2>
      <p>
        Stripe receives your email address and handles the payment. The other processors:{" "}
        <Todo>host, email service, countries</Todo>
      </p>
      <p>
        Data controller, legal bases and complaints: <Todo>text to be written by the seller</Todo>
      </p>
    </>
  );
}

export function Legal({ page, catalogue }: { page: string; catalogue: Catalogue }) {
  return (
    <section className="narrow">
      {page === "terms" ? (
        <Terms catalogue={catalogue} />
      ) : page === "privacy" ? (
        <Privacy />
      ) : (
        <Notices />
      )}
    </section>
  );
}
