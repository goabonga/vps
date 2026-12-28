# The password in the console, for our own page only

## Context

The page is a console, and the owner wants people to sign in and sign up inside it, without going to the pages
of the accounts. An OpenID provider sends the browser to its own page instead, so that no application ever sees a
password.

## Choice

The console asks for the password, and gives it to its server, which asks the accounts with
[OAuth 2.0 for First-Party Applications](https://datatracker.ietf.org/doc/draft-ietf-oauth-first-party-apps/)
(draft 04): the password, then the second factor, are exchanged for a code, and the code for tokens, with PKCE,
as after a redirection.

| Way | Why, or why not |
| --- | --- |
| The redirection to the accounts | The safest: only one page sees passwords. **It stays**, for the other applications, for what the console cannot do, and when this is off |
| The password grant of OAuth | Removed from OAuth 2.1: it has no place for a second factor |
| The page of the accounts in a frame | The accounts refuse frames, against false pages around them. A browser may also keep its cookies away |
| The draft | It has steps, so every rule of the accounts applies, and it still ends with a code |

It is a draft, not a standard yet, and it is written for the applications of a phone first. Ours is a server with
a secret, which the draft allows. When it changes, only our two programs have to follow.

How it is kept narrow:

- **It is off by default**, on both sides. In the accounts, `authorization_challenge` is a setting of one client,
  that must be `first_party` and have a secret. It is only read from the settings in Git: the console of the
  administrators refuses it, so no application that is added there can have it.
- **The browser gets no token**, as before: the cookie of a session, `HttpOnly`.
- **The limits count the person, not our server.** The ssr gives the address of who types, and the accounts only
  believe it after its secret. The ssr takes it from the end of the header that the gateway writes. Without an
  address, nobody signs in there.
- **The answers are the ones of the pages**: the same words for a wrong password and for an account that does not
  exist, the same second factor, the same log, the same emails about a new browser.
- **The link of a new account leads to the console**, with its token after a `#`: a browser does not send this part
  to a server. The console removes it from the address at once.

What stays on the pages of the accounts, one link away: passkeys, a forgotten password, the settings of the
account, and the first second factor of an administrator. A passkey only answers to the name of the accounts.
[Related origins](https://www.w3.org/TR/webauthn-3/#sctn-related-origins) could open it to our page, but any
fault of this page could then ask for a signature too, and not every browser has it.

## Consequences

- **A fault of the page or of its server can now read passwords.** With the redirection, it could only use the
  session of the person. This is the real cost. Against it, the page only runs its own files, has no script of
  somebody else, never makes HTML from a text, and its server neither writes nor keeps a password.
- **People learn to type this password elsewhere than on the page of the accounts**, which helps a false page. A
  passkey or a second factor protects them, and a password manager only fills the names that it knows.
- A sign-in in the console opens no session at the accounts: another application asks again.
- To go back, `signIn.onPage: false` is enough: the console then leads to the accounts.
