# Pied levé

"Au pied levé" is what French says of somebody who replaces another one at a moment's notice.

A coordinator has 60 volunteers, 12 posts and a spreadsheet. On Saturday morning, three people do
not come. Pied levé searches for the smallest change of the plan that covers their posts again. It
says why each move is possible, whom to tell, and what to tell them.

## The problem

- A French study by the ministry of culture counts
  [85,700 volunteers in a little more than a thousand festivals](https://www.culture.gouv.fr/Media/Medias-creation-rapide/Festivals-territoire-societe_synthese.pdf):
  80 on average, but half of the festivals have 25 or fewer. Sports events are not in it.
- In its [survey of 2025](https://www.culture.gouv.fr/espace-documentation/service-statistique-ministeriel-deps/publications/barometre-des-festivals-2025),
  30 % of the festivals had some trouble to recruit volunteers, and 8 % a lot. When few people
  offer to help, there is no reserve on the day.
- Guides for organisers say to
  ["always expect a few volunteers won't show up"](https://www.ticketfairy.com/blog/festival-volunteer-programs-that-dont-break-night-shifts.md),
  and to recruit about 10 % more than needed. We found no serious measure of how many do not come:
  this number is missing.
- The repair is harder than the plan. The person who is free may not have the skill, the one who
  has it is busy, and moving them opens another hole. Hospitals know this as
  [nurse rerostering](https://pure.uj.ac.za/en/publications/the-nurse-rerostering-problem-an-explorative-study/):
  rebuild the roster with as few changes as possible.

## What exists

Prices read in December 2026, on the site of the vendor unless said otherwise.

| Product | Price | On the day |
| --- | --- | --- |
| [Weezcrew](https://weezevent.com/fr/weezcrew/fonctionnalites-tarifs) (it was Recrewteer) | from €1,000 | creates plans by itself; its page names no replacement |
| [Vorg](https://vorg.fr/nos-tarifs/) | €250, €450 or €800 a year | a visual plan that avoids overlaps; no replacement named |
| [FEST Volunteers](https://organizers.festapp.io/fr/volunteer-management) | €1,500 a year, plus a price for each volunteer, on top of another product | warns of a short rest, flags the absent at check-in; no replacement named |
| [benevol.app](https://benevol.app/) | free, open source (AGPL) | the next person of a waiting list is told |
| [festiVOL](https://slashdot.org/software/p/festiVOL) (read on a directory) | $300 for 50 applications | links friends together; no replacement named |
| A spreadsheet and a phone | free | what most people know |

They recruit, register and plan. None of the pages that we read describes the search for a
replacement that respects the rules and says why. A page may leave out what a product does, and we
tried none of them.

## How it works

The coordinator pastes two sheets. The first line of each names its columns:

- **volunteers**: `Name`, then `Contact`, `Skills`, `With` (friends), `Wishes`, `Refuses`,
  `Stands in` (yes or no), `Away`;
- **shifts**: `Post`, `Day` (day first: 13/06/2027), `Start`, `End`, then `Place`, `Needed`,
  `Minimum`, `Skill`, `Team` (who is already there).

### The rules

No proposal breaks one of these rules, unless the pasted plan already broke it at the same place:

- nobody is at two posts, or works when they said that they are away;
- a break between two shifts of a day, a rest between two days, and a most of hours in a day. The
  coordinator chooses the three. A day goes from 6:00 to 6:00;
- the skill of the post, and the posts that somebody refuses;
- friends who asked to be together have the same shifts, unless one of them is away;
- no post goes under its minimum to help another one;
- what has started is not taken from anybody.

### The search

The solver is about 650 lines of Python, without a library. It gives a shift to somebody, takes
back what they cannot do any more, and fills the hole that this opens, and so on. It keeps the best
plan by: posts under their minimum, then free places, then **people whose shifts change**, then
inconvenience (coming on a day off, long hours, posts that were not wished).

- It counts what it looks at, not the seconds: the same event always gets the same answer.
- When it looked at every possibility, the page says that nobody can disturb fewer people. When it
  stopped before, the page says that a shorter change may exist. This is common with several
  absences at once. Friends always move together, and a plan never disturbs more than three people
  more than there are places to fill.
- The other proposals need nobody of the first one. When somebody says no, a button searches again
  without them.
- When nothing is possible, the page counts what stops the others: the skill, the rest, the hours.

The tests compare it with every possible plan of 200 small events, and check the rules on larger
ones with code that the solver does not use. The api checks them again before it writes a change.

The same search fills an empty plan. It does not promise the best one.

### The volunteers

Each one has a link that shows their own shifts, what changed, and two buttons: "I have seen it",
which tells the coordinator not to call, and "I cannot come". No name nor contact of somebody else
is in the answer of the api.

## Security and personal data

- There are no accounts. The link of the coordinator holds 256 random bits after the `#`, which a
  browser sends to no server. The database only keeps its hash. A lost link cannot be found again.
- The secret of a volunteer is computed from the one of the coordinator, with HMAC-SHA-256. The
  coordinator can always send it again, and the database only has its hash.
- Stored for a volunteer: a name (a first name and an initial are enough), a contact if the
  coordinator gives one, skills, wishes, friends and hours. The reason of an absence is not asked.
- Everything is deleted 14 days after the end of the event, or at once with a button. The api looks
  every hour for what is over. The example lives for two days. The backups of the database keep
  their own copy for as long as they last.
- Requests are limited in size and in number, and one plan is computed at a time in each api.

It is a tool to organise a plan. It does not check the labour law, the legal ages or the safety of
the site, and promises no compliance. The coordinator tells the volunteers: that is not done here.

## How it could earn money

- An event of up to 30 volunteers for free, then a price for each event, about €30 to €60: less
  than any yearly plan above, for people who organise one event a year. Nobody was asked yet
  whether they would pay it.
- The buyers are the associations that run a festival, a race or a tournament, then the towns and
  the federations that have many of them.
- The search could also be sold to the products above, as a service that they call.

## Why it could fail

- Half of the festivals have 25 volunteers or fewer. There, the coordinator knows everybody by heart
  and a phone is enough.
- It is needed two days a year. Associations have little money, and a free product exists.
- A smallest change on the screen is worth nothing if the person does not answer the phone.
- The plan must be here before the day. If the sheet needs an hour of cleaning, nobody will do it.
- An existing product can add a "find a replacement" button.

## The cheapest test of the demand

Ask ten coordinators for the plan of their last event and for the names of who did not come. Load
it, show the first proposal, and ask what they did instead. Go on only if at least four of them say
that they would have used it, and leave their own plan for the next event. It costs a few days and
no code.

## What is missing

- It sends no message: the coordinator opens each text message that is prepared, or calls.
- Two people cannot change the plan at the same time: the second one must start again.
- The plan cannot be edited by hand on the page, nor the shifts changed after the start: paste the
  sheets again as a new event.
- There is one time zone, the one of the place, and the night of a clock change is an hour wrong.
- The limits of requests are counted in the memory of each api.
- The page is only in English, while the events studied above are French.
