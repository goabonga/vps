# When the accounts are attacked

The provider notices some attacks by itself, tightens its limits, and loosens them when it is over. No account
is locked, and nobody is banned. What it looks at is in
[The accounts](../reference/accounts.md#the-signs-of-an-attack). The state is in the log, in the
audit log and in the metrics, and [an alert](../runbooks/index.md#which-alert-is-it) starts.

## What to look at

The dashboard **Accounts** of [Grafana](../reference/components/grafana.md#dashboards) shows the sign-ins and the refusals,
the attacks that last, and the places that are left. Then read the log:

```sh
kubectl -n auth logs deployment/auth -c auth | grep attack-
```

One line `attack-began` when it begins, one `attack-ended` when it ends, with the sign in `detail`. In the audit
log, the same line has the account, or the first address, when the sign is about one. The metric
`vps_auth_attacks` has the number of attacks that last, by sign.

| Sign | What to do |
| --- | --- |
| `account-guessed` | nothing in a hurry: the person was told by email. If they have no second factor, ask them to add one |
| `list-tried`, `wrong-sign-ins` | look at the lines `sign-in` of the same time, from addresses that nobody expects. `sign-out <email>` ends the sessions of an account, and `disable <email>` closes it |
| `password-known` | the person was told. Reach them in another way: they must choose a new password. Until then, `sign-out` ends the sessions |
| `many-emails` | the server of emails may refuse the next ones. `sign_up: "false"` [closes the sign-up](accounts.md#turn-the-sign-in-of-the-page-on) |
| `many-device-codes` | nothing else than the limits. An application without `device` has none of these codes |
| `client-errors` | first look for an application whose secret is not the right one any more. Otherwise, somebody guesses |
| `tokens-reused` | an application that sends twice the same request, or a stolen token. What was given is already ended. Look at the `client` of the lines `token-reused` |
| `crowd` | too many requests: see below |
| `slow-database` | look at PostgreSQL: its memory, its disk, what it runs |

The commands are the ones of `python -m vps_auth.admin`, in the container.

## Too many requests

Who has signed in before, and the applications, have places of their own. New people may be refused, with a status
503 or 429. The service cannot do more against thousands of addresses: a filter in front must. The metrics
`vps_auth_free_places` and `vps_auth_waiting` say which line is full, and `vps_auth_events` counts `crowded`, who
found no place, and `too-many-at-once`, who took too many alone.

## After a restart

The counts of the attacks are in the memory of the process: a restart forgets them, and an attack that goes on
begins again in the log. The limits are in PostgreSQL, and stay.
