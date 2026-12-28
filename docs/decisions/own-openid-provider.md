# An OpenID provider of our own

## Context

The applications need accounts: sign-up, sign-in, second factors, sign-out everywhere. Ready-made servers
do it. They also bring what we do not use, their own database schema and their own rhythm of releases, and
at least twice the memory on a server that has little.

## Choice

`application/auth/`, a Python service like the others. The owner wanted code that is ours, small enough to
be read whole. To keep that reasonable:

- **Few features, done fully.** Authorization code with PKCE, refresh tokens, and a code for the programs
  without a browser. No implicit flow, no password grant, no request object, no registration of applications
  by the network. What is not known is refused.
- **The rules are apart.** `vps_auth/protocol/` has neither HTTP nor database: it is read and tested alone,
  with the section of the specification next to each rule.
- **No cryptography of ours**: [the libraries](../architecture/accounts.md#what-is-ours-and-what-is-not) do it.

Then, one by one:

| Decision | Why |
| --- | --- |
| RS256 only, with 3072 bits | OpenID Connect and RFC 9068 ask every implementation to have it. The algorithm is the one of the server: the one that a token names is compared, never followed |
| The applications ask about each token | A sign-out must count at once. A signature alone would accept a token for 5 more minutes |
| The state is in PostgreSQL, not in Redis | Codes, limits and sessions are written in the same place, in transactions. The loss of Redis changes nothing, and the loss of PostgreSQL refuses everything |
| Codes, tokens and links are kept as hashes | Who reads the database cannot use them. They have 256 random bits: a fast hash is enough |
| A line is locked, or removed, to use a code | Two requests at the same time cannot both win |
| Private keys are encrypted in the database | They change by themselves every 90 days without anybody. The key that encrypts them comes from outside, and can change too |
| A key is published two days before it signs, and seven days after | The applications have the time to read it |
| Two passwords at the same time, with 32 MiB each | More memory makes guessing dearer, and more of them at once would end the process |
| uvicorn, with deadlines of ours for the connections | It does not end a request that never comes whole. Hypercorn does, but lets one with two lengths go on, like uvicorn. Granian does not end a connection that says nothing. None of them lets the slowest one leave when there are too many. The rest is about 200 lines, tested on real sockets |
| The pages of the administration are on a port of their own, off by default | They are worth more than anything else here: the Internet must not reach them |
| The console signs in with the provider itself, and makes nobody an administrator | One page of sign-in to protect, and a robbed console does not give itself other hands |
| The applications of the settings and the ones of the console live side by side, and the settings win | What is in Git is reviewed and comes back after a loss. The rest is added without a deployment |
| The changes are read from the database every 2 seconds, not at each request | A request waits for nothing more, and a database that fails does not change who is known in the middle of one |
| A reset of the password does not sign in, and keeps the second factors of more than 3 days | Who reads the emails must not get the account, and who had the password for a moment must not keep it |
| The roles are in the answer of `/introspect` only | In a token, they would be the ones of before, and every application would read those of the others |
| A personal token is not a signed token | It is worth nothing without a question to the provider, so it can be removed at once |
| Only our own page may ask for the password itself, and it is off by default | [A decision of its own](password-on-our-page.md): it has a cost |
| Only a device has no secret | A secret in a program that everybody downloads is not one. What it can do without it is small |
| A device is accepted each time, also for our own programs | The person must see who asks: it is the only thing that stops a code sent by somebody else |
| The HTML of the emails is compiled before, not when they leave | Nothing that reads MJML runs beside the accounts |

## Consequences

- We answer for its defects: nobody else publishes a fix. Its libraries are followed like the others.
- The applications refuse everybody while it is stopped.
- It is a standard provider: an application that uses it can move to another one.
- Emails need a server of somebody else. Without it, the service works, and the sign-up stays closed.
