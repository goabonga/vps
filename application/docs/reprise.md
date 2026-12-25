# Reprise

*Reprise* is a French word for something that comes back, and for the mending of a cloth.

A web agency sends the reports of its own tools (axe-core, Lighthouse or pa11y, in JSON) after each
round of work. Reprise recognises **the same fault from one report to the next, even when the markup
was rewritten**, groups the occurrences into the few components that cause them, says who cannot do
what, and only calls a fault corrected when the next report proves it.

This is a proposal. It is not deployed.

## The problem, and for whom

A small agency receives an accessibility audit as a spreadsheet. It corrects half of it, a new
version of the site goes online, and nobody can tell any more which lines are still true. The next
report of a tool has other selectors and other counts, so it does not help.

What we know:

- In the [WebAIM Million of 2026](https://webaim.org/projects/million/), 95.9 % of the home pages
  had failures that a tool detects, 56.1 for each page on average. Most are the same few: low
  contrast on 83.9 % of the pages, missing alternative text on 53.1 %, missing labels on 51 %. A
  thousand lines often come from ten components.
- Tools see a part only. In 2018, the British Government Digital Service put 142 barriers in a page
  and [the best of 13 tools found 40 %](https://alphagov.github.io/accessibility-tool-audit/) of
  them, axe 29 %. Deque, which makes axe, says
  [57 %](https://www.deque.com/automated-accessibility-coverage-report/) by counting issues, from
  its own audits.
- That faults lose their identity is a known defect of existing tools. Siteimprove
  [documents it](https://help.siteimprove.com/support/solutions/articles/80001177552-why-do-reviewed-issues-sometimes-reappear-):
  when the markup changes, an issue that was reviewed can appear as a new one.

The law makes it more pressing, for some:

- The [European Accessibility Act](https://www.legislation.gov.uk/eudr/2019/882/chapter/II/adopted)
  (directive 2019/882) applies to services such as online shops since 28 June 2025. Microenterprises
  that provide services are exempt: fewer than 10 people, and at most 2 million euros a year. Many
  customers of small agencies are in this case.
- In France, the fraud control office (DGCCRF)
  [checks the online shops](https://handicap.gouv.fr/sites/handicap/files/2025-07/Fiche-conso-DGCCRF.pdf).
- A [law firm](https://www.victorisavocat.com/blog/accessibilite-produits-services-decret-2026-883-e-commerce)
  writes that a decree of September 2026 sets fines of 1,500 to 7,500 euros for each breach. *Not
  verified* in the official journal.
- The French public bodies follow the RGAA (*Référentiel général d'amélioration de l'accessibilité*,
  the accessibility standard of the French State), 106 criteria, and publish
  [a statement](https://accessibilite.numerique.gouv.fr/obligations/declaration-accessibilite/) that
  lists what is not accessible. A version 5 was
  [announced for December 2026](https://www.blogdumoderateur.com/accessibilite-numerique-version-5-rgaa/);
  whether it is out was not verified, and Reprise uses version 4.1.

Nobody was interviewed. That small agencies lose track, and would pay not to, is a guess.

## What exists

Prices were read in December 2026.

| Product | Price | Compared with Reprise |
| --- | --- | --- |
| [Pope Tech](https://pope.tech/pricing) | free for 25 pages, then from $25 a month | crawls the site itself, follows the counts, complete |
| Siteimprove, Level Access, Deque | on request | large suites; Level Access has an [automatic matching](https://www.levelaccess.com/blog/introducing-auto-match-findings/) of findings, whose method it does not tell |
| AAArdvark, PageAudit, Accessible Web RAMP | about $29 to $99 a month (*not verified*: read on comparison sites) | crawl and follow issues, some with manual findings |
| Accessibility Tracker | not found | imports the spreadsheet of an audit and follows it |
| [Ara](https://ara.numerique.gouv.fr) | free, open source, by the French State | manual RGAA audits and statements; it runs no tool |
| A spreadsheet | free | what most people have |

What is different here:

- **A correction is proved.** The page was looked at again, and the rule was run again. Otherwise
  Reprise says "not looked at".
- **It asks when it hesitates.** Two faults that are only a little alike become a question, and the
  old one is not counted as corrected before the answer.
- **It never visits the site.** This works for a site behind a password, and in a pipeline.
- **No account.**

A competitor could copy each of these. The recognition is the hardest part, and it is a few hundred
lines.

## How a fault is recognised

An element is described by what survives a rewrite: its name, its label, its text, the address of its
link or its image, what is around it, the pages where it is, and those of its classes that a tool did
not generate. Its position is not used.

1. The occurrences of a rule that share this description are one component.
2. The same description in the next report is the same fault.
3. Otherwise, the closest known fault that disappeared is compared with it. Clearly alike: the same.
   A little alike, or two candidates that are too close: a question.
4. Two names that contradict each other are never joined alone. A person can join and take apart, and
   the answer is kept.

### Measured, on two invented sites

With axe-core in a real browser, and faults planted and marked, so that the truth is known. "Asked"
means that a person has to answer.

| Rewrite | Faults in both | Recognised | Asked | Wrong | By the selector | By the HTML |
| --- | --- | --- | --- | --- | --- | --- |
| first site, all the markup | 12 | 11 | 1 | 0 | 5 | 2 |
| second site, WordPress to utility classes | 14 | 11 | 3 | 0 | 5 | 0 |

The two last columns are what a comparison of the selector, or of the HTML, finds of the same faults.

**These numbers prove little.** The thresholds were tuned on the first site. The second one was made
afterwards and nothing was tuned on it, but the same author wrote both. Real sites will be worse.

## What the first version does

- Reads axe-core, Lighthouse and pa11y, and lists of them: one report is several pages.
- Reads a tool that was asked to speak French the same way: the rules are recognised by their code.
- Takes what a person found, with the criterion of the RGAA.
- Shows a thread for each fault: present, partly corrected, corrected, come back, not looked at.
- Keeps what people said: announced as corrected, checked by hand, set aside with the reason. When a
  later report contradicts them, it says so.
- Exports the state of the work, as a text, a spreadsheet and a page to print, with the criteria that
  no tool was about. It may help to write a statement.
- Gives a link to read, and a key for a pipeline that can only send.

### What it does not do

- It does not say that a site conforms to anything, and writes no accessibility statement.
- It does not replace an audit, nor people who use assistive technologies.
- It runs no tool, and calls no address found in a report.

## Safety and data

- The secret of a link has 256 random bits, after the `#` of the address, which a browser sends to no
  server. The database only keeps its hash. A lost link cannot be found again.
- The files are not kept. For each fault and page, a short extract of the HTML is, without the values
  of the fields, the email addresses, the long numbers and the secrets of the links. **This cleaning
  cannot be complete**: a text of the page may name somebody.
- A site is erased at once with a button, or 365 days after its last visit; an example, after 7 days.
  Those that expired open nothing, but their rows only leave when somebody creates a site.
- A report is at most 4 MB, 200 pages and 20,000 elements. The page first removes from the files what
  is not used.
- The limits of requests are counted in memory, by address of the client. Behind the gateway of the
  cluster, all the visitors may have the same address, and share them.

## How it could earn money

- **Free**: one site, a few reports. It is also what an agency shows to a customer.
- **Agency**, 29 to 49 euros a month: every customer site, the logo of the agency on the state of the
  work, longer history. This is a guess, under the price of the suites that crawl.
- **Auditors**: the spreadsheet of a manual audit becomes a list that is followed, sold with the
  second visit.

## Why it could fail

- An agency that already runs axe in its pipeline refuses every new fault there, and needs no
  follow-up.
- Pope Tech is good, cheap, and runs the tools itself. Asking for JSON files is a real obstacle to
  people who do not write code.
- Small customers are exempt from the act, and may not pay for this work at all.
- A wrong recognition hides a fault. One that is seen destroys the trust in all the others.
- Component libraries already carry a stable identifier; there, the recognition is worth less.

## The cheapest test of the demand

1. Ask ten small French agencies for two reports of the same site, some months apart, and show them
   what Reprise makes of them. It is also the only honest measure of the recognition.
2. Look at one thing: do they send a third report without being asked?
3. Propose 29 euros a month to those who did. Fewer than two out of ten: stop.

## What is missing

- Real sites: see above. The answers of people to the questions would be the data to tune with.
- Reading the spreadsheet of an audit, which is where the problem starts.
- A report of pa11y after one of axe-core or Lighthouse makes new faults: its default rules have other
  names. axe-core and Lighthouse have the same ones, and are recognised.
- Any message: somebody must come back to the page.
- Other languages: the page is in English only, while the first customers would be French. The words
  that say who cannot do what cover the common rules; the others show the words of the tool.
- A regular task to erase what expired.
- An attack of ZAP with a secret: it only attacks from outside.
- A try with a screen reader, and by people who use one. axe and the keyboard were checked, and they
  see a part only, here too.

## Sources of the texts

The criteria in `web/src/rgaa.json` keep the numbers of the
[RGAA 4.1.2](https://accessibilite.numerique.gouv.fr/methode/criteres-et-tests/) of the French State.
Their English descriptions are ours: short, without the special cases, and **not the official text**,
which is in French, under the
[Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/), an open licence of the
French State. The page says so. The text of the WCAG is not copied: only its numbers are. The words
that say who cannot do what were written for Reprise. The font, Atkinson Hyperlegible, is under the
SIL Open Font License 1.1.
