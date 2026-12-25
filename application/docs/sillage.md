# Sillage

*Sillage* is the French word for the wake of a boat: what a version leaves behind it once it has
shipped.

A small software vendor sends the list of components (the SBOM) of each version that its
customers run. Every night, Sillage compares them with the vulnerabilities published by
[OSV](https://osv.dev), says **what changed since yesterday and for which shipped versions**, and
keeps a dated log of what the vendor decided about each one.

This is a proposal. It is not deployed, and the check is off by default in the chart.

## The problem, and for whom

A vendor of 2 to 50 people ships software that customers install: a kiosk, an agent, a plug-in,
an on-premise server. Its repository is up to date, and its scanner is green. But three customers
still run 1.0, eleven run 1.4, and nobody knows which of these became vulnerable last week. When a
customer asks, somebody rebuilds the answer by hand, and answers something else six months later.

The European Cyber Resilience Act makes this a duty for products with digital elements:

- since 11 September 2026, a manufacturer reports an actively exploited vulnerability within 24
  hours, with details within 72 hours
  ([European Commission](https://digital-strategy.ec.europa.eu/en/policies/cra-reporting));
- from 11 December 2027, the whole act applies.

What we know of the demand:

- In [the 2026 study of ENISA on SBOMs](https://www.enisa.europa.eu/publications/sbom-adoption-state-of-play-2026),
  78% of the organisations had started, but only 25% used SBOMs broadly and 9% said that they
  were mature. 35% found that matching them with vulnerabilities is quite challenging, and 23%
  extremely. 76% found it critical or important to receive the status of vulnerabilities from
  their suppliers. The organisations that answer such a study are not typical small vendors.
- Nobody was interviewed for this proposal. That small vendors want it, and would pay, is a guess.

## What exists

Prices were read in December 2026.

| Product | Price | Compared with Sillage |
| --- | --- | --- |
| [Dependency-Track](https://dependencytrack.org) | free, to host | complete, with an audit trail and VEX; its API server [asks for 2 GB of memory at least and recommends 8 GB](https://docs.dependencytrack.org/getting-started/deploy-docker/) |
| [ReARM](https://github.com/relizaio/rearm) | open source (AGPL), and hosted | **the closest**: SBOM and VEX by release, but a whole release platform to install, with Dependency-Track |
| [sbomify](https://sbomify.com/pricing/) | free, then $159 to $199 a month | stores and shares SBOMs, has releases, open source |
| [Verimu](https://verimu.com/pricing) | €0, €49 or €149 a month | made for the act, starts from repositories |
| CRA-Ready | about $99 a month for 3 repositories (*not verified*: read in search results only) | made for the act, starts from repositories |
| Snyk, GitHub, GitLab | often already paid | look at the code of today, not at what customers run |

What is different here:

- **The unit is the version sold**, with the day it shipped, the end of its support and how many
  customers run it. "Known when we shipped" and "published since" are told apart.
- **The first sentence is the change**, not a list of 400 lines.
- **A decision is a line of a log.** It is never rewritten, only followed by another one, and it
  can answer for all the vulnerabilities of one component and several versions at once.
- **No account**, and nothing to install.

None of these is a barrier: a competitor could copy them in a few weeks.

## What the first version does

- Reads CycloneDX and SPDX 2 files in JSON, up to 5 MB and 5,000 components, from the page or from
  a pipeline, with a token that can only send versions of one product.
- Checks 13 kinds of packages: npm, PyPI, Maven, Go, crates.io, NuGet, RubyGems, Packagist, Hex,
  Pub, CRAN, Hackage and Swift. The other components, such as Debian packages, are **listed as not
  checked**, never as safe.
- Tells the severity with its source: the database that published it, or the computation of its
  CVSS vector.
- Exports the decisions as a CycloneDX VEX document, and as a report to print.
- Opens an example made of real packages of an invented product, labelled everywhere.

It does not tell which vulnerabilities are exploited, does not read the code, and does not notify
anybody. **It does not make a product compliant**, and says so in the page and in the report.

### The data

- The secret link opens a space. It holds 256 random bits, after the `#` of the address: a browser
  sends that part to no server. The database only keeps its SHA-256. Whoever has the link can do
  everything, and a lost link cannot be found again: it can be replaced from the space.
- The file is read, then forgotten: only the names and the versions of the components stay. No
  address, no e-mail, no cookie. The signature of a decision is optional.
- OSV, a service of Google, receives the names and the versions of public packages, and nothing
  that names the vendor. The packages that start with a private prefix of the product are never
  sent, as long as the prefix is given before or with the file.
- A space that nobody uses for 365 days is deleted, and *Delete the space* erases it at once.
- Each database of OSV [has its licence](https://google.github.io/osv.dev/data/). They are credited
  next to each vulnerability, and the text of a source whose licence is unknown is not kept.

## Try it

It needs what [the README](../README.md#development) lists. In `application`, each command in its
own terminal:

```sh
make install
make run-postgresql   # needs Docker, or give the DATABASE_URL of another PostgreSQL
make migrate
make run-redis        # needs Docker, or give the REDIS_URL of another Redis
make run-api
OSV_ENABLED=true make run-run
make run-web          # http://localhost:5173
```

*Open the example* shows three versions; their first check takes about half a minute. To send a
version of your own from a terminal, create a token in *Settings and CI*, then:

```sh
npx @cyclonedx/cyclonedx-npm --omit dev --output-file sbom.json
curl --fail-with-body --request PUT --header "Authorization: Bearer $SILLAGE_TOKEN" \
  --data-binary @sbom.json http://127.0.0.1:8000/api/sillage/push/1.0.0
```

In the cluster, the worker needs `database.enabled` and `osv.enabled` in the values of its chart.
The second one also opens the only way out of its network policy, to `api.osv.dev`.

## How it works

The api and the worker only share the database. The api writes that a version waits, the worker
looks every 5 seconds, and asks OSV by batches, once per component whatever the number of versions
that have it. Each night after 01:00 UTC, it checks everything again. When OSV does not answer, the
page says so and keeps the last answer, and the worker tries again 5 minutes later.

OSV states no limit of requests, and no guarantee either.

Measured on a laptop, with a version of 5,000 components and the real OSV:

| | |
| --- | --- |
| upload | 0.5 s |
| first check | 96 s |
| reading the version, the space, the changes | 0.04 s, 0.12 s, 0.05 s |
| memory of the api, at most | 103 MB (its chart allows 256 MiB) |
| memory of the worker, at most | 88 MB for each of its two processes (its chart allows 256 MiB) |

Its limits: 20 products, 200 versions and 100,000 components by space, 5,000 spaces and 3,000,000
components in all. The limits of requests are counted in the memory of each api, so two replicas
allow twice as much.

## What next

1. Say which vulnerabilities are actively exploited, from the public lists of CISA and ENISA: it is
   what the act asks to report, and the best reason to open the page in a hurry.
2. Send a message when something changes. Without it, somebody must think of coming back.
3. Publish the state of a version at an address that a customer can read.
4. Check system packages, for the vendors who ship an image.

## Money

A free space for one product, and about €29 a month for several products, the messages and the
public page. That price is a guess, below the competitors above. The hosted service would cost
little: it fits on a small shared server.

## Why it could fail

- **The free tools are good.** A vendor with somebody technical installs Dependency-Track, and one
  that already pays Snyk or GitHub will ask why there is one more page.
- **The day after is the hard part.** Three old versions of one library gave 40 vulnerabilities in
  the example. Showing them well does not decide for the vendor.
- **Small vendors may do nothing** until a customer or an authority asks, and then buy advice
  rather than a tool.
- **An SBOM of an old version is hard to make** when the vendor has lost its lock file. The past is
  where Sillage helps most, and where the data is missing.
- **It depends on OSV**: a false negative there is a false negative here.
- **A link without an account** is easy to try, and hard to sell to a security team, which will ask
  for accounts and rights.

The cheapest test needs no more code: take the SBOM of the oldest version still in use at ten
vendors, send them the report, and see how many ask for the next one.
