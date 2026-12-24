// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { ReactNode } from "react";

import type { Offer } from "../api";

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

function Terms({ offer }: { offer: Offer }) {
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
        <li>When the credits of the month are used up, the requests are refused.</li>
        <li>A model may leave the catalogue. The page of each one shows its licence.</li>
        <li>Without a payment, the keys are refused, and nothing is charged for the requests.</li>
        <li>
          It is possible to withdraw for 14 days, as long as the service was not asked to start.
        </li>
        <li>A payment that is refunded or disputed closes the access.</li>
        <li>No time of answer and no availability is promised.</li>
      </ul>
      <h2>The terms</h2>
      <p>
        <Todo>
          text read by a lawyer: subject, price and taxes, rights on what is made, the conditions
          that some licences pass on to the customer, legal guarantees, liability, withdrawal form,
          mediator, applicable law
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

function Privacy({ offer }: { offer: Offer }) {
  return (
    <>
      <h1>Your data</h1>
      <h2>What you send, and what is made</h2>
      <ul>
        <li>They are not kept after the answer, and nothing of them is written in the logs.</li>
        <li>
          Texts, sounds and pictures are treated alike. Only the pictures of a job are kept until{" "}
          {offer.keep_minutes} minutes after its end, or until you delete it.
        </li>
        <li>
          The position, the date, the camera and the other metadata of a picture are removed before
          it is sent to a model.
        </li>
        <li>They train no model.</li>
      </ul>
      <h2>Where they are computed</h2>
      <p>
        In private machines at Hugging Face, which is an American company. The connection is
        encrypted, but the machine that computes sees the text, the sound or the picture. Where
        these machines are: <Todo>region, as Hugging Face answers</Todo>. Do not send health data,
        nor secrets.
      </p>
      <h2>What the site keeps</h2>
      <ul>
        <li>Your email address, the dates of your account and your orders.</li>
        <li>The state of your subscription, as Stripe gives it.</li>
        <li>Your keys, as fingerprints that cannot be turned back into keys.</li>
        <li>
          For each request that the rules refuse: its date and the reason, never what it said. For a
          year.
        </li>
        <li>The reports and the wishes that you send, for a year.</li>
        <li>
          For each request: the date, the key, the model, the credits, the number of tokens and the
          time that it took. For 400 days.
        </li>
      </ul>
      <p>
        No password, no bank card, no tracking and no advertising. A single cookie, the one that
        keeps you signed in, lasts 30 days. You can download this data and delete your account
        yourself, from <a href="#/account">your account</a>.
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

function Uses() {
  return (
    <>
      <h1>What is allowed</h1>
      <h2>Never, with any model</h2>
      <ul>
        <li>Nothing sexual that involves a minor, in a text, a voice or a picture.</li>
        <li>No sexual content.</li>
        <li>
          No picture of a person: none is drawn, and a picture where one is seen is not changed.
        </li>
        <li>No voice that pretends to be somebody. The voices cannot be copied nor added.</li>
        <li>Nothing illegal, no spam, no malware, no harassment, no way to harm somebody.</li>
      </ul>
      <h2>What the site checks</h2>
      <p>
        A program looks for forbidden words in the requests and in the answers of the chats, and for
        nudity and people in the pictures that are made or changed. It makes mistakes on both sides,
        and mostly knows English and French. A request that it refuses costs nothing. After five
        refusals for sexual content in a day, the account is suspended until a person looks at it.
      </p>
      <h2>What you must do</h2>
      <ul>
        <li>Only send what you have the right to use.</li>
        <li>
          Say that a text, a voice or a picture was made by a machine where people could believe
          otherwise. The files carry a mark that programs read: leave it.
        </li>
        <li>Respect the licence of the model that you call. Its page shows it.</li>
        <li>Check what a model writes before a decision about somebody: it is often wrong.</li>
        <li>Do not use a retouched photograph to hide a fault of what you sell or rent.</li>
      </ul>
      <p>
        <a className="button" href="#/report">
          Report an abuse
        </a>
      </p>
      <p>
        How long an answer takes: <Todo>delay</Todo>
      </p>
      <p>
        <Todo>text read by a lawyer: consequences, appeal, applicable law</Todo>
      </p>
    </>
  );
}

export function Legal({ page, offer }: { page: string; offer: Offer }) {
  return (
    <section className="narrow">
      {page === "terms" ? (
        <Terms offer={offer} />
      ) : page === "privacy" ? (
        <Privacy offer={offer} />
      ) : page === "uses" ? (
        <Uses />
      ) : (
        <Notices />
      )}
    </section>
  );
}
