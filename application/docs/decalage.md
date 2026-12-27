# Décalage

*Décalage* is the French word for a shift in time. It replays the past year of electricity of a
French home, half-hour by half-hour, with the three options of the regulated tariff (Base, Heures
creuses, Tempo). *Base* has one price at every hour. *Heures creuses*, off-peak hours, is cheaper 8
hours a day. *Tempo* follows the colour of the day: blue, white, or red for the 22 most expensive
ones. Then it moves one habit, such as the water heater, the car or the washing machine, and shows
what that alone would have changed.

The facts below were read in December 2026. Nobody was interviewed.

## The problem

Heures creuses and Tempo only pay for homes that use enough energy at the right time. A home
cannot know that from its bill, and comparison sites answer with the consumption as it was. The
useful question is the next one: what if the car charged at 1 a.m.?

Three things make it a question of now:

- **The option Base is closing** in the regulated tariff. It takes no new contract at 9, 12 and
  15 kVA. From 18 kVA it was removed in February 2026, and the contracts that still have it move to
  Heures creuses on 1 February 2027 ([CRE, deliberation 2026-147, annex B][annex]).
- **The off-peak hours are moving** for about 9.3 million homes until October 2027, some of them
  to the afternoon, with other hours in summer than in winter ([photovoltaique.info][hours],
  which cites Enedis).
- **The half-hours are hard to get.** The site of Enedis now gives them by files of 7 days: 52
  downloads for a year ([Next][next-7], and the readme of [edfbleu][edfbleu]).

The last point shaped the product. The energy of each *day* still comes in one file for a long
period. So Décalage works with **five files instead of 52**: a year of days, and one week of
half-hours per season. It knows the total of each day, and estimates its hours from the nearest
measured days of the same kind. To say how wrong that is, it hides the days that it knows, and
estimates them from weeks that are far away.

## How it counts

- **Power is not energy.** The curve gives the average power of a half-hour, in kW or W: the
  energy is half of it. The files of days give energy, in kWh.
- **The legal time of France**, whatever the clock of the computer. The day of the spring change
  has 46 half-hours, the one of autumn 50, and the hour that comes twice is told apart.
- **A missing half-hour is never a zero.** It counts for no option, and the subscription is
  shared in proportion to the known half-hours.
- **A Tempo day** starts at 6 a.m. and ends at 6 a.m. the next day. Its off-peak hours are always
  from 10 p.m. to 6 a.m.
- **The prices of today** are applied to the past year. The page gives their date and source, and
  each one can be changed.
- **A habit is only moved where the curve shows it.** Each day, the page looks around the given
  hour for the energy that the user described, above the quiet level of that day. It says on how
  many days it found it. The total energy never changes.

## What leaves the browser

Nothing of the curve, which shows when people sleep and when the home is empty. The files are
read in the page. The api only gives the prices and the colours of the Tempo days.

With a button, the user can keep a summary for a year: the energy of each month by tariff period,
the prices, the power, the off-peak hours and the habits as they described them. It holds no day
and no half-hour, but it does say at what time a machine runs. Its link has 256 random bits after
the `#`, and the database only keeps their hash. A button deletes it.

## Sources

| What | Source | Licence |
| --- | --- | --- |
| Prices from 1 August 2026, all taxes included | [CRE, on data.gouv.fr][prices], some checked against [annex B][annex] | not specified by the publisher |
| Colours of the Tempo days | [RTE, via Jour Tempo][tempo] | Licence Ouverte 2.0 |

- The prices are written in `api/src/vps_api/decalage/grid.json`. They change on 1 February and
  1 August, and **somebody must then update this file by hand**. After the date of the next change,
  the page says that its prices may be old.
- The licence of the prices must be cleared with the regulator before any commercial use.
- The colours were compared on 1,576 days with another open dataset, of Selectra: no difference.
  The worker reads the new ones when `TEMPO_ENABLED` is `true`. Otherwise the page knows them
  until 24 December 2026.

## The competitors

| Who | Price | What it does | What it does not |
| --- | --- | --- | --- |
| [Next][next] | article partly for subscribers | compares about 100 offers in the browser | describes no change of habit; needs a script or an extension to fetch the curve |
| Selectra, "analyse avancée" | free | reads 12 months from Enedis, with a consent | describes no change of habit; Selectra is a broker |
| EDF, Tempo simulator | free | uses the data of the meter, with a consent (seen in search results only) | is about its own offer |
| [edfbleu][edfbleu] | free, open source | Base, Heures creuses, Tempo | a command line, without changes of habit |
| Wattris (ADEME) | free | the use of average appliances | not the curve of the home |
| Ecojoko | €199, or €7.99 a month (according to Hello Watt) | a box that measures live | another need |

The absence of a feature means that their public pages do not describe it, not that it was tested.

## Who it is for, and how it could earn money

About 10 million homes let Enedis collect their half-hours, out of 37.5 million
([interview of Enedis][interview], undated, probably 2024). About 900,000 had Tempo at the end of
2025, according to Hello Watt.

A home asks this question once a year and expects a free answer: it is not the one who would pay.
The possible payers are those who give this advice as a job:

- **installers** of car chargers, water heaters and solar panels, who must show what a timer or a
  charger would save: a page with their name, about €20 to €40 a month;
- **energy advisers** of towns, housing associations and co-operatives: a yearly licence, with
  help.

These prices are guesses. A commission from suppliers is excluded: it would remove the only
reason to trust the answer.

## Why it could fail

- **The amounts are small.** In the invented example, the washing machine alone saves €13 a year.
  Only the water heater and the car matter, and many water heaters already run at night.
- **Five files are still work**, and a site with a consent asks for one click. That consent needs
  a contract with Enedis, which this product does not have.
- **Enedis can change its files** without notice, as it already did.
- **A free tool can copy it**: the hard part is a few hundred lines.
- An answer is needed once, so nobody comes back.

## The cheapest test of demand

Before any other code: ask ten installers of car chargers for the curve of one customer each, with
the consent of that customer, and send back the page printed. If fewer than three ask for a second one,
or none accepts to pay €20, stop. In parallel, watch five households try to get their five files:
if three give up, only the consent of Enedis can save the product.

## What is missing

- **No real file was read.** The formats come from public descriptions and from the code of other
  tools. The tests use files made to look like them.
- The market offers, which are often cheaper than the regulated tariff. The prices can be changed
  by hand, but only within the three shapes: no offer with free weekends or hourly prices.
- Solar panels: neither what they produce nor what they sell.
- The new monthly limits of the red days of Tempo, since November 2026: the page replays the days
  as they were, and predicts none.
- An alert when the prices change, which would be a reason to come back.
- The page is only in English, while most of the homes that it is for read French.

[annex]: https://www.cre.fr/fileadmin/Documents/Deliberations/2026/260715_2026-147_TRVE_Annexe_B.pdf
[edfbleu]: https://github.com/hekmon/edfbleu
[hours]: https://www.photovoltaique.info/fr/actualites/detail/heures-creuses-evolution-au-1er-decembre-2026/
[interview]: https://www.hellowatt.fr/blog/interview-sebastien-jumel-enedis
[next]: https://next.ink/217354/
[next-7]: https://next.ink/184867/
[prices]: https://www.data.gouv.fr/datasets/historique-des-tarifs-reglementes-de-vente-delectricite-pour-les-consommateurs-residentiels
[tempo]: https://www.data.gouv.fr/datasets/historique-des-couleurs-tempo-depuis-2014-jours-bleus-blancs-et-rouges
