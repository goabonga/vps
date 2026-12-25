# Main courante

A log for small co-owned buildings managed by one of the co-owners, a volunteer ("syndic
bénévole"). In French, "main courante" is both the handrail of a stair and a running log.

The volunteer inherits a box of papers. When the roof leaks, three questions come at once: does
somebody else still owe this repair, who pays what, and how will the next volunteer know? The page
answers them in this order.

## What it does

- **Before paying.** The volunteer touches the part of the building that breaks. The page lists the
  guarantees and the contracts that still ran on that day, the company to write to, and the folder
  where the paper is. The same warning comes when an expense is written down.
- **What falls due.** Ends of guarantees, last days to leave a contract that renews itself, checks to
  do again, and the checks of which no trace was found.
- **Who owes what.** An expense or a refund is shared by the shares of a key, to the exact cent. Each
  step is shown, so that a co-owner can do it again by hand.
- **The handover.** One HTML file holds the whole building. It opens in any browser without this
  service, and this service takes it back.

A second link lets the co-owners read everything and change nothing.

## The rule of the shares

Amounts are integers of cents, and shares are integers. For each expense:

1. each lot owes amount × share ÷ sum of the shares, of which only the whole cents are kept;
2. the few cents left go one by one to the lots that lost the largest fraction of a cent;
3. between equal fractions, the lot that comes first in the list of the building is served first.

The parts always add up to the amount, no lot is a whole cent away from its exact part, and a lot
without a share owes nothing. `api/tests/unit/test_building_log_split.py` checks this on 20,000
amounts and buildings drawn at random. A refund is shared as the expense that it cancels.

The known weakness: with two equal lots, an odd cent always goes to the first one, so one lot may
pay a few cents more over a year. We found no text that sets a rounding rule. This one is ours, and
the page says so.

A key also has the total that the co-ownership rules give. While its shares do not add up to this
total, it shares nothing: a wrong copy is found before it is used. A change of the shares never
changes an expense that was already shared.

## The official rules it relies on

It counts days and cents. It gives no legal advice, and does not say that a damage is covered.

| Rule | Source |
| --- | --- |
| The guarantees last 1, 2 and 10 years from the acceptance of the works (*réception*), and what each one covers | [service-public.gouv.fr, F2958](https://www.service-public.gouv.fr/particuliers/vosdroits/F2958), checked by its authors on 25 September 2026 |
| Every manager (*syndic*), a volunteer too, keeps the maintenance log of the building | [service-public.gouv.fr, F2608](https://www.service-public.gouv.fr/particuliers/vosdroits/F2608) |
| What this log holds: insurances and their ends, large works and their companies, damage insurance, maintenance contracts and their ends | [justice.fr](https://www.justice.fr/fiche/carnet-entretien-copropriete), which cites the [decree 2001-477](https://www.legifrance.gouv.fr/loda/id/LEGITEXT000005631026) |
| What a former syndic hands over, within 15 days, 1 month and 2 months | [justice.fr](https://www.justice.fr/fiche/changement-syndic-deviennent-documents-copropriete), which cites article 18-2 of the law of 10 July 1965 |
| Shared equipment is paid by its use for each lot, and the common parts by the value of each lot: hence several keys | article 10 of the same law, as the government explains it in [an answer to the parliament](https://www.assemblee-nationale.fr/dyn/14/questions/QANR5L14QE9435.pdf) |
| Lift: technical inspection every 5 years | [service-public.gouv.fr, F10538](https://www.service-public.gouv.fr/particuliers/vosdroits/F10538) |
| Automatic garage door: two visits a year | order of 12 November 1990, printed by the [Institut national de la consommation](https://www.inc-conso.fr/sites/default/files/conseil_615_t5-portes_auto_garage.pdf). The document is old: the order may have changed |

The site of Légifrance refuses automatic readers. The laws were read through the official pages
above, not in their own text. A lawyer should read this table before anybody relies on it.

## Who has the problem

- A research team estimates that there are about 34,000 volunteer syndics whose building is up to
  date in the national register, and 52,000 who registered one at least once
  ([presentation of May 2025](https://www.auvergne-rhone-alpes.developpement-durable.gouv.fr/IMG/pdf/20250506_synbiose_legarrec.pdf),
  read in the extract of a search engine: the site refused to give the file).
- 278,427 of the 653,834 registered buildings had no declared syndic on 30 September 2026, and 69.9%
  of those with five lots or fewer. This comes from
  [an analysis by a software vendor](https://www.mysweetimmo.com/2026/12/07/copropriete-sans-syndic-declare/),
  and the article says that some of them only forgot to declare.
- An association of co-owners writes that taking back the archives rarely goes smoothly, "even more
  so when the new syndic is a volunteer"
  ([ARC](https://arc-copro.fr/sites/default/files/pieces-jointes/2018/09/syndics_b_comment.pdf), read
  in the extract of a search engine).

## What exists, and its price

| Product | Price | What it is |
| --- | --- | --- |
| [Coprily](https://lespepitestech.com/node/34869) | €99 a year for the building, general meetings free | meetings, budget, calls for funds, payments, documents, works |
| [Coprolib](https://www.lafabriquedunet.fr/logiciel/coprolib) | from €4 a month and main lot | full management |
| [SimpleSyndic](https://www.lafabriquedunet.fr/logiciel/simplesyndic) | €3 a month and lot | full management |
| [Copromatic](https://www.lafabriquedunet.fr/logiciel/copromatic) | €39 a month, and €4 a month for each co-owner | full management |

These prices were read in directories and comparisons in December 2026, not on the sites of the
vendors. None of the pages that we read speaks of following the guarantees of the works, or of a
handover file that opens alone. That is not a proof that these products do not do it.

## How it could earn money

- €29 a year for a building, below Coprily, because it does less. With 34,000 volunteers, 2% of
  them would bring about €20,000 a year: a side income, not a company.
- A one-time price for the moment of the handover, when the need is the strongest.
- An association or a town that helps small co-owned buildings pays for all of its members.

These are guesses. Nobody was asked.

## Why it could fail

- **Coprily already does the whole job for €99 a year.** A volunteer wants one tool. This one may
  only be a feature of theirs.
- It is worth nothing before somebody has typed the papers of the box, on an evening after work.
- A leak comes once every few years. The page may be forgotten before it is useful, so it needs the
  reminders that it does not send yet.
- A volunteer who is the only one to hold the link may lose it.

## The cheapest test of the demand

Print the handover file of the example, and show it to ten volunteers through a local association.
Ask each one for the last repair they paid, and look together whether a guarantee was still running.
If two out of ten find one, the first screen has its proof. If they ask for the accounts instead,
stop here.

## What is missing

- Reminders by email, which need an address and a sender.
- The papers themselves: only the place where they are is kept.
- The accounts, the calls for funds, the payments and the general meetings.
- A year that does not start in January.
- The sale of a lot during the year: the page knows lots, not people.
- French: the page is in English only, although the buildings, their volunteers and the official pages are
  French. A version in French is needed before anybody tries it.
- More than one volunteer at a time: the last one who saves the shares wins.

## How it is made

- `api/src/vps_api/building_log/`: `split.py` holds the rule of the shares, `rules.py` the dates.
  Neither reads the clock nor the database.
- `bdd/src/vps_bdd/models/building_log.py`: three tables.
- `web/src/`: the page. `handoverFile.ts` writes and reads the file.

There is no account. A link holds 256 random bits after the `#`, that a browser sends to nobody, and
the database only keeps its hash. Whoever has the link has the building.

| Limit | Value |
| --- | --- |
| A building | 50 lots, 12 keys, 500 lines, 500 expenses |
| A request | 64 KB, and 4 MB for a handover file, one at a time |
| New buildings | 300 an hour, for everybody together |
| Writes, reads | 1,200 and 6,000 an hour for a building |
| The three tables | 2 GB, then the service only lets read |

An example, or a building where nothing was written, is deleted after 7 days. Another one is deleted
at once by its button, or after 3 years without a visit. This happens when somebody creates or opens a
building: without any visit at all, the rows stay in the database, but no link opens them.

The limits are counted in the memory of each api. The one on new buildings is shared by everybody,
because the api does not see the address of the visitors behind the gateway: one person can use it up
for an hour.
