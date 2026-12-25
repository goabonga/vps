# Accroc

*Accroc* is the French word for a snag, a small tear in a fabric.

A team says which operations and which fields it really uses of an API that belongs to somebody
else. When a new OpenAPI description of this API arrives, Accroc says **what breaks for this
team**, with the before and the after, and what the team may ignore, with the reason.

This is a proposal. It is not deployed.

## The problem, and for whom

A team of 2 to 15 developers depends on a few APIs: payment, delivery, billing, a partner. It uses
four operations of an API that has hundreds. Each new version comes with a long list of changes,
and nobody reads it. The team learns what mattered when something fails.

What we know:

- Changes are not announced as they should be. A
  [study of 3,075 web APIs](https://design.inf.usi.ch/sites/default/files/biblio/apiace-icwe2024.pdf)
  (Serbout and Pautasso, 2024) finds that at best 517 always raise their major version when they
  break something, and that 1,970 do not always tell it. 927 never broke anything.
- Marking an operation as deprecated does not say much either: in
  [271,111 APIs](https://conf.researchr.org/details/ecsa-2022/ecsa-2022-research-papers/9/To-deprecate-or-to-simply-drop-operations-An-empirical-study-on-the-evolution-of-a-l),
  5.2 % of the operations marked so were removed in the end.
- Even a careful provider only tells its own side. GitHub
  [lists what it calls breaking](https://docs.github.com/en/rest/about-the-rest-api/breaking-changes),
  and the addition of a value to a list is not in it. Code that knows four statuses thinks
  otherwise.
- Developers do complain:
  [this team](https://dev.to/kriisht/we-got-burned-by-silent-api-changes-twice-this-year-how-do-you-handle-this-17pl)
  was hit twice in a year, by a renamed field and by an answer that changed its shape. It is one
  testimony, not a measure.

Nobody was interviewed for this proposal.

### One measure

The two public descriptions of the Stripe API of April 2024 and of September 2026 were compared for
an imaginary team that creates customers and subscriptions, and lists invoices. Accroc says that 3
fields that it reads are gone (`paid` and `subscription` of an invoice, `current_period_end` of a
subscription), and that it may ignore at least 570 changes in these three operations and 614 other
operations. The three fields were checked by hand in the two files. Stripe is only an example here:
it documents these changes, and has nothing to do with this project.

## What exists

Prices were read in December 2026.

| Product | Price | Compared with Accroc |
| --- | --- | --- |
| [oasdiff](https://www.oasdiff.com/pricing) | free; $100 a month for approvals | the reference to compare two descriptions, with far more rules than Accroc. It can keep some paths only, not the fields that a client uses |
| [Breakwatch](https://awesome.ecosyste.ms/projects/github.com%2Fpyjeebz%2Fbreakwatch) | free (Apache 2.0) | **the closest idea**: a file says which consumer calls which operation. Not which fields, according to its presentation |
| [OpenAPI Consumer Breakage Gate](https://apify.com/quietrelay/openapi-consumer-breakage-gate.md) | from $0.05 a comparison | a list of operations to keep, not of fields |
| [PactFlow](https://pactflow.io/pricing/) | free for 2 integrations, then $127 a month | checks the contract that the tests of a client write against a description. Finer, but asks for these tests |
| [FlareCanary](https://flarecanary.com/) | free for 5 addresses, then $19 to $499 a month | calls the real API and sees what no description tells. It says what changed, not whom it touches |

What is different here:

- **The filter goes down to the field**, and to the values that the team sends.
- **It does not hide what the team did not think of**: a new required field in an object that it
  sends, a default value that changes for a parameter that it does not send, a way to identify
  itself.
- **The declaration can come from a recording** (HAR), read in the browser.
- **The answer is made of sentences**, and says why the rest may be ignored.

None of these is a barrier. oasdiff could add a file of used fields in a few weeks.

## How it decides

A request and an answer go in opposite directions. What a team sends must still be accepted, so a
request breaks when the API takes *less* than before. What it reads must still be expected, so an
answer breaks when the API gives *more* than before.

| Change of a used field | The team sends it | The team reads it |
| --- | --- | --- |
| removed | breaks | breaks |
| becomes required | to check: is it sent each time? | ignored |
| becomes optional | ignored | breaks |
| may be null | ignored | breaks |
| never null any more | to check | ignored |
| whole number, then any number | ignored | breaks |
| any number, then whole number | breaks | ignored |
| a value less in a list | breaks, unless the team said that it sends others | ignored |
| a value more in a list | ignored | to check |
| a shorter limit | to check | ignored |
| a longer limit | ignored | to check |

*To check* means that it depends on the values or on the code, which Accroc does not see. What
cannot be compared, such as a reference that leads nowhere, is *to check* and never *ignored*.

`api/tests/unit/test_accroc_compare.py` holds the whole table, about 200 cases. One of its tests
checks the principle itself: for each case, what disturbs a sender must disturb a reader when the
same change is undone.

## The data

- **The secret link opens a space.** It holds 256 random bits, after the `#` of the address, which
  a browser sends to no server. The database only keeps its SHA-256. Whoever has it can do
  everything, and a lost link cannot be found again.
- **A recording stays in the browser.** Such files hold passwords and session tokens:
  [the ones sent to the support of Okta were stolen in 2023](https://sec.okta.com/articles/2023/10/tracking-unauthorized-access-oktas-support-system).
  Only the names that the description already has are sent, and the values that it lists itself.
- **A description is stripped before it is kept**: no example, no prose, no extension. Two of them
  are kept for each API, and 10 reports.
- **No address is ever called.** A description that refers to another file is refused.
- **A pipeline token** only sends a description of one API, and reads its report.
- A space that nobody uses for 180 days does not open any more. It is deleted when the next space is
  created, or at once with *Delete the space*. An example lives for one day.

A description comes from strangers: it is limited to 10 MB in JSON and 8 MB in YAML, 400,000
elements, the repetitions of the YAML aliases included, and 80 levels. A comparison looks at a
limited number of fields, then says "at least".

Measured on one machine, with the public descriptions of GitHub (7.9 MB without its spaces) and
Stripe (8.3 MB in JSON, 6.6 MB in YAML): six of them kept and compared at the same time, with 30
operations each, end in about 45 seconds, one after the other, while the other routes answer in
less than 0.5 second. The api then takes up to 196 MB with the memory settings of its image, and
312 MB without them. Its chart allows 256 MB. This was measured on the program, not in a cluster.

## Try it

It needs what [the README](../README.md#development) lists. In `application`, each command in its
own terminal:

```sh
make install
make run-postgresql   # needs Docker, or give the DATABASE_URL of another PostgreSQL
make migrate
make run-api
make run-web          # http://127.0.0.1:5173
```

*Open the example* shows an invented carrier, seen by an invented shop. From a pipeline, with a
token made in *Settings*:

```sh
curl --fail-with-body --data-binary @openapi.json \
  --header "Authorization: Bearer $ACCROC_TOKEN" \
  --header "Content-Type: application/octet-stream" \
  "http://127.0.0.1:8000/api/accroc/push?strict=true"
```

It prints the report, and fails when something breaks.

## What it does not do

- **It believes the description.** A provider that changes its API without changing its description
  is not seen. Many providers publish no description at all.
- **A recording tells what was received, not what the code reads.** The team must untick the rest,
  or it gets alerts for fields that it does not need.
- It does not read Swagger 2.0, the headers of the answers, `callbacks`, `webhooks`, nor what
  `not`, `if`, `patternProperties` and `prefixItems` say. A change there is not reported.
- The forms of a `oneOf` are put together: a field that only one of them loses may be missed.
- It sends no message: a pipeline, or somebody, must bring the new description.
- The limits of requests are counted in the memory of each api, by the address that it sees. Behind
  a gateway that hides the visitors, they all share the same limits.

## What next

1. A message when a pipeline brings a report that breaks something.
2. The declaration as a file in the repository of the team, to review it with the code.
3. The union of forms (`oneOf`) compared form by form.
4. Swagger 2.0.

## Money

Free for one API, and about €19 a month for a team with several APIs and messages. This price is a
guess, at the level of the first plan of FlareCanary. The service itself costs little: it only
computes when a description arrives.

## Why it could fail

- **The declaration is work**, and it gets old. If it is not kept with the code, it will lie, and
  "nothing breaks" with it.
- **The free tools are good enough** for a team that already runs oasdiff and reads its output.
- **The APIs that hurt the most have no description**, or a false one. FlareCanary looks at the real
  answers for this reason.
- **It is rare.** A stable API breaks once a year: a team may not pay each month for that.
- **A client in a typed language already has a filter**: it generates its code again, and the
  compiler shows what is gone. It does not see new values nor new defaults.

The cheapest test needs no more code: ask ten teams for one recording of their calls, compare the
last two versions of the description of their provider, and send them the page. If fewer than three
find something that they did not know, stop.
