# The server is compromised

**First: stop it, and keep its disk. In the control panel of OVHcloud, choose *Reboot in rescue mode*. The site stops,
and so does whoever is inside.**

| | |
| --- | --- |
| Identifier | `RB-compromised-server` |
| Use it when | a process, an account, a login or a connection that nobody can explain. In doubt, [look](#check-first) for 10 minutes, no more |
| Who, access | the owner, with the control panel of OVHcloud |
| Pipeline | by hand: the control panel of OVHcloud, and decisions |
| Impact | everything stops, until the server is rebuilt |
| Duration | one to two days, estimated: a new authority, new keys, and the [rebuilding](../continuity/disaster-recovery.md#1-the-server-is-lost) |
| Last verified | never |

## Check first

```sh
last -a | head -20; sudo journalctl -u ssh --since -7d | grep Accepted | tail -20
sudo ss -tupn state established | head -30
cat ~/.ssh/authorized_keys; sudo ls -la /root/.ssh /etc/cron.d /etc/systemd/system
kubectl get pods --all-namespaces --sort-by=.metadata.creationTimestamp | tail -10
ssh vpn@<server> list                    # from your computer
```

The pipelines also connect, from addresses of GitHub that change: compare the times with `gh run list`.

## Steps

1. Stop the server as above, or with *Stop* if you do not need its disk. Copy what you want to study from the
   [rescue mode](ssh-lost.md#rescue-mode).
2. Write down what you saw, with the times. Do not run its programs again.
3. Consider that everything the server held is known:

    | It held | What to do | Why |
    | --- | --- | --- |
    | the intermediate of step-ca, for two years | **a new root**, not only a new intermediate | an internal certificate cannot be revoked: the old intermediate stays accepted by whoever trusts the root |
    | `seal.key` and the data of OpenBao | [new key](rotate-seal-key.md), and a new value for each secret, at its provider | |
    | the authority and the keys of the VPN | do not restore them: create each device again | |
    | the key of the public certificate | ask for a new one, then revoke the old one at Let's Encrypt | |
    | the database | tell the persons concerned if it holds their data. The law may give a short delay: ask a professional | |
    | the public half of your SSH key | nothing | it opens nothing |

    The server holds **none** of these: the credentials of GitHub and of OVHcloud, the GPG key, the root of the
    authority. Check them anyway if you used `ssh -A`, or typed a secret in a shell of the server.

4. Rebuild on a reinstalled server, never on the old system:
   [PRA, the server is lost](../continuity/disaster-recovery.md#1-the-server-is-lost). For step-ca and OpenBao, first
   move away their two directories of `~/.local/share/goabonga-vps/`, so that the scripts make new keys.
5. Look for the way in **before** you open the new one: `git log` of the last deployments, the versions of what
   listens, the vulnerabilities published since.

## It worked when

The checks of the PRA pass, and the way in is known and closed.

## Go back

None: do not start the old system again.

## If it fails

If you do not find the way in, ask a professional before you put real data on the new server.
