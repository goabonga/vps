# The console of the accounts

The pages where an administrator adds applications, gives roles, changes accounts and reads who did what.
They are a part of [the provider](accounts.md), on a port of their own. **They are off by default**, in the
service and in its chart, and they are not deployed.

## Who enters

| What | Why |
| --- | --- |
| A third port, 8002, and a name of its own. Any other name in the request is refused with a status 421 | Nothing of the console answers on the public port. The network decides who reaches it |
| The console is an application of the provider: a code, PKCE, `acr_values=mfa` and `max_age` | The passkeys and the second factor stay on one page. A sign-out, a new password or a disabled account ends the console too |
| An administrator only, with a second factor that the account still has | The password of an administrator is not enough |
| A sign-in of less than 10 minutes for each change, and for an export | Who finds an open browser can read, not change |
| A session of 8 hours at most, 30 minutes without a request | |
| 100 changes in an hour for one administrator | What a robbed session does stays small enough to be put back |

One function checks this before every route, and once more in the transaction of each change. A test goes
through all the routes: a new one that asks for nothing makes it fail.

**Nobody becomes an administrator in the console**, nor stops being one. A command does it, for who already
runs the cluster.

## The applications

There are three kinds: a web application that people sign in to, a service that only receives tokens, and a
program without a browser. An application of the settings stays in the settings, in Git: the console shows
it and does not change it. An identifier exists once. If the settings take one that the console already
has, the settings win.

The rules are the ones of the settings: the same code reads both. The console adds two, because its
addresses are typed and not reviewed: an application is ours (nobody is asked), and is called at a
sign-out, only on the hosts of `own_domains`. This last call is the only HTTP request that the service makes
to an address that somebody typed.

- **The secret is made by the service and shown once.** Only its hash is kept. A new one replaces it at once,
  or after 1 or 24 hours where both work.
- **A change is seen within about 2 seconds** by the other processes and ports, at once by the one that made it.
  A process that cannot read the database for 30 seconds only knows the applications of the settings.
- **An application is disabled first, and removed a minute later at least.** To disable it ends its tokens. To
  remove it takes away the roles of the groups, the personal tokens and what people accepted.
- **What a change breaks is said before it is made**: which groups give a role that goes away, how many people
  lose it, who is asked again. If this is not true any more when the administrator accepts, the page
  shows it again. A page that shows an older version changes nothing.

### Grafana

`application/auth/examples/grafana.ini` has the settings for Grafana 13.4. A group gives `admin`, `editor` or
`viewer` in the application `grafana`; without one of them, nobody enters. The Grafana that is deployed does
not use it.

## The scopes of a service

A service can declare scopes of its own, each with the words that people read before they accept: `read` with
"Read your links". An application that may call this service can then be given `links:read`, and asks for it
like any other scope.

- The page of the consent, and the one of a device, show the words. A token never has a scope that the page did
  not show, nor one that the application does not have.
- A service only learns its own scopes from `/introspect`, as they are now: one that is removed is gone at the
  next request.
- New words are asked again.

A scope says what an application may do for a person, a role what the person may do. **The service checks
both.** The discovery does not list these scopes, because they are not for everybody. The parameter `resource`
of RFC 8707 is not read: it needs an address for each service, and ours have a name. `audiences` says who
receives a token, and the scope names its service.

## The people

The list is searched by a part of any of their email addresses, which is never in the address of the page. The
page of a person has their addresses, their groups, their roles, the number of their sessions and which
factors they have: never a password, a secret or a token.

| In the console | With a command only |
| --- | --- |
| disable and enable an account, end its sessions, remove its second factors, forget its former addresses, invite somebody by email | the same for an administrator, except to disable one or to end their sessions |
| | invite an administrator, export or remove an account |

Nobody disables their own account here, so an administrator is always left. Nobody can act in the name of
somebody else. The link of an invitation only goes to its email address: the page does not show it.

## Who did what

Each change of the console and of the commands is a line of the audit log: who (or "a command"), when, to
whom, on which application, and the values before and after. The page searches it, and exports at most 10,000
lines in CSV. An export is itself a line. **Nothing in the console changes or removes a line.** Who writes in
the database can: the output of the service has the same lines, without the addresses.

| Personal data | Kept | Why |
| --- | --- | --- |
| What people did, with the address of their browser | 90 days | to understand a robbed account |
| What administrators and commands did | a year | a wrong right is often seen late |
| The address of the browser, and the masked address of who was invited, in these lines | 90 days, then erased from the line | the rest is enough after that |
| An export | outside of the service | who exports it answers for it |

Every administrator gets an email when an application or its secret changes, when a group gets a role or a
member, and when an account is disabled, enabled, or loses its sessions, its factors or its former addresses.
Who loses their factors is told too, and so is who reads a former address that is forgotten.

## What the cluster needs

The chart has the port, the Service, the sidecar and the network policy (`console` in its values). The rest is
not written:

- a gateway that only answers on the VPN, and a name for the console that leads to it. Services of the cluster
  are [not offered to the VPN yet](network.md);
- a certificate for this name. The issuer does not see the console: a DNS challenge is needed when the name is
  not public;
- a route from this gateway to the Service `-console`, port 8002, and **none from the public
  gateway**. The network policy lets the gateways of Cilium in and cannot tell one from another. The name that
  the service checks is the second barrier, not the first;
- this gateway writes the address of who calls at the end of `X-Forwarded-For`, like the public one.

[What it is protected from](accounts-threats.md), and [which test proves which
rule](../reference/accounts.md).
