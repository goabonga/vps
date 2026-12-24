# Quatorze

Quatorze writes the allergen information that a restaurant, a caterer or the food stall of an
association must give to its clients. A kitchen enters its recipes once. It gets a table to
display, the labels of the dishes, and a page to read on a phone. When a product changes, every
dish that uses it is to review, and the public page says so at once.

The name is the number of allergens that the European regulation lists. A quick search found no
software with this name; no search in the trademarks was made.

## The problem

- A restaurant must give its clients, in writing and without waiting to be asked, the
  allergens of its dishes: see the sheet of the French administration,
  [F32192](https://entreprendre.service-public.gouv.fr/vosdroits/F32192?lang=fr), which names
  the articles R412-12 to R412-16 of the consumer code (*code de la consommation*). The list is the
  [annex II](https://www.legislation.gov.uk/eur/2011/1169/annex/II) of the regulation (EU)
  1169/2011.
- The guide of the trade union UMIH
  ([May 2026](https://www.umih.fr/assets/files/site/ressources/guides/Guide__Allergenes_Umih.pdf))
  asks for a table that is written by hand, dish by dish, and to write it again at each change
  of an ingredient. This is the work that Quatorze does.
- In [a survey of UFC-Que Choisir](https://www.quechoisir.org/action-ufc-que-choisir-enquete-sur-les-allergenes-les-professionnels-allergiques-a-la-bonne-information-des-consommateurs-n21579/),
  75% of 232 bakeries, caterers and small restaurants showed nothing. It is from March 2016:
  no recent figure was found.

Three points of the law shaped the product:

- **A QR code alone is not enough.** The page of the consumer authority (DGCCRF) about
  [restaurants](https://www.economie.gouv.fr/dgccrf/les-fiches-pratiques/restaurants-droits-et-obligations-des-professionnels)
  says it of the mandatory displays. So the printed sheet is the product, and the QR code comes
  with it.
- **The traces are not mandatory.** They are optional, and shown apart.
- **Takeaway food is not clear.** F32192 says that the rule is for meals eaten on the spot.
  [GHR](https://www.ghr.fr/reglementation-fiscalite/les-obligations-dans-les-restaurants/les-allergenes-l-information-obligatoire?lang=fr),
  another trade union, also asks for the information in writing next to the food that is sold
  to be eaten at once. A stall or a caterer should ask.

## For whom

An independent kitchen with 10 to 60 dishes, without an office: the cook has a phone, wet hands
and ten minutes. Then the caterers, with a menu for each event, and the volunteers of a yearly
event.

## What exists

| Product | Price | What it does |
| --- | --- | --- |
| a sheet of paper, a spreadsheet, the models of the unions | free | nothing changes by itself |
| [e-pack Allergen](https://apps.apple.com/az/app/e-pack-allergen/id957201112) | free | a table on an iPhone, not updated since 2015 |
| [Traqfood](https://traqfood.com/) | €24.99 a month, €19.99 by the year, without tax | hygiene; its first page does not speak of allergens |
| [Octopus HACCP](https://octopus-haccp.com/en/) | from €47 to €55 a month | hygiene, with devices |
| [Koust](https://koust.net/en/tableau-allergene/) | from €69 a month | stock and costs, with a table of allergens and a QR code |
| menus of [Wix](https://www.wix.com/app-market/digital-shijil-apps-qr-menu-allergens) | from $0 to $12 a month | allergens ticked dish by dish, in a Wix site |

The prices of Traqfood come from its site, the others from search results of December 2026: read
them again before using them.

What is different: one job, without an account; the allergens come from the ingredients, through
the sauces and the doughs, and are not ticked dish by dish; a change reaches the public page
before anybody prints; the past versions stay.

## What the first version does

- **Recipes.** Ingredients typed in a row, separated by commas. A base (a sauce, a dough) is
  entered once and used everywhere. A recipe that would use itself is refused.
- **Suggestions, never decisions.** A starter list of about 300 ingredients, written from the
  annex II for this application, suggests allergens. Someone must confirm each ingredient. One
  that is not confirmed blocks the publication. To leave out a suggestion, the person answers a
  second question. The list only knows English names: for any other name it suggests nothing, and
  says so.
- **Changes.** A new product, supplier or allergen marks every dish that uses it, through the
  bases too. Each one is approved by hand.
- **The sheet.** An A4 table, labels, and a text to copy in the menu. The browser prints them
  or makes a PDF. Only a published version can be printed. Every version keeps its date, its
  number and which ingredient brought each allergen, 100 of them for a menu.
- **The public page.** For a screen reader too. Choosing an allergen
  sorts the dishes and never calls one safe.
- **Menus.** A copy for an event has its own page and its own history.
- **An example**, invented and marked as such everywhere, deleted after 7 days.

### What the public page guarantees

Between a change and the next sheet, a dish shows the allergens of the published sheet **and**
the ones of the kitchen now. It is marked "ask the staff" as soon as they differ, or when an
ingredient is not confirmed. An allergen that goes away stays until the next sheet, because
what is already cooked still holds it. A test makes hundreds of random changes and compares the
page after each one with its own calculation.

It cannot know what nobody typed: a new brand of stock that nobody declared is invisible.

### Access and data

- No account. A kitchen opens with a secret link (256 random bits). It is after the `#` of the
  address, which browsers do not send, then in a header: neither in a log nor in a `Referer`.
  The database only has its SHA-256. A lost link cannot be found again; it can be changed.
- The pages to print do not have the secret in their address, since browsers write the address
  on the paper.
- No personal data is asked. The name of a kitchen may be the one of a person.
- "Delete everything" deletes everything at once. The worker deletes what nobody opened for 400 days,
  so that the stall of a yearly event finds its recipes. Reading the public page does not count:
  a sheet that nobody looks after is a danger. It needs `database.enabled` in the chart of the
  worker.
- Limits: 64 KiB for a request, 240 requests a minute and 10 new kitchens an hour for an
  address, 200 new kitchens an hour in all, 500 ingredients, 300 recipes and 20 menus in a
  kitchen. The counters are in the memory of the api, so for one replica.

### What it costs to run

Measured on a development machine that was busy with other work, so only as an order of
magnitude:

- the api takes 82 MB instead of 80 MB, and 120 MB after 1300 public pages, 20 at a time;
- an ordinary menu: 64 public pages a second. The biggest kitchen (475 ingredients, 250 recipes): 9 a
  second, and some of them got a 503 with 20 clients at once;
- the sheet of that biggest kitchen (150 dishes) takes 52 kB in the database;
- one new dependency in the page, `qrcode-generator` (MIT, itself without dependency), which
  draws the QR codes in the browser. `axe-core` (MPL-2.0) is only for the tests.

## Trying it

It needs a PostgreSQL. With Docker, from `application/`:

```sh
make install
make run-postgresql
make migrate        # in another terminal
make run-api
make run-web        # in another terminal, then http://localhost:5173
```

"Look at an example" opens a kitchen where the stock has just changed. Say that it holds wheat
(gluten) and confirm it: one dish is to review, then version 2 can be published. If the stock is
confirmed as it was, the sheet is still right and stays at version 1.

The worker is only needed to delete the abandoned kitchens:

```sh
make run-redis
DATABASE_URL=postgresql://vps@127.0.0.1:5432/vps make run-run
```

These commands were run with a PostgreSQL and a Valkey started without Docker, through
`DATABASE_URL` and `REDIS_URL`: the two containers themselves were not tried.

To scan the QR code with a phone, the page must be served on an address that the phone reaches.

## What comes next

1. Sit with five cooks and watch them enter ten dishes. Everything below depends on it.
2. Have the starter list and the texts read by someone who knows food law. **Before any real
   use.**
3. A reminder to read the labels again. The date of each confirmation is already there.
4. A file to keep and to open again, for whoever is afraid of losing the link.
5. The barcode of a product, with [Open Food Facts](https://world.openfoodfacts.org/), as one
   more suggestion to confirm.
6. More languages for the public page and the printed sheet. The article 15 of the regulation
   asks for a language that the consumers of the country understand easily, so a kitchen in
   France needs French **before any real use**: this version only speaks English.

## Earning money

One kitchen with one menu stays free: it is what spreads. A caterer could pay about €5 a month
for events and a longer history. The better client is probably someone who has many kitchens: a
trade union, a town with its associations, an accountant, a teacher of food hygiene. None of
this was tested with anybody, and there is no payment in this version.

## Risks

- **A missing allergen can kill someone.** The person who confirms remains responsible, and the
  page says it. This does not remove the responsibility of whoever runs the service: ask a
  lawyer and an insurer before opening it.
- The starter list may be wrong or incomplete. It was not reviewed by a specialist.
- People may confirm without reading. The button repeats what is confirmed, but nothing can
  force someone to read a label.
- The law may change, and the text of its articles could not be read on Légifrance, which
  refuses automatic readers. The same goes for the page of the DGCCRF, only read through the
  extract of a search engine.

## Why it could fail

- The spreadsheet is free, is made once, and controls are rare. The pain may be too small.
- Whoever pays already has it in a larger tool. Whoever does not may not care.
- A restaurant that changes its menu every day needs an even faster entry.
- Without an account, there is nobody to write to, so no way to bring people back.
- Cooks do not look for software. Somebody they trust must show it to them.

The cheapest test is not more code: print the example, visit ten restaurants, and ask to make
their real sheet with them. If fewer than three finish it and display it, stop.
