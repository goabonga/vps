# Greffier

A public, signed register of the commits that the tags of popular GitHub Actions point to, and of
when they move. In French, a *greffier* is the clerk who keeps the records of a court.

## The problem

`uses: owner/action@v1.2.3` runs whatever the tag points to today, and the owner of the repository,
or whoever took their account, can move it. GitHub shows where a tag points now, not where it
pointed yesterday.

- March 19, 2026: 76 of the 77 tags of `aquasecurity/trivy-action`, and the 7 of `setup-trivy`, were
  moved to malicious commits, for about 12 hours
  ([advisory](https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23);
  [Socket](https://socket.dev/blog/trivy-under-attack-again-github-actions-compromise) and
  [Snyk](https://snyk.io/articles/trivy-github-actions-supply-chain-compromise/) count 75 of 76).
- May 18, 2026: every tag of `actions-cool/issues-helper`, and 15 of `maintain-one-comment`
  ([The Hacker News](https://thehackernews.com/2026/05/github-actions-supply-chain-attack.html)).
  In September the two repositories
  [came back with the malicious tags](https://thehackernews.com/2026/09/compromised-github-actions-came-back.html).
  *Not verified: only the summaries of a search engine were read.*
- June 24, 2026: 15 or 16 tags of `codfish/semantic-release-action`
  ([Aikido](https://www.aikido.dev/blog/compromised-github-action-codfish-steals-secrets)).

After each one, the same question: which commit did my job run that day?

## For whom

- Who answers an incident: "what did this tag point to on that date?", with a proof.
- Who maintains workflows: does what I use move, and what is the full commit to write instead?
- Researchers, and tools that need the history as data.

## What exists

| | What it does | Price | What it leaves |
| --- | --- | --- | --- |
| [StepSecurity](https://www.stepsecurity.io/blog/suspicious-tag-movement-in-aws-github-action) | watches the tags of more than 3,000 actions, every few minutes | "Enterprise Tier"; [Enterprise](https://www.stepsecurity.io/pricing) is $16 a month for each developer | the page mentions no public history |
| [Lockfiles of GitHub](https://blog.github.com/changelog/2026-10-28-github-actions-workflow-lockfiles-are-generally-available/) | write the commits that a workflow uses | in every plan, Free too | no history, only for who adopts them |
| Commits written by hand, kept by Dependabot or Renovate | the same | free | the same |
| [gittuf](https://nesbitt.io/2026/06/04/gittuf-a-signed-log-for-git-refs.html) | a signed log inside a repository | free, alpha | each owner must adopt it |

No public history of these tags was found. That is the result of a few searches, not a proof.

What is different here: the history is public, and **nobody has to trust the site**. Each
observation is a leaf of a Merkle tree ([RFC 6962](https://www.rfc-editor.org/rfc/rfc6962), as
Certificate Transparency) and its head is signed (Ed25519, the
[checkpoints and tiles](https://github.com/C2SP/C2SP) of the Go checksum database). Who keeps a copy
sees any change of the past, even one signed with the right key. And the history cannot be made
again later.

## The first version

- The worker reads the tags of 243 actions every hour, with one small git request each, without a
  key. `github.com` is the only host it calls. The list is a file, reviewed by pull request.
- It writes the first reading, then what is new, moved, deleted or back. Each round also holds the
  hash of all the tags, which proves what did *not* move.
- It tells the exact versions (`v1.2.3`), which should not move, from the floating ones (`v4`), made
  to move. It says "moved", never "compromised": most movements are legitimate.
- The page: a box to paste a workflow, read in the browser, which only sends the name and the
  version of the actions that are followed; a page for each action, with what a tag pointed to at a date;
  the last movements, an Atom feed, a badge.
- [`verify.py`](verify.py) copies the register and checks it, then checks it again offline.

**Personal data**: none is stored. The register holds public names of repositories and tags, for
ever: a line cannot be removed without breaking the proofs. The address of a visitor stays one
minute in the memory of the api, to limit the calls.

**Measured**, on a development computer: a round reads 20,494 tags in 3 minutes. The worker takes up to
93 MB, and its child 86 MB, part of it shared; the api 83 MB. The first round takes 13 MB of database. For
a year, 36 MB more: this comes from 876 rounds (a tenth of a year) replayed on the real tags with
invented changes, 47,000 a year. The real rate is not known yet: the first real hour saw no change.

## Try it

From `application/`, after `make install`, with the PostgreSQL and the Redis of `make run-postgresql`
and `make run-redis`:

```sh
make migrate
# Three days of invented movements, which the page announces as such...
uv run --all-packages python -m vps_run.greffier.demonstration
# ... or, in an empty database, the real tags: the first round takes 3 minutes.
GREFFIER_ENABLED=true make run-run

make run-api    # in another terminal
make run-web    # in another one: http://localhost:5173
```

Without `GREFFIER_SIGNING_KEY`, a temporary key signs, and the page says it. This makes a real
one: keep it, as a register cannot change its key yet.

```sh
uv run --all-packages python -m vps_run.greffier.note example.com/greffier
```

The register page shows the public key, and the command that checks everything:

```sh
uv run greffier/verify.py log copy --key KEY --from http://127.0.0.1:8000/api/greffier/log
```

In the cluster, `greffier.enabled` of the chart of the worker is off. It needs the database and a
secret with the key, and opens `github.com` to the worker.

## Next

1. Witnesses: other people who [sign the heads](https://c2sp.org/tlog-witness) that they saw. Until
   then the site could show two histories to two readers who never compare them.
2. Publish the public key and the heads somewhere else, such as a git repository.
3. A change of key, and a copy of the register out of the server.
4. A GitHub Action that checks the workflows of a repository; the reusable workflows and the
   actions that an action uses.

## Money

The register and its checks should stay free: they are worth something because everybody can use
them. What could be sold: alerts for private lists of actions, a report for an audit, an API with
a promise of service. A sponsor or a foundation is more likely. No one was asked.

## Risks

- **A wrong or missing reading.** One hour is long: a tag that moves and comes back between two
  rounds is not seen. The page gives the two readings around a movement, not its time.
- **GitHub** may slow down or refuse the requests. A failure is written, never taken for a deletion.
- **The key**: who steals it can sign another history; copies show it, but only if some exist.
- **A name next to "moved"** may be read as an accusation, hence the words.

## Why it could fail

- GitHub made most of the need disappear in October 2026: a workflow with a lockfile does not care
  about tags, and immutable releases stop the movement itself.
- The question matters a few days a year, and a security company answers it on its blog the same day.
- StepSecurity already has a longer history, of more actions. It can publish it whenever it wants.
- A proof that nobody checks is worth little, and few people run such a script.
- The history is worth little during the first year, when it must be kept with care anyway.
