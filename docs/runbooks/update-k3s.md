# Update k3s

**First: which version runs, and which one do you want? One minor version at a time, never backwards.**

```sh
ssh -i ~/.ssh/ovh_vps ubuntu@<server> k3s --version
```

| | |
| --- | --- |
| Identifier | `RB-update-k3s` |
| Use it when | [a pipeline proposes a release](../operations/updates.md#the-programs-of-the-roles), and has done the steps 1 and 3 with its tests. Or by hand, when a [release of k3s](https://github.com/k3s-io/k3s/releases) corrects a vulnerability, or yours is not maintained anymore |
| Who, access | the owner, with the repository and the right to approve |
| Pipeline | by hand: a commit, then the usual path. The copy before it holds every secret of the cluster |
| Impact | the API of the cluster stops for less than a minute, estimated. The containers go on |
| Duration | about an hour with the tests, estimated. The apply of Ansible took 9 minutes on 24 December 2026 |
| Last verified | that the role installs a version, and changes nothing the second time: `tests/k3s`. `tests/k3s/test_upgrade.py` updates a small cluster that holds data. Never done on the server |

## Check first

- The notes of the release, and the versions of Kubernetes that Cilium supports.
- **A copy of the state of the cluster.** Without it, there is no way back. This stops the API for some seconds:

    ```sh
    ssh -i ~/.ssh/ovh_vps ubuntu@<server>
    sudo systemctl stop k3s
    sudo tar -C /var/lib/rancher/k3s/server -czf /root/k3s-before.tar.gz db token cred tls
    sudo systemctl start k3s
    ```

    It holds every secret of the cluster: leave it readable by root only, and delete it a week later.

## Steps

1. Change `k3s_version` and `k3s_checksum` in `roles/k3s/defaults/main.yml`. The second one is the line `k3s` of the file
   `sha256sum-amd64.txt` of the release.
2. Try it in the VM, from the version that runs in production:

    ```sh
    scripts/install-collection.sh local
    uv run ansible-playbook -i inventories/development goabonga.vps.site
    ```

3. Commit as `feat(k3s): update k3s to <version>`, or `fix(k3s)` for a correction, and open the pull request.
4. [Merge and approve](../operations/deploy.md#merge-and-approve) the Ansible deployment that follows.

## It worked when

`kubectl get nodes` shows `Ready` and the new version, and the [three addresses](site-or-api-down.md) answer.

## Go back

Kubernetes does not support a return to an earlier version on the same data. So put back the version **and** the copy:
undo the commit as in [Go back](go-back.md), and before you approve the deployment, stop k3s, move
`/var/lib/rancher/k3s/server/db` away, extract the copy in `/var/lib/rancher/k3s/server`. What was changed in the cluster
since the copy is lost. Never tried.

## If it fails

`sudo journalctl -u k3s --since -15min`. While k3s does not start, the containers keep running, but nothing is repaired
nor renewed: **the internal certificates last 8 hours at least**, so there is time to think.
