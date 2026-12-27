# Your computer is lost or compromised

**First, from another computer that you trust: the GitHub account, then the OVHcloud account. New password, second factor,
close every session.**

| | |
| --- | --- |
| Identifier | `RB-compromised-computer` |
| Use it when | the computer of the owner is stolen, lost, or ran something hostile |
| Who, access | the owner, with the second factors and the [private sheet](../continuity/private-sheet.md) |
| Pipeline | by hand: nothing that the computer reached can be trusted, GitHub neither |
| Impact | none for the visitors, if nobody uses what it held |
| Duration | a day, estimated |
| Last verified | never |

An encrypted disk that was off when it was stolen gives you days. An open session, or a hostile program, gives you
minutes: go fast through steps 1 and 2.

## Check first

What this computer held, and what protects each one:

| It held | Protected by |
| --- | --- |
| `infra/.env`: it reads every state, with the credentials of every pipeline | nothing but the disk |
| `~/.local/share/goabonga-vps/openbao/`: `seal.key`, `recovery.key` | nothing but the disk |
| `~/.local/share/goabonga-vps/backup/`: the key that reads every copy of the database, and an access to the buckets | nothing but the disk |
| `~/.local/share/goabonga-vps/step-ca/`: the root | its password |
| `~/.ssh/ovh_vps` | its passphrase, if you gave one |
| the GPG key | its passphrase |
| the login of `gh`, the sessions of the browser | nothing but the disk |
| profiles of the VPN | nothing but the disk |
| the store of `pass`, if the [secrets are copied in it](../operations/local-secrets.md#copy-to-pass) | the passphrase of its GPG key |

## Steps

1. GitHub and OVHcloud: change the passwords, close the sessions, delete the tokens and the keys of this computer.
2. Close the server to it. With a copy of the SSH key: [rotate it](rotate-ssh-key.md), and remove the devices of the
   [VPN](vpn.md). Without a copy: the [rescue mode](ssh-lost.md#rescue-mode).
3. Replace [all the credentials of OVHcloud](rotate-ovhcloud-credentials.md), then
   [the GPG key](rotate-gpg-key.md) and [the token](rotate-github-token.md).
4. [The seal key](rotate-seal-key.md) of OpenBao. If the directory `backup/production` was there, its key and its access go
   together, and whoever has both reads the database as it was up to 35 days ago:
    - [renew the credential `restore` of the backups](../operations/ovhcloud.md#renew-the-credentials) at once: this closes
      the buckets;
    - move `postgresql.key` and `postgresql.crt` away, and call `scripts/backup.py init production` as in
      [Turn it on](../operations/backup.md#turn-it-on): it makes a new key. Keep the old key in the safe place for 35 days:
      only it reads the copies made before.
5. The root of step-ca: if its password was strong and not on this computer, it can wait for a planned change.
   Otherwise make a new authority, at the end of [Internal certificates](internal-authority.md#if-it-fails).
6. If the computer ran something hostile while you used it, look at [the server](compromised-server.md#check-first)
   and at [GitHub](compromised-github.md#steps) too. Install the computer again: do not clean it.

## It worked when

The old keys are refused everywhere, a plan of each layer is a success, and the copies of your safe place hold the
**new** keys: [`scripts/local-secrets.py check`](../operations/local-secrets.md#check-a-copy) says it.

## Go back

None.

## If it fails

Without the second factors nor their recovery codes, only the support of GitHub and of OVHcloud can give the accounts back,
in a time that nobody can promise. This is why the codes belong in the [envelope](../continuity/private-sheet.md).
