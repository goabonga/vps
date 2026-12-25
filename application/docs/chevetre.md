# Chevêtre

A *chevêtre* is the beam on top of the piers of a bridge: it carries the deck.

A customer subscribes, by the month, or by the year for less. The account then gives infrastructure
solutions as zip files, each new version of them, and their documentation. One solution is free and
needs no account: [`ubuntu-server`](../solutions/ubuntu-server/).

This is a proposal. It is not deployed. In the chart, the accounts, the payment and the emails are
off.

## What is already free

**This repository is public, under the MIT licence.** Its roles, its charts and its pipelines can be
copied, used and sold by anybody, today, for nothing. The owner may sell them too: every commit is
by the same author. But a customer who finds the repository will not pay for a zip of it.

What somebody could pay for is what the repository does not give:

- versions that were **tested on a new server before they are published**, and that say what they
  change and how to move from the former one;
- documentation made for somebody who did not write the code;
- a choice already made: one way to do things, not forty options;
- somebody who answers.

All of this is work that comes back every month. The software here only delivers it. **None of the
paid solutions exists**: the two that the trial shows are invented and empty.

Because of this, the paid content can never be committed here. A test refuses a solution of
`solutions/` that is not free, and the packages live in a directory outside of the repository.

## The problem, and for whom

- A freelancer or a small agency that installs the same server for each client, from notes.
- A developer who must run a product alone, and is not a system administrator.

They can write it, or ask an assistant to write it. What costs them is to keep it working: a new
Ubuntu, a new k3s, a module that changes. That they would pay for this is a **guess: nobody was
interviewed**.

## What exists

Prices were read in December 2026.

| Product | Price | Compared with Chevêtre |
| --- | --- | --- |
| [Gruntwork](https://gruntwork.io/pricing) | no public price, "contact us" | **the closest idea**: a library of infrastructure code, kept up to date, by subscription. For companies on AWS |
| [Cloud Posse](https://cloudposse.com) | made to measure | an architecture on AWS, with support |
| [Makerkit](https://makerkit.dev/pricing) | $349 or $649 once, updates for life | the same sale (a private archive and its updates), for the code of web applications |
| ShipFast | about $199 once (*read in other pages only*) | the same |
| Ansible Lockdown | free, and [a subscription for companies](https://www.dlt.com/sites/default/files/resource-attachments/2020-01/MPG-Datasheet-Lockdown-Enterprise-Value.pdf) without a public price | hardening roles, close to the free solution |
| [ansible-hardening](https://docs.openstack.org/ansible-hardening/) of OpenStack | free | the same |
| Ansible Galaxy, Artifact Hub, the Terraform registry | free | thousands of modules, of every quality |

Two lessons. The ones that sell to small customers sell **once**, not by subscription. The ones that
sell a subscription sell to companies, with people behind it.

## How it could earn money

€19 a month or €190 a year are examples, to be decided. With them, and before the fees of Stripe,
the VAT and the taxes, 50 customers by the year bring about €790 a month. That pays for a few days
of work a month, and the solutions ask for them: each one must be tried again at each version of
what it installs.

Other shapes, which the same software could sell with small changes:

- one payment for a solution, with a year of updates. Closer to what this market buys;
- a price for agencies, with the right to install for their clients;
- the zip as an entry, and the installation or the support as the real sale.

## Why it could fail

- **The free offer is enough.** It is large, and this repository is part of it.
- **An assistant writes a first playbook in a minute.** Only what comes after has a value.
- **People subscribe, download everything and leave.** The files stay with them, by choice. Only new
  versions that matter keep a customer.
- **Trust.** Few people run the code of an unknown seller as root. The free solution, the readable
  files and the signature are there for that. They may not be enough.
- **The seller is one person**, who promises updates for a year.

## The cheapest test of the demand

Do not open the payment. Publish the free solution, and one page for a single paid solution with its
real contents and its price. Speak of it where freelancers are, for a month, and ask who wants it to
write.

- Ten people who say what they would install next, and three who agree to pay before it exists: write
  that solution first.
- Many downloads and no message: people want free things. Stop there.

## The free solution

`ubuntu-server` hardens a new Ubuntu 24.04: an account with a key, SSH, a firewall, the updates of
security, the kernel. It comes from the ideas of the roles of this repository, written again to need
nothing else than `ansible-core`. Before it changes SSH and the firewall, the server starts a
countdown that puts the former settings back if nobody can connect any more.

**It never ran on a server.** What was checked is its syntax, `ansible-lint` with its strictest
profile, the shell script with `shellcheck`, and, in the integration tests, the rules of the firewall
and the settings of SSH, that the programs of an Ubuntu 24.04 container read and apply. The
countdown, the reboot and the playbooks as a whole must be tried on a real machine before the
solution is given to anybody.

## Try it

It needs Docker. In `application`:

```sh
make install images stack demo
```

Open <http://127.0.0.1:8001>. The free solution opens in one click. To subscribe, give any address:
`make demo-emails` shows the text of the last email, with the link to sign in. The payment page is a
double of Stripe, which takes no money. From the account, "Card, invoices, month or year" opens its
portal, where buttons play a refused payment, a refund or the end of the subscription.

## How it works

### Accounts

There is no password. An email brings a link that works once, for 15 minutes. The account is made
when the link is used first. The answer is the same whether the address has an account or not.

- The page asks to press a button: programs that open the links of the emails do not use them up.
- The session is a cookie that no script reads (`__Host-`, `Secure`, `HttpOnly`, `SameSite=Strict`),
  for 30 days. A change also needs the origin of the page and a header that a form cannot send.
- The database only keeps the hashes of the links, of the sessions, of the tokens and of the
  addresses of downloads.
- An address receives at most three links in 15 minutes, and everybody together 300 in an hour. The
  other limits are by visitor, in the memory of each api: two replicas allow twice as much.

The page and the api may have two origins, but **of the same site**: `example.com` and
`api.example.com`. With two different domains, the browser would not send the cookie.

### The subscription

Only the webhooks of Stripe open and close the access, never the return of the customer to the page.
A webhook is checked on the bytes that were received, with its age. It only says *whose* state
changed: the api then reads the state from Stripe. So a repeated event does nothing, and events in
any order end in the same state. When a renewal was not told, the api reads the state again before it
refuses.

| What happens | Access |
| --- | --- |
| Paid | open |
| Changed from month to year, or back | open, the price follows Stripe |
| Cancelled | open until the end of what was paid |
| A payment failed | open for 7 days (`PAYMENT_GRACE_DAYS`), then closed until it is paid |
| Refunded in full, or disputed | closed. A dispute that is won opens it again |
| Refunded in part | open |
| Withdrawn from, or ended | closed |

**A former subscriber keeps** the files, the right to use them, the account, its history and the
changelogs. The downloads, the new versions and the documentation online close. This is a choice, and
the terms of sale must say the same.

No card number reaches this software: the payment and the invoices are on the pages of Stripe.

### The deliveries

Each download is checked by the server. The page asks for an address that works once, for a minute,
and the right is checked again when the file leaves. No path comes from the customer: a file is named
by its SHA-256. The downloads are recorded, to show what is new since the last one.

A token gives the updates to a script, and opens nothing else of the account. It is shown once, lasts
a year, and can be revoked:

```sh
curl --fail --remote-header-name --remote-name \
  --header "Authorization: Bearer $CHEVETRE_TOKEN" \
  "https://api.example.com/api/chevetre/updates/<solution>/file?have=1.0.0"
```

The answer is empty, with the status 204, when there is nothing newer.

### The emails

Each one leaves in plain text and in HTML, in the same message. They hold no remote image, font or
script, and only link to `PAGE_URL`, with the address in full.

They are in `api/src/vps_api/chevetre/emails/`. `<name>.txt` holds the subject and the text,
`<name>.mjml` the layout of the HTML, in [MJML](https://mjml.io). `<name>.html` is compiled from it
and committed: after a change, run `make emails`. A test fails when it was not done, and another one
when the two versions do not give the same links, codes, dates and amounts.

They were looked at in Chromium only, not in a real mail client.

### Publishing a version

A solution is a directory with a `solution.toml`, a `CHANGELOG.md` and its documentation.
[`ubuntu-server`](../solutions/ubuntu-server/) is the example to copy, **outside of this repository**
for what is sold. Make the key once, and keep it on the machine of the publisher:

```sh
ssh-keygen -t ed25519 -f chevetre-key -C publisher
```

Then, for each version:

```sh
uv run --all-packages python -m vps_api.chevetre build ../../my-solutions/k3s
uv run --all-packages python -m vps_api.chevetre sign dist/k3s-1.0.0.zip --key chevetre-key
uv run --all-packages python -m vps_api.chevetre publish dist/k3s-1.0.0.zip --api https://api.example.com
```

- The same directory always gives the same zip, byte for byte. It holds a manifest with the SHA-256 of
  each file.
- `build` refuses what looks like a secret or a state: private keys, `.env`, Terraform states,
  kubeconfigs, known tokens. It is a net, not a proof: read what you publish.
- The api only accepts a package signed by a key of `CATALOGUE_SIGNERS`. The signature is the only
  right that is needed: whoever has the private key can publish.
- A published version never changes. A correction is a new version.
- The page gives each customer the commands that check the signature with OpenSSH alone.

The packages are in a directory (`CATALOGUE_DIRECTORY`). A bucket compatible with S3 would need a
class with two methods in `catalogue.py`; it is not written.

### Settings

None is needed: without them, the page shows the catalogue and says that the payment is not open.

| Variable | Value |
| --- | --- |
| `PAGE_URL` | the address of the page, the first of `CORS_ORIGINS` by default |
| `CATALOGUE_DIRECTORY`, `CATALOGUE_SIGNERS` | where the packages are, and the public keys that may publish, one by line |
| `PRICE_MONTH`, `PRICE_YEAR`, `PRICE_CURRENCY`, `PRICE_NOTE` | the prices, in cents, and what to say beside them |
| `TERMS_VERSION` | the version of the terms of sale. Nothing is sold without it |
| `PAYMENT_GRACE_DAYS` | 7 by default |
| `MAIL_DIRECTORY` | in development, where the emails are written instead of being sent |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USER`, `SMTP_PASSWORD` | the server of the emails |
| `MAIL_FROM`, `MAIL_OWNER` | the sender, and who is told about the refunds to make |
| `MAIL_PRODUCT` | the name at the top of the emails, `Chevêtre` by default |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_MONTH`, `STRIPE_PRICE_YEAR` | together or not at all. Two webhook secrets can be given, with a comma, while one replaces the other |
| `STRIPE_TAX` | `true` lets Stripe compute the VAT |
| `STRIPE_LIVE` | a live key is refused without `true` |

In the chart they are under `chevetre`. The secrets are given by the name of an existing secret, and
the network policy only opens `api.stripe.com` and the SMTP server when they are enabled.

## What the law asks in France

This is a list of what was found, not a legal opinion. **A lawyer must read the terms before the
first sale.** Several official pages refuse automatic reading: they are marked *not read*, and what is
said of them comes from search results or from another page.

| Subject | What was found | What the software does |
| --- | --- | --- |
| Language | the offer, the terms and the invoices for consumers in France must exist in French, beside any other language (law 94-665 of 4 August 1994, article 2, *not read*; [a law firm](https://www.victorisavocat.com/blog/langue-francaise-vendeur-etranger-site-cgv-etiquettes-notices) and [the National Assembly](https://www.assemblee-nationale.fr/dyn/15/questions/QANR5L15QE2838.pdf), read in search results only) | **nothing: the page and the emails are in English only.** To be decided before a sale to consumers |
| The order | the button must say that the order must be paid ([DGCCRF](https://www.economie.gouv.fr/dgccrf/les-fiches-pratiques/e-commerce-les-regles-entre-professionnels-et-consommateurs), *not read*; [justice.fr](https://www.justice.fr/fiche/achat-distance-conclusion-contrat)) | a summary before the payment, the button "Order with obligation to pay", an email that confirms the contract |
| Withdrawal | 14 days for a consumer. For digital content, the right ends when the delivery starts, with the agreement of the customer, who recognises losing it ([L221-28, 13°](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000044133347), *not read*) | the first paid download asks for this agreement, records it and confirms it by email |
| Withdrawal online | since 19 June 2026, a function on the site itself ([CCI Paris](https://www.entreprises.cci-paris-idf.fr/actualites/e-commerce-et-droit-de-retractation-une-nouvelle-obligation-pour-les-professionnels)) | "Withdraw from contract here" at the bottom of every page, then "Confirm withdrawal", a receipt by email |
| Cancellation | online, easy to find, with a receipt that gives the date of the end ([INC](https://www.inc-conso.fr/content/vous-pouvez-resilier-votre-contrat-dabonnement-en-quelques-clics)) | "Cancel your contract" at the bottom of every page, then "Notify the cancellation", and the receipt |
| Renewal of a year | the consumer must be told between three months and one month before ([L215-1](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000034072591/), *not read*; [service-public.fr](https://www.service-public.gouv.fr/particuliers/vosdroits/F33991)) | an email when Stripe announces the renewal. **The delay is a setting of Stripe, see below** |
| VAT | above €10,000 a year of digital sales to consumers of the other countries of the Union, the VAT is the one of the customer. The one-stop shop declares it ([impots.gouv.fr](https://www.impots.gouv.fr/professionnel/suis-je-concerne-0)) | `STRIPE_TAX` lets Stripe compute it. The declaration stays with the seller |
| Invoices | electronic invoices between businesses: every business must receive them since 1 September 2026, and the smallest must issue them from 1 September 2027 ([service-public.fr](https://entreprendre.service-public.gouv.fr/actualites/A18953), *not read*) | the invoices are the ones of Stripe. Whether they are enough was not checked |
| Personal data | say what is kept and why, give it and delete it | the page "Your data", an export and a deletion from the account |

Three questions for the lawyer: whether a page in English is enough for the customers that are wanted, and
which French words the buttons for ordering, cancelling and withdrawing must then show; whether this subscription is digital *content* or a digital *service*,
because the right to withdraw does not end in the same way; and whether what is asked of the
customer at the first download is enough.

The legal pages hold marks `[TO COMPLETE]`. No legal text, name or number was invented.

### What is kept

The email, the dates of the account, the orders with the terms that were accepted, the state of the
subscription, the downloads, the tokens and the sessions. No name, no address, no IP address in the
database. The logs of the api hold the addresses of its callers, as for its other routes.

An account that never ordered and was not used for two years is deleted the next time that anybody
signs in. A deletion by the customer is at once and cancels a running subscription. The customer, the
orders and the invoices stay at Stripe, for the accounting of the seller.

## Opening the sales for real

In this order. Nothing here was done.

1. **Have something to sell.** At least one paid solution, tried on a new server, in a private
   repository.
2. **Try the free solution** on a real Ubuntu 24.04, countdown included.
3. **Have the right to sell**: a registered business, its insurance, an account for the taxes, a
   mediator for consumers.
4. **Decide the language.** Sell to consumers in France, and the page needs its French version first.
   Sell to businesses only, and the order must then refuse consumers: it does not today.
5. **Write the terms, the legal notice and the page on personal data**, with a lawyer. They are in
   `web/src/pages/Legal.tsx`, where each `Todo` is a text to write. Choose the date of the version:
   it is `TERMS_VERSION`, and must change with the text.
6. **Back up PostgreSQL.** Today there is no backup at all: a lost disk would lose every account and
   the proof of every order. Before the first customer, send a copy each day to another place,
   encrypted, and restore one to be sure. Back up the directory of the packages too, or keep the
   signed zips: sending one again puts its file back.
7. **Create the volume** of the packages, and its claim: `chevetre.catalogue.existingClaim`.
8. **Choose who sends the emails.** Create the account at a provider of SMTP, and its SPF, DKIM and
   DMARC records in the DNS. Create the secret, with the keys `username` and `password`. Then set
   `chevetre.mail`, and send a link to yourself.
9. **At Stripe, in test mode first**:
   1. create one product with two recurring prices, one by the month and one by the year. They must
      be the same as `chevetre.prices`: the api compares them, and sells nothing when they differ;
   2. in the settings of the customer portal, allow to change the card, to see the invoices, and to
      change between the two prices. Leave the cancellation at the end of the period;
   3. in the settings of the subscriptions, choose the retries of a failed payment, and **cancel or
      mark as unpaid** when they all failed;
   4. set the time of the event of a coming renewal to more than one month and less than three. The
      longest delay that Stripe offers was not checked: if it is under a month, the notice must be
      sent in another way;
   5. create a webhook to `https://<api>/api/chevetre/stripe`, with the events listed below;
   6. create a restricted key rather than the secret key: write on customers, checkout sessions,
      customer portal and subscriptions; read on prices, invoices, charges and disputes. This list
      was not tried with a real key;
   7. create the secret, with the keys `secret-key` and `webhook-secret`;
   8. decide on the VAT with an accountant, then set `chevetre.stripe.tax`.
10. **Do the whole journey in test mode**, with the cards of Stripe: subscribe, download, change to the
   year, a refused payment, cancel, withdraw, a refund, a dispute. This is the first time that this
   code will speak to Stripe.
11. **Publish** the solutions, then remove `chevetre.prices.note`.
12. **Go live**: the same prices, portal, webhook and secret in live mode, then
    `chevetre.stripe.live`. Buy it yourself once, and refund it.

The refunds are made by hand at Stripe. A withdrawal sends an email to `MAIL_OWNER`: the money must be
given back within 14 days.

The events of the webhook:

```text
checkout.session.completed
checkout.session.async_payment_succeeded
checkout.session.async_payment_failed
customer.subscription.created
customer.subscription.updated
customer.subscription.deleted
customer.subscription.paused
customer.subscription.resumed
invoice.paid
invoice.payment_failed
invoice.payment_action_required
invoice.upcoming
charge.refunded
charge.dispute.created
charge.dispute.updated
charge.dispute.closed
charge.dispute.funds_withdrawn
charge.dispute.funds_reinstated
```

## What is missing

- Any contact with the real Stripe: everything was done with a double, `tests/integration/stripe_double.py`,
  which signs its webhooks with the real algorithm and is called by the official library.
- The paid solutions, and a run of the free one on a server.
- The backups of PostgreSQL.
- A page for the owner: customers, orders and refunds are read at Stripe.
- A change of the price for the existing subscribers. Stripe keeps their former price, and the notice
  of renewal shows the one of the settings: change both together, and write to the customers first.
- A change of email address.
- An account for a team.
- A French version of the page, of the emails and of the terms, that a sale to consumers in France seems to require.
- An email when a new version is out. The account and the tokens show it.
- S3 storage.
- A search of the name in the registers of trademarks. No product of this name was found, and no
  domain was bought.
