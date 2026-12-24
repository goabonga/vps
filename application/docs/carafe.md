# Carafe

What the official analyses say about the tap water of a town, in plain words: the last results,
the limits that apply, what exceeded them and since when, and **what nobody looked for**. The sheet
can be printed, or shown in the page of another site.

The page is in English. The official conclusions stay in French, as published, with an explanation
in English that is not the official text.

This is a proposal. It is not deployed, and the questions to the public service are off by default.

## The problem, and for whom

The French state analyses the tap water of every town and publishes everything: more than 300,000
samples and about 12 million analyses a year
([data.gouv.fr](https://www.data.gouv.fr/datasets/resultats-du-controle-sanitaire-de-leau-distribuee-commune-par-commune/)).
The data is open, but easy to misread:

- **A limit is not a reference.** A
  [limit](https://sante.gouv.fr/le-controle-de-la-qualite-de-leau-du-robinet) is about health. A
  reference tells how well the plant and the pipes work.
- **"Not in the results" is not "good".** Most samples look for a few dozen things only.
- **"<0,05" is not zero**, although the service gives the number 0 beside it. Sometimes the
  laboratory cannot even see as low as the limit: nobody can then tell.
- **A town may have several waters**, one by network.
- **A result is old when it is published.** On 24 December 2026, the last sample of the centre of
  Paris was of 30 June.
- **"Conforme" may come with an advice.** On 14 October 2026, the official conclusion for a network
  of Chartres is that the water conforms, then that infants under 6 months should have less of it,
  because of perchlorate, which has no limit in this data.

Who it is for: a local journalist, an association, or the town hall of a small town. A mayor must
display the results in the town hall
([leaflet of a regional health agency](https://www.bourgogne-franche-comte.ars.sante.fr/media/27745/download),
in French; the text of the law itself was not checked). Carafe does not replace this display.

**Nobody was interviewed.** That they want such a sheet is a guess.

## What exists

Read in December 2026. Everything is free for the reader.

| Tool | Compared with Carafe |
| --- | --- |
| The site of the ministry of health | the reference: the official bulletin, sample by sample |
| [Dans mon eau](https://dansmoneau.fr) (Générations Futures, Data For Good) | a map of five groups of pollutants, without the bacteria; [more than a million visits](https://localtis.banquedesterritoires.fr/bibliotheque-des-actualites/pesticides-dans-leau-potable-generations-futures-pointe-les-zones-dombre-de-la-surveillance) |
| [The map of Que Choisir](https://www.quechoisir.org/app/carte-eau/) | rates over January 2023 to June 2025, without PFAS |
| [Potable](https://f-droid.org/packages/io.github.mgdx.potable/) | **the closest**: an open source Android app on the same data, with networks, curves, limits and "not analysed since" |
| EauChezMoi, and the apps of water companies | an app for the public, not looked at in detail |

What we did not find elsewhere, all together: a page to print or to embed, that starts from what
exceeded and since when, lists what was not looked for, and says when a result cannot be compared
with its limit. None of this is a barrier: Potable could add a web page in a few weeks.

## How it could earn money

The reader never pays. Two guesses:

- **A town hall or a water board** pays for a sheet with its own words beside the official ones, a
  message when a new result exceeds a limit, and an archive. The only price that we found nearby is
  the software of a touch screen for town halls,
  [210 € a year without tax](https://panneaupocket.com/wp-content/uploads/2025/04/reglement-jeu-concours.pdf)
  in the rules of a contest. A hundred towns at this price would be 21,000 € a year.
- **A local newspaper** pays for the sheets of all the towns of its area.

## Why it could fail

- The data is free and good free tools exist. People may only look once, after a scandal.
- A town hall may not want to show what exceeds, and it already has the official bulletin.
- Everything rests on one public service, which promises no availability. It answered "Bad Gateway"
  three times while this was written.
- One wrong sentence about the water of a town would cost all the trust.

**The cheapest test of demand**: print the sheets of ten towns with a limit exceeded, send them to
their town hall and to the local newspaper, and count who asks for the next one. Two weeks, no code.

## How it reads

- A result is compared with the limit published beside it, never with a list of ours. Results in
  another unit, or that the laboratory cannot tell, are "undecided", never "within".
- An excess is told by sampling point. A plant upstream may give only a part of the water, and the
  sheet says which part.
- "Since when" gives the last good result before, and says when there is none in five years.
- The official conclusions are quoted word for word, in French. **They are not translated**: the
  English beside them gives the official flags of the sample, and what the words are about, such as
  infants or a restriction. A conclusion may name a restriction only to say that none is needed.
- The last conclusion that speaks of the use of the water is shown first. It is found **by its
  words, so some may be missed**.
- What is measured has an English name of ours, for the 900 most frequent codes (99.7% of the
  results of 2026). The official name is beside it, or alone when we have none.
- Twelve substances that people ask about are always listed, also when nobody looked for them.

It does not say whether the water can be drunk, and gives no advice on health. For a restriction,
only the town hall, the operator and the regional health agency count.

## The data

- The source is [the API of Hub'Eau](https://hubeau.eaufrance.fr/page/api-qualite-eau-potable),
  under the *Licence Ouverte 2.0*, which each sheet credits. Only the code of a town or of a network
  is sent, never anything about the reader.
- The api only calls `hubeau.eaufrance.fr`, when `HUBEAU_ENABLED` is `true`. An answer is limited to
  16 MB and a sheet to 60 questions. Two sheets are read at once, and at most 300 questions are
  started in an hour.
- The database keeps the copies of the towns and networks that somebody opened, never who opened
  them. A copy is asked again after 7 days, and deleted after 90 days without a reader or beyond
  1,500 copies. When the service is away, the last copy stays, with its date.
- No account and no cookie.
- The names of the towns come with the code. To renew them, download the yearly file of the dataset
  and run `python -m vps_api.carafe.towns` on its `DIS_COM_UDI` file.

## Try it

In `application`, each command in its own terminal:

```sh
make install
make run-postgresql
make migrate
HUBEAU_ENABLED=true make run-api
make run-web          # http://localhost:5173
```

*See the example* shows an invented town, and needs neither the setting nor the network. The first
opening of a real town takes from a few seconds to more than a minute.

## What is missing

- No message when a new result comes.
- No comparison between towns.
- Only five years of history, and only for what exceeded.
- The private wells and the pipes of a building are not in this data.
- No translation of the official conclusions, which somebody who does not read French cannot judge.
- Nobody but us checked the English names.
