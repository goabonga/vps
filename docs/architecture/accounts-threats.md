# What the accounts are protected from

One page about [the provider](accounts.md): what it holds, who may attack it, what stops them, and what
remains.

**What it holds**: email addresses, hashes of passwords, public keys of passkeys, encrypted secrets of
authenticators, encrypted private keys, the emails that wait, encrypted, sessions with an address and the name of a browser, and an audit
log of 90 days, and of a year for what administrators did.

| Who | What they try | What stops them | What remains |
| --- | --- | --- | --- |
| Anybody on the Internet | to guess a password | 10 tries in 15 minutes for one address on one account (20 for a /48 of IPv6), 50 for one address (a /64, and ten times more for its /48), 100 in an hour for one account, whichever of its addresses is typed; Argon2id; an email when a new browser signs in | many addresses, slowly, on a weak password: under the [signs of an attack](../reference/accounts.md#the-signs-of-an-attack), nothing shows it. Only a second factor stops it |
| | to close an account to its owner | the first limit only counts the address of who guesses, and a browser that signed in before has its own limit | 100 tries in an hour from many addresses close the password for an hour, in a new browser only. A passkey still works |
| | to learn who has an account | the same page, the same work, and the same line for an email that waits: what it says is chosen after the answer; also when an address is added to an account; past the limit of an account, the answer is the one of a wrong password | a very fine measure of time |
| | to fill a mailbox, with addresses added from many accounts | 3 emails in an hour from one account, 10 from all of them | 10 emails in an hour. The accounts that use them up also delay by an hour who adds this address to their own account |
| | to fill the database, or delay the warnings | 500 emails that people ask for wait at most, together, and they leave after the warnings | while the server of emails is down, 500 of them close the emails of the sign-up and of a new password to the others, for an hour at most each time |
| | to stop the service | bounded heads, bodies, times and connections, where the slowest one leaves first; [lines](accounts.md#when-many-ask-at-the-same-time) where one address has few places, and who had the most goes last; places of their own for who is known here and for the applications; a refusal that costs neither the database nor a password | a flood from hundreds of addresses, or from addresses that are always new: who is known and the applications are still answered, more slowly, and most new people are refused. More than 700 connections, or more than the processor can refuse, delay everybody. Only a filter in front limits them all together |
| | to turn the detection against somebody | it locks nothing; a browser that is known keeps its limits; one address is not enough for one account; one email a day | an email a day to somebody, from two addresses or more. Behind the same address as who attacks, a new browser has 10 tries in 15 minutes |
| Another site | to act for somebody | the origin of each form and a value that only our page has, and that ends with the session; cookies `__Host-`, `SameSite=Lax` | |
| | to catch a code | exact addresses, PKCE, a code of 60 seconds that works once; its reuse ends what it gave | an application that has an open redirection of its own |
| | to imitate the page | a passkey only answers to the right name | a password typed on a false page |
| Somebody with a code of their own program | to have it accepted by somebody else | the page says which program, since when, from which address, and to refuse; a link accepts nothing; the sign-in is recent | who accepts in spite of the page gives their account until they end the session |
| | to guess the code of another | 34 bits, 10 minutes, 10 tries in 15 minutes for one account and 30 for one address | |
| Who reads the emails of somebody | to take the account | a link does not sign in and does not remove a second factor of more than 3 days; for 3 days, each other address of the account takes it back | an account **without** a second factor is lost, if nobody reads the other addresses. Each address is one more mailbox that opens it |
| Who has the password of somebody, for a moment | to keep the account, with a factor, an address or a token of their own | what is sensitive needs the second factor; each change is told, and its email is written with it or it is not made; a new factor ends the sessions of the password alone; for 3 days, a recovery with an older address, removed or not, takes it all back; a new address chooses no password in these 3 days | more than 100 warnings that wait hide the next ones, and not the first ones. An owner who does not read their emails for 3 days: the address of the thief is then one of theirs, until they remove it |
| | to use the password that they found, by guessing the code | 10 codes in 15 minutes, 50 in a day; after 5 wrong ones the person is told by email that their password is known | a password that is known and not changed |
| | to close the account to its owner, with wrong codes | a browser that signed in before with a factor has its own limit, until the password changes; a recovery opens the codes again, once a day; a passkey has no limit | 50 wrong codes close the codes for a day, in a new browser only |
| Who reads an address that the owner just removed | to take the account back to it | every address is told; a second factor of more than 3 days stays; with it, the owner ends this right at once | 3 days, or until who runs the service ends it, on an account without such a factor: this is what gives the account back to an owner who was robbed. Each time it comes back, it also removes the newer addresses of less than 3 days |
| | to delay a recovery, with the emails that they ask for | each link that was sent works until another email can be sent | an owner who deleted them waits for an hour at most, in a new browser |
| Who has a stolen token | to use it | it ends after 5 minutes, and at the next request once the session ends; a refresh token used twice ends both | its use until then |
| Who has a personal token | to use it | one service, chosen rights that never pass the ones of the person, an end; the page shows its last use | its use until somebody removes it |
| An application | to use the token of another one | the audience of each token, and each code bound to its application; it only learns its own roles | two applications in the audience of the same token; each can also read at `/userinfo` what the calling application knows |
| Who changes the console, or its server | to read the passwords that are typed there | only this application has the right to ask, and the page only runs its own files | the passwords typed while it lasts: this is the cost of [a password in the console](../decisions/password-on-our-page.md). A second factor or a passkey still stops who has only the password |
| Who has the secret of the console | to guess passwords from addresses that it makes up | the limit of each account does not count the address | the limits by address do not stop it: replace the secret |
| Who reads the database | to sign in, or sign tokens | only hashes of codes, tokens and links; private keys, authenticators and the emails that wait, with their links, encrypted with a key that is not there | the email addresses, how many emails wait and for which account, and an attack of the hashes of the passwords |
| Who writes in the database | anything | | it can make itself administrator |
| Who has the encryption key **and** the database, or a copy of it | anything | the links of the emails that waited end after an hour, a day for an invitation | every key and authenticator must be replaced |
| Who administers the cluster | anything | the commands are in the audit log | the log is in the same database |

The page of the consent, and the one of a device, name the services that the application can call, and the
roles of the person there. When one is added, the person is asked again, also when it is while they read the
page: an answer is only for the account and the services that its page showed.

A service that receives a token can present it at `/userinfo`, and read what the application knows: the email
and the roles in it. The page of the consent says it; an application with `first_party` has no such page, so
nobody is told. This is a choice: one token is for all the services of an application, and whoever bears it is
not known (RFC 6750). A token for each service (RFC 8707), or one bound to who sends it, would prevent it. An
application only names in `audiences` the services that may know it.

What was encrypted and cannot be read is refused, and is in the log and in the measures: it is never taken for
something that does not exist.

## After a leak

`vps_auth.admin replace-keys --end-everything` replaces the keys that sign, and ends every session, token,
personal token, link and request of everybody, all of it or nothing. The applications are told. Everybody signs
in again. Without the option, it only refuses what was signed before. When it ends with an error, nothing was
done: run it again.

When the database leaked with the encryption key, put a new key first in its file. The secrets of the
authenticators are then known too: `vps_auth.admin reset-factors` for each account that has one, and a new
password for everybody.

## The console

Who holds [the console](accounts-console.md) decides who signs in to what. It is the part to rob.

| Who | What they try | What stops them | What remains |
| --- | --- | --- | --- |
| Anybody on the Internet | to reach it | a port of its own, off by default; the public gateway accepts the namespace of the accounts for their own name only, and the console only answers to its own | the label `public-gateway: allowed` given to this namespace, and a route: the sign-in and the second factor are then what is left |
| Another site, open in the browser of an administrator | to change something | the origin of each form and a value that ends with the session; cookies `__Host-`; no page can be put in a frame; the name in the request, against an address that changes under a page | |
| Who writes in a field: the name of an application, an address | to run a script, or a formula in the export | everything is escaped, scripts are refused by the policy of the page, and a cell that begins like a formula is made text | |
| Who has the password of an administrator | to enter | the second factor, asked at each new sign-in | an administrator who gives their code to a false page. A passkey does not |
| Who finds the browser of an administrator open | to change something | a sign-in of less than 10 minutes, and 30 minutes without a request end the session; 300 searches in an hour, counted for this session only | they read the list of the people and the log |
| Who may add an application | to give it the name of another one, for the page that people accept | a name is taken once, whatever its case, its width or its accents, and has a letter or a digit that is seen; the page shows the host where the person goes | letters of another alphabet that look the same: the host is what tells |
| Two administrators at the same time | to undo each other without knowing | one change at a time, and an older page changes nothing | |

**A robbed administrator**, with the second factor and a recent sign-in, can in an hour make 100 changes: add an
application, replace secrets, give roles, remove the second factors and the former addresses of people, disable
accounts, also the ones of the other administrators, and read the addresses and the log. They cannot:

- make an administrator, nor remove the second factor of one;
- read a password, a secret that exists, or a token, nor act in the name of somebody;
- add an application that nobody is asked about, or an address that the service calls, outside of our own hosts;
- change the applications of the settings;
- do it in silence: every administrator gets an email, before their account is disabled too, and the log and the
  output of the service keep the line.

To put it back: `vps_auth.admin sign-out` and `reset-factors` on the account, `enable` on the others, then the log
of that hour says what to undo.

## A limit that some people share

A network of IPv6 that is a /64 counts for one address, and its /48 for ten. Many hosts rent a whole /48 to one
customer, who has 65536 times the first limit: without the second one, guessing has no end. Some providers put
many people in the same /48: one of them can use up the limit of the others for 15 minutes. They still have a
passkey, and a browser that is known: it signs in and asks for emails with limits of its own. A larger limit gives as much to who guesses; a smaller one
closes more neighbours.

## Weaker than a well known server

- Few people have read this code, it has served nobody yet, and no outside pentest was done.
- Passwords are not compared with the lists of leaked ones: only the easiest are refused.
- The first sign-in of a new browser is told, not stopped: without a second factor, a password is enough.
- The program of a device is only known by the name that it gives: another one can use the same.
- The metadata of the passkeys is not checked: a device that lies about how it works is accepted.
- An application proves who it is by a secret, not by a key or a certificate.
