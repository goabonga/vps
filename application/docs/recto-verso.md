# Recto Verso

A product proposal. It reads a French electronic invoice and tells in plain words what is wrong,
where, and how to correct it. This page holds what was found before and while writing it, in December 2026.

## The problem

In France, every company must be able to receive electronic invoices since 1 September 2026. The
large and medium ones must also send them. The small ones must send them from 1 September 2027
([service-public.gouv.fr](https://www.service-public.gouv.fr/entreprendre/actualites/A15683)).
An invoice that is not electronic when it should be costs 50 €, up to 15,000 € a year
([service-public.gouv.fr](https://entreprendre.service-public.gouv.fr/actualites/A18802)).

Factur-X, the usual format of small firms, is a PDF with an XML file inside. People read the PDF,
the *recto*. Software reads the XML, the *verso*, and pays from it. Two things go wrong:

- **The two faces disagree.** The PDF shows an advance or a new bank account that the XML ignores.
  Nobody sees it, since nobody reads the XML.
- **The XML breaks a rule.** The answer is a code such as `BR-CO-15` and a technical sentence, or
  nothing at all: on a forum of Sage, a user
  [could not learn why an invoice was refused](https://communityhub.sage.com/fr/sage-active/f/facture-electronique/273487/difficulte-d-emission-d-une-facture-electronique).
  The cause was a SIRET where a SIREN was expected.

The trade press reported between 7% and 32% of refused invoices a day in the first week, mostly
for identifiers that are missing or wrong
([comparatif-facture-electronique.fr](https://www.comparatif-facture-electronique.fr/bilan-demarrage-facturation-electronique-premiers-chiffres/)).
This is a secondary source: no official figure was found.

## What it does

- It compares 11 fields of the XML with the text of the PDF, and shows both on the invoice.
- It checks the rules listed below, with the place of each fault in the XML.
- It looks for the French words of an invoice, such as *Net à payer* (the amount due) and *escompte*
  (the discount for early payment). When the law asks for a mention, it gives the French sentence to
  copy, with an explanation in English.
- It writes the message to send to the maker of the invoicing tool.
- On request, a logbook keeps the codes of the faults of one tool, version after version. A command
  fills it from a test pipeline.

## What it checks

The codes that start with `BR-` are the ones of the European standard EN 16931. Those that start
with `RV-` are our own. Every text was written for this product. No official schema or rule file is
in the repository.

| Subject | Codes |
| --- | --- |
| Fields that must be there | `BR-01` to `BR-07`, `BR-09`, `BR-11`, `BR-12` to `BR-16`, `BR-21` to `BR-26`, `BR-45` to `BR-48`, `BR-61`, `BR-62`, `BR-63`, `BR-CO-04`, `BR-CO-18`, `BR-CO-26` |
| Sums | `BR-CO-10` to `BR-CO-17`, `RV-LINE` |
| Numbers and dates | `BR-27`, `BR-DEC-*`, `RV-NUMBER`, `RV-DATE`, `RV-DUE` |
| VAT by category | `BR-CL-17`, `BR-*-02`, `BR-*-05`, `BR-*-08`, `BR-*-10`, `RV-RATE` |
| Identifiers | `BR-CO-09`, `RV-SIREN`, `RV-VAT`, `RV-IBAN`, `RV-ADDRESS` |
| The two faces | `RV-FACE-*`, `RV-ATTACHED`, `RV-PROFILE`, `RV-MENTION` |

It does **not** check the official XML schemas, most lists of codes, the rules of the French
standard AFNOR XP Z12-012, the PDF/A-3 format, whether a company exists or is in the directory, nor
the rules of the EXTENDED profile and of public buyers. The page says so with each result. It is not
an approved platform, sends no invoice and guarantees no conformity.

The rules were compared with the official ones of the European Committee for Standardization,
[version 1.3.17](https://github.com/ConnectingEurope/eInvoicing-EN16931), run apart from this
repository because their licence is the EUPL:

- on its 34 published examples, no `BR-` fault of ours was a false alarm;
- on 678 files made by changing one thing in valid invoices, the official rules refuse 460. Recto
  Verso says something about 439 of them, and nothing about 21.

## What it keeps

- An invoice is read in memory, in a process of its own with little memory and time, and forgotten.
- A logbook keeps its name, and for each check: the date, the version of the tool, the format and the
  codes of the faults. No amount, name or number of an invoice.
- The link of a logbook is its only key. The database only has its hash. A logbook is deleted by a
  button, or after 365 days without a visit.

## Who does it already

| Tool | Price seen in December 2026 | Difference |
| --- | --- | --- |
| [B2Brouter](https://www.b2brouter.net/fr/factur-x-validator), ecosio, Tailride | free | they validate or show the XML |
| [Apify, France e-invoice validator](https://apify.com/kamerozkan/france-einvoice-validator.md) | $7 for 1,000 invoices | an API; says that it does not prove that the PDF and the XML agree |
| [Apify, Factur-X toolkit](https://apify.com/rigel/facturx-toolkit) | $0.015 per validation | an API, with some messages in French |
| [Invopop](https://www.comparatif-facture-electronique.fr/invopop-facturation-electronique-avis/) | from 50 € a month | creates and sends invoices |

No tool that compares the amounts of the page with the XML was found. The search was short, so one
may exist.

## How it could earn money

The page stays free: a small firm has this problem once, and will not subscribe. The payer is **the
maker of an invoicing tool**, or the agency that maintains one. They have the fault at each release
and answer the angry customers. A price to try: 29 € a month for private logbooks, the check in the
pipeline and a page with their name to give to their customers.

## Why it could fail

- The approved platforms may explain their refusals well enough. They see every invoice, and we
  only see those that somebody brings.
- The free validators may add the comparison: it is a few hundred lines.
- The page is in English, and most small French firms want French. The makers of tools can read it;
  their customers, less so. A real launch in France needs French texts.
- After the rush of September 2027, most tools will be right.
- Reading a PDF is a guess. An unusual layout gives "not found", and a false contradiction would
  cost the trust of the reader. It was only tried on invoices made for the tests.
- An invoice is confidential. Some will refuse to send it to a site that they do not know.

## The cheapest test of the demand

Take 20 public messages of people whose invoice was refused, on the forums of the invoicing tools.
Offer each of them to read their file. Then show the logbook to 10 makers of small tools and ask
for 29 €. Stop if fewer than 5 files show a fault that their platform did not explain, or if no
maker pays. Nobody was interviewed yet.

## What is missing

- Real invoices: the layouts of the ten most used tools, to measure the false contradictions.
- The French rules of AFNOR XP Z12-012. The copy that was found forbids its use by an artificial
  intelligence, so its rules were not used. A person must read it and decide.
- The PDF/A-3 checks, for which the free tool veraPDF exists. The PDF files of the examples are not
  PDF/A-3 either.
- The scanned PDF, which has no text to compare.
- A check that the name is free to use as a trademark.
- The limits of requests are counted by each replica, for each address. Behind the gateway of the
  cluster, it was not checked that the api sees the address of the visitor.
