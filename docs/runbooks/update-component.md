# Update a component

**First: read the table of what to take care of, in [Upgrade a component](../operations/extend.md#upgrade-a-component).**

| | |
| --- | --- |
| Identifier | `RB-update-component` |
| Use it when | [a pipeline proposes a release](../operations/updates.md#the-kubernetes-components), and has done the steps 1 to 3. Or by hand, when you need another one |
| Who, access | the owner, with the repository and the right to approve |
| Pipeline | by hand: a commit, then the usual path |
| Impact | the service restarts. All the network for `cilium`, the database for `postgresql` |
| Duration | about 30 minutes to [deploy](go-back.md), and the time of the tests before |
| Last verified | the deployment of new versions of the api, the page, Alloy and Grafana on 24 December 2026 |

## Check first

- What runs: [the table of the components](../reference/components/index.md).
- The notes of every release between the two, for what changes in the format of the data. For these, a return is not
  possible: `postgresql`, `openbao`, `loki`, `prometheus`.
- The copies of the data are [off in production until somebody turns them on](../operations/backup.md#turn-it-on). Before
  a new major version of PostgreSQL or of OpenBao, they must be on, and the last one must pass a restoration with
  `--dry-run`.

## Steps

1. Change the tag **and** the digest, in one commit: `fix(kubernetes): update <component> to <version>`.
2. Run the tests of this component in the VM: `uv run pytest --target development tests/<component>`. The ci runs them
   too, with the ones of the components that need it.
3. Write the reference pages again: `uv run --only-group docs scripts/docs-reference.py`.
4. [Merge and approve](../operations/deploy.md#merge-and-approve) the deployment.

## It worked when

The apply is a success, and the program says its new version in its logs.

## Go back

[Go back to an earlier version](go-back.md), unless the format of its data changed. Cilium, the api, the page and the
worker return by themselves when their new version does not start.

## If it fails

[Flux is not ready](alert-flux-not-ready.md), then [A pod restarts](pod-restarts.md).
