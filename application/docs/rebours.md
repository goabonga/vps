# Rebours, a crop plan that starts from the baskets

A small market gardener sells weekly baskets: "40 baskets a week from May to November, with these
vegetables". Rebours (from the French "à rebours", backwards) starts from that promise and goes
back to what must be sown, when, and on how many beds.

It is a proposal, to try and to judge. No grower has tried it, and none was interviewed.

## What it does

- **The promise**: the vegetables, the weight in a basket and the weeks. The page shows each
  basket of the season, the weeks that are thin, and why a vegetable is missing.
- **The beds**: a map of the beds, week by week, cut in quarters. A bed that two plantings want at
  the same time is hatched, and told in words. The second one waits, and so do its baskets.
- **The season**: a late sowing or a lost crop is noted on its planting. The coming baskets
  change at once. The page says what can still be sown, and which weeks that saves.
- **The assumptions**: every value with its source, to correct.
- **The sheet**: the weeks with boxes to tick, the map of the beds and the assumptions, to print
  in landscape for the wall of the shed. The secret link is not on it.

The example, an invented farm in the middle of July, opens in one click.

## How it calculates

For each vegetable, the first week that nothing covers asks for a planting, that many days
earlier. When this date is not safe because of the frosts, the nearest safe one is taken, and the
weeks that it cannot reach stay empty, with the reason. The area is the weight of the baskets,
divided by the yield less a margin, rounded up to a quarter of a bed.

The plantings are then placed on the beds, in the order of the season. When there is no room, a
planting is booked on the bed that is free the soonest. A planting that is late may push the next
one.

It does not know:

- the slower growth of autumn, nor the frost that ends the summer harvests: a cucumber may be
  promised for a week that comes after the first frost;
- the rotation of the families, the varieties, the quantity of seeds, the time of work;
- beds of several sizes, nor the difference between two tunnels.

## Where the values come from

None of them is a promise, and none describes a farm that sells baskets. The page says so, and
shows the source of each value beside it.

| Values | Source | Licence | What it is worth |
| --- | --- | --- | --- |
| Yields of 17 vegetables | [Eurostat, apro_cpsh1](https://ec.europa.eu/eurostat/databrowser/view/apro_cpsh1/default/table), France, 2020 to 2024, harvest divided by area | [reuse authorised](https://ec.europa.eu/eurostat/help/copyright-notice) when the source is named | averages of whole fields, often mechanised; the share under glass is taken away for the tomato and the cucumber |
| Yields of the chard, the kale and the turnip; days in the bed | [USDA, Agriculture Handbook 323](https://www.govinfo.gov/content/pkg/GOVPUB-A-PURL-gpo23086/pdf/GOVPUB-A-PURL-gpo23086.pdf), 1967, table 6 | work of the government of the United States, public domain | written for the Caribbean; the middle of a wide interval |
| Planting dates; weeks as young plants | [USDA, Home and Garden Bulletin 202](https://webarchive.library.unt.edu/eot2008/20081204200745/http://agnic.msu.edu/hgpubs/modus/morefile/hg202_85.pdf), 1985, tables 4 and 5 | the same | for gardens of the United States, by dates of frost; an archive, not a current recommendation |
| Weeks of harvest, weeks in store, weight in a basket, weeks gained in a tunnel, margin | none | | guesses, shown as "no source" where they are used for a vegetable |

## The problem, and how sure it is

At a [meeting of growers on planning](https://ferme.yeswiki.net/maraichage/files/CompteRenduJourneeDEchangeSurLaPlanifica_fichierfichier_CRPP_Elz_merged_20231025165320_20231025165320.pdf_)
in Florac, in October 2023, the report says that they need to plan better. Some start from their
plots, others from their sales. They use a notebook or a spreadsheet, where what was done is hard
to compare with what was planned.

[MIRAMAP](https://miramap.org/wp-content/uploads/2024/07/Plaquette_MIRAMAP_2024_web.pdf) counts
about 2300 AMAP, the French groups that buy baskets from a farm, and 4800 farmers who deliver
them. It is an estimate of 2022, and not all of these farmers grow vegetables.

One meeting and one estimate are not a proof of demand.

## What already exists

| Tool | Price, as published in 2026 | What it already does |
| --- | --- | --- |
| [Elzeard](https://elzeard.co/tarifs) | €30, €60 or €90 a month without tax by area, €20 for a small or new farm | plans from the volumes to produce or from the areas, with default yields, scenarios and a forecast of the harvest |
| [Brinjel](https://brinjel.com/en/pricing) | €5, €10 or €30 a month | series with durations and expected yields, tasks, a map of the beds that only offers the free ones, printing |
| Qrop | free | a crop plan on the computer with a good estimate of the seeds; its last change is of November 2022 |
| [Tend](https://tend.com/pricing) | free, then 30 or 75 $ a month | planning, tasks, harvests and sales, in English |
| A spreadsheet | free | everything, for who built it |

So the backward calculation is **not** new: Elzeard accepts volumes, and the report of Florac
describes it. What we did not find in the public pages of these tools is the basket itself as the
unit: which weeks are thin, for which reason, and what an accident of July takes from the baskets
of September. We read their pages and did not try their paid versions, so it may exist.

## How it could earn money

A subscription for a season, of about €40 to €60, under the yearly price of the tools above. Or a
licence for the structures that train and follow new growers, who need a first plan with nothing
to start from. Neither price was tested.

## Why it could fail

- A grower with five seasons has a spreadsheet that works, and knows more than these averages.
- A beginner needs the values most, and the ones here are the weakest part. A wrong plan costs a
  season.
- It is used a few days in winter, and may be forgotten in July, when noting a loss matters.
- Elzeard or Brinjel can add a view of the baskets in a few weeks.
- Few farms, with little money, often helped by free tools.

## The cheapest test of the demand

In January, ask ten growers who deliver baskets for their plan of last year. Enter it here with
them, in an hour, with their own yields. Then ask which weeks were really thin. If the page finds
fewer than half of them, the calculation is not worth more work. If it does, print the sheet, and
call in July: is it on the wall, and did they note a loss? Ask three of them to pay for the next
season.

## What is kept

A plan has no account: a link holds its secret, 256 random bits after the `#`, which a browser
does not send to the server of the page. The database only keeps its hash. The page asks for no
name of a person and no address. A plan is no longer served 400 days after its last opening, and
its owner can delete it at any time. Whoever has the link can read and change the plan. A lost
link cannot be found again.

## What is missing

- values given by growers of the region, before anything else;
- the frost and the slower autumn in the calculation, and the rotations;
- the harvest really weighed, to correct the yields for the next year, and the copy of a plan
  from one season to the next;
- a sheet that stays readable with many quarters of beds: the smallest blocks are only named by
  two letters;
- a limit of the rates that holds with several replicas, and behind a gateway that hides the
  addresses;
- a page in French: the growers and the AMAP that it is meant for are in France, and it only speaks
  English;
- a search for the name: another product may already be called Rebours.
