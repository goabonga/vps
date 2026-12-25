# Remise: equipment lent by quantity

*Remise* is the French word for the shed where the tables are kept, and for the act of handing
something over. It is a proposal: nobody has used it yet.

## The problem

In a village, somebody keeps the folding chairs, the tables and the tents, and lends them to the
associations. Somebody calls: "80 chairs and 2 tents, from Friday to Monday". To answer, the
keeper needs to know what is promised on each of these days, what did not come back, what is
broken and what is still wet. This is often a notebook or a form on paper.

A spreadsheet or a shared calendar does not answer: chairs are counted, not named, and two loans
that only share the Monday share the stock on that Monday. When two people answer the phone, the
same chairs are promised twice.

## What was found

Read in December 2026:

- The rules of [La Grand-Combe](https://www.lagrandcombe.fr/wp-content/uploads/2023/12/REGLEMENT-PRET-DE-MATERIEL.pdf)
  ask for a form, a check of the state with an agent when the equipment leaves, and a check of the
  state **and of the count** when it is back. What is missing is charged: €35 for a chair, €175
  for a barrier. When several people ask for the same day, the oldest request wins.
- The rules of [Montmorillon](https://www.montmorillon.fr/wp-content/uploads/2023/08/reglement-interieur-mise-a-disposition-materiel-v2.pdf)
  say that they exist to keep track of the stock and of what is available, with a check at the
  departure and at the return, and a deposit of €100 to €1,000. A request comes two months before.
- The agreement of [Cestas](https://www.mairie-cestas.fr/wp-content/uploads/2025/12/Annexe-5-Delib-30-convention-materiel-planitech-tampon.pdf)
  (December 2025) is a letter with a blank for the equipment and one for its quantity, and a check
  by both sides at the departure and at the return.
- In 2024, [11,253 communes (French municipalities) had 500 to 2,000 inhabitants, and 2,298 had 2,000 to 3,500](https://www.collectivites-locales.gouv.fr/files/files/Etudes-et-statistiques/Finances-locales-des-communes/ficom_2024_v1.pdf)
  (DGCL, the directorate of the French state for local authorities, table T 1.3.a). How many of them
  lend equipment is not known.

These texts show the rules, not the pain. No public figure was found on chairs promised twice or
never given back. The need is a guess until keepers are asked.

## What exists

| Product | Price | For this need |
| --- | --- | --- |
| Paper, a spreadsheet | nothing | what most of the forms above suppose |
| [Loxya](https://robertmanager.org/), once Robert2 | four hosted plans, whose prices are not on [its page](https://robertmanager.org/pricing); €649 without tax to install the Premium version. GetApp listed the first plan at €16 a month, in a search result that could not be opened | the closest one: made for associations, schools and towns, with availability in real time, departures and returns. Online requests and barcodes are in Premium. Its page does not speak of a signature |
| [Lend Engine](https://www.lend-engine.com/pricing?p=gbp) | free up to 100 items, then £10, £20 or £40 a month | made for libraries of things and toys, with members and fees. Barcodes and the prompts of the check-in start at £20 |
| Large suites for towns | not found | they were not studied |

Loxya is good and cheap. Remise is only worth something if it is much simpler for one person who
stands in front of a shed, and if the signature on the crate matters to them.

## What it does

1. **Say what is free.** Two days, some quantities. Each item shows how many are free on the worst
   of these days, and where the others are, with a name.
2. **Promise once.** A loan is promised whole or not at all.
3. **Count at the door.** Everything leaves as promised, and comes back well, unless the keeper
   says less: to clean, broken, missing, not back yet. A return can come in several times.
4. **Sign from the crate.** For 30 minutes after a count, the QR code printed on a crate of this
   loan shows it on the phone of the borrower, who signs or writes what is wrong. The rest of the
   time, the code says nothing about the loans. The borrower can also sign on the phone of the
   keeper.
5. **Warn.** What is late, and the promises that cannot be kept any more because something broke or
   did not come back, with the number to call.

### The rules of what is free

- Both days of a loan are taken. What is counted as back is free at once.
- **What is late has no end.** It is not free on any later day, until it is back or until the
  keeper agrees on another day. The same goes for what is aside after the day when it should have
  been ready.
- A promise that nobody came to take ends with its days.
- **A promise can be refused, a fact cannot.** The keeper can always say that chairs are broken or
  missing, even when they were promised: the page then says which promise is in danger.

### Why the same chair is not promised twice

PostgreSQL decides, in a trigger of the migration, and not the api. For each promise that grows, it
writes the row of the item, which makes the other promises of this item wait. Then it looks for the
day with the most taken, and refuses when this is more than the stock. The row is written and not
only locked: so a transaction in `REPEATABLE READ` fails and starts again, instead of counting
what it saw before.

The tests ask for the same chairs from five connections at once, in the two isolation levels, and
compare the peak with a plain count, day by day, over 40 random calendars. Without the write, or
with only a lock, the tests at the same time fail.

A request has an id that the page chooses, so one that is sent again after its answer was lost is
not counted twice.

## What it keeps, and who can read it

- The link of the shed is the only key: 256 random bits after the `#`, that a browser sends to no
  server by itself. The database only has its hash. Whoever has the link can do everything, and a
  lost link cannot be found again.
- The code of a crate comes from this key and from the crate. It can be printed again, and the
  database only has its hash. Whoever can scan or photograph a crate can sign during the 30 minutes,
  and then sees the name of the borrower and the count, but not the phone number.
- The name of the contact, the phone, the name of who signed and the remarks are erased 30 days
  after the return, and the loan after 400 days. This happens when the shed is opened. A shed that
  nobody opened for 365 days, or an example for 7 days, is deleted when somebody creates another
  one. A button deletes everything at once.

## What it does not do

- The signature says that a name accepted a count at a time. It does not check who the person is,
  and nothing here promises what a court would make of it.
- No payment, deposit, invoice, insurance certificate nor contract.
- No request by the borrower: they still call, and the keeper promises.
- It needs a network. Without one, the page keeps what was typed while it is open and says so, but
  counts nothing.
- No message is sent: the keeper has to open the page to see what is late.
- Equipment is counted, not followed one by one: it does not know which tent is torn.
- In English only, while the keepers and the borrowers of the towns above mostly speak
  French: it has to be translated before the test below.
- A day is the day in Paris, in the trigger too: the overseas towns are not served well.
- The limits of requests are counted in the memory of each api, by the address that it sees.

## How it could earn money

A subscription by shed, around €8 to €10 a month, or a year paid at once by a purchase order for a
town. One percent of the 13,551 communes above, at €100 a year, is about €13,500 a year: a side
income, not a company. It costs little to run: no outside service, no worker, some rows in
PostgreSQL. The free first plan would be one shed with a few items.

## Why it could fail

- The notebook works for a keeper who lends ten times a year.
- Loxya already does most of it, and its history with associations is long.
- Selling to a town takes months for a few euros.
- The keeper may not want to count chairs one more time on a phone. If the count is not entered at
  the return, every number of the page is wrong.

## The cheapest test

Call 15 communes of 500 to 3,500 inhabitants that publish a paper form, and ask what happened the
last time something was missing. Then lend them the page for four weekends, with their real
equipment. Go on only if at least five enter the returns without being asked, and three agree to
pay €100 for a year. Before writing anything more, this answers the main question: do they count
at the return?

## Try it

In `application`, each command in its own terminal:

```sh
make install
make run-postgresql
make migrate
make run-api
make run-web          # http://localhost:5173
```

Press **Open the example**. To try the code of a crate with a real phone, the page must have an
address that the phone can reach.
