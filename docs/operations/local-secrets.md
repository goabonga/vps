# Copy the local secrets

Some secrets only exist on your computer. `scripts/local-secrets.py` copies them to a USB stick or to
[pass](https://www.passwordstore.org), and puts them back on another computer. It never prints one. Its options are
in [Scripts](../reference/scripts.md#local-secretspy).

**The USB stick is the copy that starts from nothing**: it only needs `gpg` and a passphrase. pass is handy on a
computer that works, but it needs a GPG key that must come from somewhere else.

## What is copied

`scripts/local-secrets.py list` shows it, with what is missing. It reads no secret.

| In the copy | On your computer |
| --- | --- |
| `<env>/step-ca/`, `<env>/openbao/`, `<env>/backup/` | `~/.local/share/goabonga-vps/<program>/<env>/` |
| `production/infra/env` | `infra/.env`, in the repository |
| `production/ssh/ovh_vps`, and `ovh_vps.ci` if the pipelines have their own key | `~/.ssh/` |
| `production/ssh/known_hosts` | the lines of the server in `~/.ssh/known_hosts` |
| `production/signing-key.asc` | the key of `inventories/signing-key.asc`, in your keyring. It keeps its own passphrase |
| `production/vpn.tar` | nowhere: it comes from the server, with `--vpn` |
| `development/ssh/` | `.dev/ssh/`, the key of the development VM |

Nothing else is taken: neither your other SSH keys, nor the rest of your keyring. A file that is next to the keys
and that the inventory does not know, such as an old key, is named and left.

**Not in it**, to keep in your password manager: the password of the root of step-ca, the passphrases, the one of
the copy too, and the logins with their recovery codes. The login of `gh` is made again with `gh auth login`.

## Copy to a USB stick

```sh
export VPS_HOST=<server>          # for its line of known_hosts, and for --vpn
scripts/local-secrets.py export /run/media/$USER/<stick> --vpn
```

`gpg` asks for a passphrase, then once more to open the file that was written. Take a long one that you do not use
elsewhere, and **do not keep it with the stick**. When the keyring is locked, `gpg` also asks for the passphrase of the
key that signs. Without `--vpn`, the command does not use the network.

Each call makes a new file, `goabonga-vps-<time>.tar.gpg`. After a key is replaced, make a new copy and delete the old
ones. One exception: keep for 35 days the copy that has the previous `postgresql.key`, which alone reads the
[copies of the database](backup.md) made before.

## Copy to pass

```sh
scripts/local-secrets.py export pass
```

One entry for each file, under `goabonga-vps/`. Before you rely on it:

- **The GPG key that opens pass must also be somewhere else.** The script names it. When it is the key that signs,
  the script does not put it in pass: only the USB stick has it.
- **A store with a Git remote leaves your computer**, and its history keeps each entry for good, even once deleted.
  Whoever gets the GPG key later reads the old ones too. The names of the entries are not encrypted. The script stops
  when it finds a remote, unless you give `--allow-remote`. It does not see another way to copy the store, such as
  a synchronized directory.
- When an entry differs, nothing is written without `--replace`, which keeps the previous one under
  `goabonga-vps/replaced/<time>/`.

## On a new computer

1. Install the [tools](../start/tools.md), and clone the repository.
2. From its root:

    ```sh
    scripts/local-secrets.py import /run/media/$USER/<stick>/<file>
    ```

    or `import pass`, once the store and its GPG key are there.

3. If the old computer is lost or stolen, replace every key: see
   [Your computer is lost or compromised](../runbooks/compromised-computer.md).

Everything is checked before the first file is written. A file that is already there with another content stops it:
`--replace` replaces it, and keeps the previous one, in clear, in `~/.local/share/goabonga-vps/replaced/<time>/`. If it
stops in the middle, it says what it did. Call it again: what is already there does not change.

An import trusts who made the copy. For the stick, it is whoever knows the passphrase. For pass, it is whoever can write
in the store, since anybody can encrypt for a public key.

## Check a copy

Each year, and after each new copy:

```sh
scripts/local-secrets.py check /run/media/$USER/<stick>/<file>      # or: check pass
```

It opens the copy, compares it with this computer, and changes nothing. It ends with 0 when they are the same, and 3
when something required is missing or something differs. It does not compare the files of the VPN, and only compares
the fingerprint of the key that signs.

## Without the script

The file is a `tar` in the format of OpenPGP (AES-256, with a key made from the passphrase by a salted and
iterated SHA-512). Any `gpg` opens it. In memory, so that nothing stays on a disk:

```sh
umask 077
mkdir /dev/shm/opened
gpg --decrypt <file> | tar -x -C /dev/shm/opened
cat /dev/shm/opened/README        # says where each file goes
```

Put `signing-key.asc` back with `gpg --import`, add the lines of `known_hosts` to yours, copy the others, then
`rm -r /dev/shm/opened`. For an entry of pass: `pass show goabonga-vps/<name> > <file>`.

`gpg` rather than `age`: it is already needed to sign the commits, it is in every Linux distribution, and its format is a
public standard, [RFC 4880](https://www.rfc-editor.org/rfc/rfc4880).

## Put the VPN back

The files of the VPN go from the copy to the server, without a stop on your computer. On a new server, before Ansible,
which only makes the keys that are missing. **Not verified**:

```sh
gpg --decrypt <file> | tar -xO production/vpn.tar |
  ssh -i ~/.ssh/ovh_vps ubuntu@<server> 'sudo mkdir -p /etc/openvpn && sudo tar -C /etc/openvpn -x'
```
