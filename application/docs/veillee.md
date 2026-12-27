# Veillée

A *veillée* is an evening spent working or talking by a lamp, and *veille* is the French word for
watching what is published. A tradesperson describes the firm in plain words. Veillée reads the
open notices of public contracts, lot by lot, and shows **the few that are worth an evening of
work**, with the reasons, and the reason why each of the others was left out.

This is a proposal. It is not deployed, and the reading of the notices is off by default in the
chart.

## The problem, and for whom

A plumber with four employees could work for the town next door. The town publishes "Renovation of
the school". Nothing says plumbing: it is lot 6 of 7. The firm finds it too late, or not at all, or
spends an evening on a file before reading on page 14 that a visit was compulsory last week.

What we measured, on the open data of the BOAMP (the official bulletin of public contracts) on 24
December 2026:

- 1,925 calls for works, green spaces and cleaning were open. 986 of them were split in lots.
- **In 94 % of the cases (3,855 of 4,115), when a lot names a trade, the title of the notice does
  not.** For plumbing: 334 of 358. An alert on the words of a title misses almost everything.
- For 14 trades around 20 towns, with a radius of 40 km and a turnover of 500,000 euros, half of
  the firms had at most 24 notices in their area, 4 with a lot for them and 2 worth an evening. For
  34 of the 280 there was nothing possible at all, and for 75 nothing without a question to ask
  first.

What others say:

- Answering costs too much for 60 % of the firms that answered [the barometer of the Cinov
  federation of June 2024](https://www.weka.fr/?p=182454), the needs are unclear for 52 %, and more
  than half find the access difficult. They are engineering consultancies, not craftspeople.
- In [a survey of the CAPEB of 2017](https://www.capeb.fr), about 100 building firms answered: 80 %
  bid for public contracts, 40 % of these only now and then.
- No figure was found for the hours that an answer takes, and **nobody was interviewed for this
  proposal**. That craftspeople want it, and would pay, is a guess.

## What exists

Prices were read in December 2026.

| Product | Price | Compared with Veillée |
| --- | --- | --- |
| [BOAMP](https://www.boamp.fr) | free | the source itself, with alerts on a saved search |
| The watch of the CAPEB | free for its members | by trade and by area: **the closest**, for the same people |
| [marchesonline.com](https://www.marchesonline.com) | free with 5 profiles, then from 25 euros a month | far more sources |
| [Jorpex](https://jorpex.com) | 49 dollars a month | alerts, several countries |
| Offra, REDACT BTP, Mon mémoire BTP | 29, 49 and 79 euros a month (*not verified*: read in search results only) | write the answer with a language model |

What is different here:

- **The unit is the lot**, not the notice.
- **There is no score.** Each reason is a sentence with the words of the notice beside it, so that
  it can be contradicted. "Nothing tonight" is an answer.
- **What is left out is shown**, and one button changes the reason: go further, accept a word.
- **No account and no e-mail address.**

None of these is a barrier: a competitor could copy them in a few weeks.

## What the first version does

1. The description is read by rules, not by a language model: trade, town, radius, turnover,
   qualifications, what is refused. English and French are understood. The page shows the words that
   it understood and lets them be corrected. What was not said is not guessed.
2. The worker keeps the open notices of the BOAMP for works, green spaces and cleaning, with their
   corrections and their cancellations.
3. The rules sort them in three groups: worth an evening, a question to ask first, left out.
4. Each notice says what must be prepared, quotes what the notice asks for, and gives its deadline
   as a file for a calendar.
5. A private link keeps the description and the choices, and marks what is new.

### The rules

| Question | Left out | A question first |
| --- | --- | --- |
| Is there a lot for this trade? | none, or one contract for every trade | only its official code says so, or the lot mixes trades |
| Is it near enough? | the work is further than the radius, or the buyer than 1.5 times it | the buyer is a little too far, or the place is not readable |
| Is there time? | less than 3 whole days | less than 8, or a correction moved the date |
| Is it the right size? | more in a year than the turnover | more than half of it |
| Is it allowed? | reserved for sheltered work | two rounds, or a qualification that was not given |
| Is it wanted? | a refused word in a title | the word is in the text |
| Is there a compulsory visit? | | its dates seem over |

The groups are sorted by deadline, and by nothing else.

### Two languages

The page is in English. The notices are in French, as they are published, and stay so: their titles,
lots, buyers and quotes are never translated, and a sentence in English beside them says what was
read. The rules therefore look for French words. A refusal in English is looked for in French for
eleven known words, such as asbestos, scaffolding or swimming pool. The form lists them: any other
word must be written in French, or it finds nothing.

### Traps of the source

- The field `datelimitereponse` of the API gives the hour of Paris as if it were UTC, for the
  national notices: one or two hours late. The deadline is read in the notice itself.
- Many buyers give the code of the first lot to every lot, so the title of a lot wins over its code.
- Only 1,006 of the 5,713 lots had an amount. The page says when the size could not be judged.

## What it keeps, and for how long

- Sorting keeps nothing. The api does not write descriptions in its logs.
- **A private link** has 256 random bits, after the `#` of the address, which a browser sends to
  nobody. The database only has its SHA-256, the description and the choices. A button deletes them
  at once, and so do 180 days without a visit. Whoever has the link can do everything, and a lost
  link cannot be found again.
- **The notices** are public. They are deleted 30 days after their deadline. The names, telephone
  numbers and e-mail addresses that they hold are removed before writing, by rules that can miss some.
- The BOAMP receives a question about dates, and nothing about who asks.

## The data

- The notices: [the API of the BOAMP](https://www.data.gouv.fr/datasets/api-boamp), Licence Ouverte
  2.0, without a key. The worker only calls `boamp-datadila.opendatasoft.com`.
- The towns: `api/src/vps_api/veillee/postcodes.csv` was made once from the list of communes of
  [geo.api.gouv.fr](https://geo.api.gouv.fr) (Licence Ouverte 2.0). For each postal code: the
  department, the middle of the communes weighed by their inhabitants, and the names of those with
  2,000 inhabitants or more.
- The example is invented: the firm, the towns, the buyers and the notices.

## How it could earn money

- 10 to 15 euros a month for a message when something new is worth an evening. The sorting on the
  page would stay free. The message does not exist yet.
- Or a yearly price for a federation, a chamber of trades or a buying group, which gives it to its
  members. This is more likely: they already have the trust and the addresses.

## Why it could fail

- **The page is in English, and its users work in French.** A test with real craftspeople would first
  need the page in French.
- **There will be fewer notices.** Since the threshold rises, works up to 140,000 euros need no
  publicity from 1 January 2027, instead of 100,000. The smallest contracts, the best for these
  firms, are the ones that leave.
- **The BOAMP is not everything.** Many small contracts are only published on the platform of the
  buyer or in a local newspaper. A tool that misses the notice next door loses its credit.
- The CAPEB gives something close to its members for free.
- With 2 notices worth an evening at a time, people may forget to come back.
- The hard part may be writing the answer, not choosing it.

## The cheapest test of the demand

Two weeks and no code. Take twenty craftspeople from one chamber of trades. Each Monday, send each
of them, by hand, what the page gives for the firm. Count how many download a file, and then how
many answer. Go on if five of the twenty open a file that they had not seen, and if three agree to
pay 10 euros for the next month.

## What is missing

- Other sources than the BOAMP, first of all the platforms of the buyers.
- A message when something new arrives.
- The file of the buyer is not read. Its rules win over the notice, and the page says so.
- A correction is quoted, not applied: a new date is a question, not a new deadline.
- Distances are as the crow flies, from the middle of a postal code.
- Fifteen trades are known. An activity that is not one of them, such as lifts, finds nothing.
- The rules were read by their author on a few hundred real lots. No craftsperson checked them, and
  their errors were not counted.
- The limits of requests are counted in the memory of each api: two replicas allow twice as much.
- It gives no legal advice and promises nothing about the result of an answer.
