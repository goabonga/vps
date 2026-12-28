# Accounts

`application/auth/` is the OpenID provider of the applications: they send their users to it, and get
tokens that say who signed in. **Grafana is its only application**. It answers
on the Internet, and its console in the VPN only: see [how to start it](../operations/accounts.md).

```mermaid
flowchart LR
  browser["browser"] -- "1. the page" --> page["server of the page"]
  browser -- "2. signs in" --> auth["auth<br>public port"]
  page -- "3. code, then tokens" --> auth
  page -- "4. access token" --> api["api"]
  api -- "5. is this token valid?" --> internal["auth<br>internal port"]
  auth --> postgresql[("PostgreSQL")]
  internal --> postgresql
```

## Two ports, and a third one

| Port | Who reaches it | What answers |
| --- | --- | --- |
| 8000, public | the browsers, the servers of the applications, and the programs without a browser | the pages, `/authorize`, `/device_authorization`, `/token`, `/userinfo`, `/revoke`, `/logout`, `/jwks.json` and `/.well-known/openid-configuration` |
| 8001, internal | our own services, with a certificate that the chart lists | `/introspect`, `/health`, `/ready`, `/metrics` |
| 8002, off by default | the administrators, through the VPN only | [the console](accounts-console.md) |

Each port has its own threads and its own connections to PostgreSQL: neither many passwords to check on the
public one, nor a change that waits in the console, delay the internal one.

**The chart is closed by default**: mutual TLS in front of both ports and to PostgreSQL, a network policy,
and only the callers that it names. It refuses to render anything less, unless `allowInsecure` is set, for a
test. The metrics and the probes ask no secret: who reaches the internal port is what protects them.

A connection has 15 seconds to bring a whole request, 30 to take its answer, and 5 between two requests. The
public port keeps 700 of them, and the internal one 100. When one more comes, the one that has waited for the
longest time is closed: slow connections do not keep the others out. Behind the gateway every connection
comes from the same address, so what is limited is the requests at the same time of one person, 40.

### When many ask at the same time

A request has a place, or waits for one for 5 seconds at most. There are four lines, and none takes the
places of another one:

| Line | Places | Who |
| --- | --- | --- |
| known | 6, and a connection to PostgreSQL of its own | a browser where somebody signed in, and an application that calls with its secret |
| pages | 16 | everybody else, 8 requests at the same time for one address |
| programs | 4 | a device, or who calls `/token` without a right secret, 20 for one address |
| light | 10 | the keys, the discovery and the style of the pages, 20 for one address |

- A request takes its place once its body came, and 80 bodies at most are on their way: what comes slowly keeps
  nobody out.
- In a line, who had the fewest places in the last minute goes first, and one place in four is given in turn. When
  too many wait, the one that is refused is of the caller that has the most. A /48 of IPv6 is one caller, with four
  times what one address has. Nobody waits for a place that would come too late: they are refused at once.
- A sign-in leaves a signed cookie for 90 days, `__Host-place`. It only says which account it was, in a form
  that nobody else can read, and only gives a place: 4 at the same time for one account, whatever the number of
  its browsers.
- An email [waits in the database](#an-email-that-waits), and is sent by threads of its own: a slow server of emails
  keeps no place.
- A refusal is a status 503, or 429 for who has too much itself, with `Retry-After`. It is before the database
  and the passwords.

### When somebody attacks

The limits hold at any time. The provider also looks for [signs](../reference/accounts.md#the-signs-of-an-attack):
many networks that try one account, one network that tries many, wrong codes after the right password, too many
emails, devices or errors. While one lasts, who shows nothing that proves they were here before has fewer tries.
It ends by itself, locks no account and bans nobody. The beginning and the end are in the audit log and in the
[metrics](../operations/accounts-attacks.md). The person whose account it is gets an email, once a day at most.

The commands of `vps_auth.admin` run in the container: whoever may run them already administers the cluster.
They do what the console does for the groups and the people, and what it never does, such as making an administrator.

## How an application uses it

An application is declared in the settings, or added in [the console](accounts-console.md), with its exact
addresses and a secret. It cannot register itself.

**The page keeps the tokens on its server.** The browser only has a session cookie of the application,
`HttpOnly`. A token in the browser would be read by any script of the page, and could not be taken back
from it. The server of the page makes the request (`state`, `nonce` and PKCE), exchanges the code, renews
the tokens, and ends the session when `/logout` of the application is called by the provider.

**The api asks the provider about each token**, at each request:

- It calls `/introspect` with its own name and secret, and accepts the request only if the answer has
  `"active": true` and its own name in `aud`.
- It keeps no answer. A sign-out, a closed session, a disabled or deleted account, a role that was taken
  away: all count at the next request.
- **When nobody answers after two seconds, it refuses with a status 503.** It does not check the signature
  by itself instead: a signature does not say who signed out.
- It finds in `roles` the ones of the person **in this api**, as they are now. The tokens do not have them.
- The pages of the provider keep asking for the sign-in that `prompt=login` or `max_age` wanted. But a person
  can remove both from the address of their own browser: an action that needs a recent sign-in checks
  `auth_time` in the answer.
- `acr` and `auth_time` are the ones of the sign-in that gave the token: a later second factor counts for the
  next token.
- An application that gave its tokens back is still told when the session ends. Giving them back is not a
  sign-out: the session and the other applications go on.
- It only learns about the tokens that are for it. For any other one, the answer is `"active": false`.

Both are written and tested as an example, in `application/auth/tests/auth_example.py`.

### An application that asks for the password

One of ours may do it, when its settings have `authorization_challenge`. [Why, and what it
costs](../decisions/password-on-our-page.md). Its server calls `/authorize-challenge` with its name and its secret:

1. It sends the request that it would send to `/authorize`, with `username`, `password`, and who types:
   `client_address`, `user_agent` and `known_browser`. The answer is a code, or `insufficient_authorization` with
   an `auth_session` and the `factors` of the person.
2. It sends the request again with `auth_session` and `otp`, the code of an authenticator or a recovery code.
3. It exchanges the code at `/token`, with its verifier and without a `redirect_uri`.

`redirect_to_web` says that only our pages can go on: a passkey, a second factor to add, `prompt`. `known_browser`
is what the browser is known by: the application keeps it in an encrypted cookie, and gives it back the next time.

With `sign_up_uri`, `/authorize-challenge/sign-up` sends the email of a new account, whose link leads to that page
as `#token=`, and `/authorize-challenge/link` opens the account with the token and a password.

The session has no cookie here, and no other application uses it. It ends when the application gives a token back.

### What it costs

The applications now need the provider for each request of somebody who signed in: **while it is stopped,
they refuse everybody**. So:

- a new version starts, and is ready, before the previous one stops;
- the readiness follows PostgreSQL, the liveness does not: a restart would not bring it back;
- one process uses 5 connections of the 30 of PostgreSQL, 3 for the public port, with one for who is known here, and 2 for the internal
  one. The console adds one. It is twice that during a release;
- without PostgreSQL, nothing is accepted.

Measured on a workstation, with the database on the same machine:

| Checks at the same time | Half of them take less than | 95 % take less than |
| --- | --- | --- |
| 1 | 4 ms | 5 ms |
| 5 | 17 ms | 25 ms |
| 20 | 70 ms | 125 ms |

One process answers about 280 checks each second. Each one reads three lines of PostgreSQL by their key.
The process takes 104 MiB at rest and went up to 175 MiB while it checked passwords.

## Groups and roles

An application declares the names of its roles. A group gives some of them, in one or several applications,
and a person has the roles of their groups. The console and the commands change them:

```sh
python -m vps_auth.admin group create editors
python -m vps_auth.admin group give editors links editor
python -m vps_auth.admin group add editors somebody@example.org
```

A change counts at the next request. The administrator of the accounts has no role in the applications, but
the ones of their groups.

## The second factor

It is an authenticator application or a passkey, with 10 recovery codes. It is required for the
administrators, for everybody with `second_factor` in the settings, or for one application with
`second_factor` in its declaration. A request can also ask for it, with `acr_values=mfa`.

A new factor ends the sessions that a password alone opened. Who must have one and does not is led to add
it, and then goes on. The last one cannot be removed while it
is required. A rule that changes counts at once, for the open sessions too. When everything is lost,
`vps_auth.admin reset-factors` removes the factors, and the person is told by email.

## Personal tokens

A person can make a token for a program of theirs, when a service accepts them (`personal_tokens`, off by
default). It has a name, one service, an end (90 days at most, by default), and the rights that were chosen:
some of the `token_scopes` of the service, and some of the roles that the person has in it. It starts with
`vps_pat_` and ends with a checksum, so that a tool that looks for lost secrets knows it.

The service checks it like the others, with `/introspect`. The answer has `"personal_token": true`, and the
smaller of what was chosen and of what the person has now. A token opens neither the pages of the provider
nor `/userinfo`, and cannot make another one.

| What happens | The personal tokens |
| --- | --- |
| a new password, a recovery, `vps_auth.admin sign-out` or `disable` | are removed |
| a sign-out, or the end of the other sessions | stay: a program must not stop because a browser does |

## Programs without a browser

A command line signs somebody in with a code (RFC 8628), when it is declared with `device`. It shows an
address and a code of 8 letters. The person opens the address in their own browser, signs in, types the
code, and reads which program asks, since when and from which address, before they accept or refuse. The
address with the code in it only writes it in the form: **opening a link never accepts anything**.

Such a client has no secret, since it could not keep one. It can only do this, renew its tokens and give
them back. Its session is in the list of the account and ends with the others.

## The emails

They confirm an address, replace a password, and tell about a new browser, a change of password, of address
or of second factor, a recovery code that was used, a personal token, and a device. Each one is sent in
plain text and in HTML. No warning has a link that signs in or changes something.

The link of a recovery works for an hour, as long as the count of the emails: 3 in an hour for one address.
When a stranger uses them up, each link that is already in the mailbox still works for its owner, and the
first one that is used ends the others, but for the ones of an [older address](#who-comes-back-after-a-thief).
A browser where the owner signed in before has a count of its own.

A warning goes to every address of the account. Who receives one that they do not expect has 3 days to
[take the account back](#who-comes-back-after-a-thief).

### An email that waits

It is a line of the table `waiting_email`, until it is sent. So a restart loses none, and one that fails is tried again.

- **An email that tells what happened is written in the transaction of what happened**: a change that is not made tells
  nothing, and a change is not made when its email cannot be written.
- What somebody asks for with an address is a line too, the same one whoever has the address. What the email says, a link
  or that there is already an account, is only chosen when it is sent.
- The line is encrypted with the key that is not in the database, as the secrets of the authenticators are. It has the
  link, that is made once. The other way, a new link for each try, would keep nothing to encrypt. But when the server took
  an email and its answer was lost, the next try would end the link that the person has.
- A try that fails is followed by others, 30 seconds later, then 2 minutes, 8 minutes, 32 minutes, and each hour. An
  email with a link is given up when its link ends, after an hour, or a day for an invitation. A warning is given up
  after 3 days: later, a recovery takes nothing back any more.
- An email whose link was used or replaced meanwhile does not leave. The ones of an account go away with it.
- The warnings leave before what people ask for. 500 of the second ones wait at most, together, and 100 warnings for one
  account. Past that, an email is not written, and is counted in `mail-failed`: a change is still made, so that an
  owner can always act.
- No transaction is open while the server of emails answers. Each line is taken for 5 minutes, so several processes can
  send together.

**An email may leave twice**, when the process ends after the sending and before the line is removed. Both have the same
`Message-ID` and the same date, and most mailboxes show one.

The commands write their emails in the same table, and the service sends them within 5 seconds. Without a server of
emails, nothing is written. What waited when its settings were removed stays until they are back, or until it is given up.

## The addresses of an account

An account has 1 to 5 email addresses, on a page of their own. One is the default: it is the `email` that the
applications receive. They know a person by `sub`, which never changes.

An address is added by a link, opened in the browser that asked for it, within an hour. Until then it is worth
nothing: it opens nothing, receives no warning, and does not keep somebody else from using it. When it
belongs to another account, the page says the same as for any other, and only its mailbox learns why there is no link.
The database refuses that two accounts use one address, also when two links are opened at the same time.

To add an address, choose the default one or remove one needs a recent sign-in, with the second factor when there
is one. The default one is only removed after another one was chosen.

- **Each address signs in.** They all belong to the same person, who does not have to remember which one was used.
  The password and the second factor are the same, and the guesses are counted for the account: five addresses give
  no more of them than one. Past the limit of the account, the answer is the one of a wrong password, or two
  addresses that are refused together would say that they belong to the same person.
- **Each address chooses a new password.** An address that was just added waits for 3 days, while an older
  one can still do it, also one that was removed. Otherwise, who had the password for a moment would add an
  address, and a new password would not stop them. Its mailbox is told from when it can.

### Who comes back after a thief

The older address wins. For 3 days, each address that was removed can still choose a new password. This gives it
back to the account, ends every session, and removes the addresses, the second factors and the recovery codes that
came after it in these 3 days. The default address changes only when it was one of those. The older factors stay,
and are asked. The addresses that are removed are told, and do not take the account back.

To choose another default address takes no right from the others, so it needs no such delay.

An address that is removed before its own 3 days keeps no right, when an older one is there: the owner who finds
the address of a thief removes it, and it is over.
When the older one was removed too, both keep their days, and the recent one still waits for its own: a thief who
adds an address and removes the others does not come back before them.

These 3 days also serve who reads an address that its owner lost. The form that removes an address has a box to end
its right at once, and the page lists the former ones, to end it later. Both need a recent sign-in with a second
factor, when the account has one that is older than 3 days: who stole the password can add a factor, and would
close the way back. Without such a factor, who runs the service does it, once they know who asks:
`vps_auth.admin forget-addresses`.

## What is ours, and what is not

Ours: the endpoints, the codes and the tokens' life, the sessions, the consent, the accounts, the
commands. Not ours, because a mistake there is easy and does not show:

| What | Library |
| --- | --- |
| RSA, AES-GCM | `cryptography` |
| the format and the signature of the tokens | PyJWT |
| the passwords (Argon2id) | argon2-cffi |
| the checks of a passkey | webauthn |
| the HTML of the emails | MRML, that is not in the image: it only runs when their sources change |

The code of an authenticator application is an HMAC and a modulo: it is ours, tested with the vectors of
RFC 4226 and RFC 6238.

[The console](accounts-console.md), [why it is made this way](../decisions/own-openid-provider.md), [what it protects
from](accounts-threats.md), and [which test proves which rule](../reference/accounts.md).
