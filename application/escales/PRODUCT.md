# Escales

Paste a Docker Compose file, get the safe route from the versions you run to the current ones:
where to stop, what to back up, which variable to rename, in which order across applications.
Every step shows the sentence of the official page that says it.

*Escale* is the French word for a port of call. No software of that name was found in a quick search; this is
not a trademark search.

## The problem, and for whom

Somebody who hosts Nextcloud, Immich or GitLab for a family, a club or a small company is
often several versions late. Many tools say that a new version exists. The way there is spread
over the release notes of each version, and a wrong step can cost the data:

- Nextcloud [skips no major version](https://docs.nextcloud.com/server/35/admin_manual/maintenance/upgrade.html).
- GitLab has [required stops](https://docs.gitlab.com/update/upgrade_paths/).
- Immich 4, announced on 2026-12-17, wants VectorChord 0.4 in its database first
  ([migration guide](https://immich.app/blog/v4-migration)).
- PostgreSQL does not start on the data of [another major version](https://www.postgresql.org/docs/current/upgrading.html).

These four pages were read on 2026-12-24. How many people would use a tool for it is **not
verified**: nobody was interviewed.

## What exists

| Tool | What it does | Price |
| --- | --- | --- |
| [Palier](https://github.com/kOlapsis/palier) | **The closest one.** An AI reads the release notes of every version in between, makes a plan with quotes, and applies it through the Docker socket with restore points. | Open source (Apache-2.0), and an AI key in practice |
| [GitLab Upgrade Path](https://gitlab-com.gitlab.io/support/toolbox/upgrade-path/) | The stops of GitLab, and only of GitLab | Free |
| [bum.pt](https://bum.pt/) | Follows versions and vulnerabilities; its page shows no steps between versions | Free up to 25 items, then $555 a year |
| [newreleases.io](https://newreleases.io/pricing) | Tells about new releases | Free |
| Renovate, Diun, What's Up Docker | Tell about a new version, or change the tag | Not verified |

The idea started from "nobody does this across applications". That is no longer true: Palier
appeared in November 2026.

## What is different

- **Nothing to install, nothing to trust with the server.** Palier needs the Docker socket;
  this is a page, and the person makes each step.
- **The rules are data that can be reviewed**: a file for each application, with a source, a
  quote and a date for every rule. A test checks the format and a command checks that the
  quotes are still on their pages. The same question always has the same answer.
- **It says "unknown"**: outside of the versions whose notes were read, there is no route.
- **The file stays in the browser.** It holds passwords. Only the names and tags of the
  recognised images leave the page, which shows them first.

Palier covers any application, at once, and does the work. Escales covers eleven.

## What the first version does

- Appwrite, authentik, GitLab, Grafana, Immich and its database, Mastodon, MongoDB, Nextcloud,
  Paperless-ngx and PostgreSQL. MariaDB, MySQL and Redis are recognised, without a route.
- Orders the steps of several services when one needs a version of another, and warns when it
  cannot satisfy both.
- A checklist to tick, with the commands and the names of the file, to export in Markdown.
- A saved route behind a secret link (256 random bits, only their hash is stored). It holds the
  images, the versions and the ticks. It is deleted on demand, or 180 days after the last visit.
- A daily task that looks for new releases on a fixed list of official sources. A new line of
  releases is announced as one whose notes are not in the rules yet. It never writes a rule.

It is made for a plain Docker installation: no cluster, no high availability.

**The rules were read and written by an AI agent**, then their quotes were compared with the
pages by a program. No person has reviewed them, and no upgrade was run for real.

## Try it

```sh
cd application
make install
make run-postgresql       # in its own terminal, needs Docker
make migrate
CORS_ORIGINS=http://127.0.0.1:8001 make run-api            # in its own terminal
API_URL=http://127.0.0.1:8000 make run-ssr                 # in its own terminal
```

Open <http://127.0.0.1:8001> and choose the example. Without PostgreSQL the routes still work,
but cannot be saved. The daily tasks need Redis (`make run-redis`) and the worker with
`--beat`; in the cluster they are off until `escales.enabled` of the chart of the worker.

Measured on a development machine: 75 MB for the api, 36 MB for the ssr, 128 MB for the worker
with its schedule, about 25 ms of computation for each service of a route.

## What comes next

1. Let a person who knows each application review its file, then run real upgrades in a test.
2. Ask ten people who host their own services to bring their file.
3. More applications, chosen by what is pasted and not covered. Counting it would send names
   that the page now keeps: it needs a button that asks first.
4. Publish the rules alone, so that Palier and others can use them and correct them.

## How it could earn money

Not from the page: the people who need it most expect it to be free. Perhaps from companies
that host services for clients, for a private stack that is followed all year and an API, or
from the makers of update tools who would pay for reviewed rules. None of it is verified.

## Risks, and why it could fail

- **The rules get old, and somebody has to read.** Each new release of eleven
  applications asks for a reading. Without contributors the data dies. This is
  the most likely end.
- **AI does it well enough.** Palier, or a chat with the release notes, covers every
  application with no dataset. The answer here is sure, but narrow.
- **People need it twice a year**, and forget the page in between.
- **A wrong rule destroys data.** The quote, the backup and the date reduce the risk, they do
  not remove it.
