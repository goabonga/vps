#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-POL-07")

= Definitions

- *Event*: something unusual. An alert, a refused access, a message from a third party.
- *Incident*: an event that affects, or may have affected, confidentiality, integrity or availability.
- *Personal data breach*: an incident that affects personal data.

= Rules

+ Every incident is written down, even when it is repaired in five minutes.
+ Protect first, keep the traces next, repair afterwards.
+ Every key that may have been read is replaced.
+ Nothing is denied or played down. What is known is said, and when more will be known.
+ Each serious incident ends with an analysis of the causes.

= Severity

#table(
  columns: (2.2cm, 1fr, 1fr, 3.2cm),
  table.header[Level][Criterion][Example][Start of the work],
  [1, critical], [Takeover, leak of a vital key or of personal data], [An unknown commit is deployed], [At once],
  [2, serious], [Service stopped for more than 10 minutes, or loss of data], [The server no longer answers], [As soon as it is known],
  [3, limited], [Small effect, or a near miss], [A deployment fails], [Within the day],
)

#to-validate[the levels and the delays]

= Sequence

+ *Judge.* What is seen, since when, what is affected? Give a level.
+ *Contain.* Remove the access, stop the pipeline, close the port. Do not switch the server off without a reason: the
  memory and the logs would be lost.
+ *Keep.* Copy the logs and the state outside the server, with the time and the digest of the copies. The logs are
  deleted after 14 days.
+ *Tell*, according to the next table.
+ *Repair.* Rebuild rather than clean after a takeover. Replace the keys.
+ *Verify* that the service is healthy and that the way in is closed.
+ *Learn.* Within ten days: causes, what helped, what was missing, actions. Update the risks.

= Whom to tell

#table(
  columns: (3.8cm, 1fr, 1fr),
  table.header[Who][When][How],
  [CNIL, the French data protection authority], [Personal data breach with a risk for people: 72 hours at most after becoming aware of it], [Online notification, on cnil.fr],
  [The people concerned], [High risk for them: as soon as possible], [Direct message],
  [Police], [Intrusion, theft, blackmail: file a complaint], [Police station],
  [CERT-FR, the national response team, and the public assistance service], [To report or to ask for help], [cert.ssi.gouv.fr, cybermalveillance.gouv.fr],
  [OVHcloud, GitHub, DNS], [Account or service affected], [Support of the supplier; customer numbers in the private sheet],
  [The person who reported], [3 business days for the acknowledgement], [Address published in #path("SECURITY.md")],
  [The visitors], [Service stopped, or an effect for them], [#todo[channel outside the server]],
)

#todo[insurance or contract that asks for a declaration: none, or which one]

= What is done

- A reporting policy is published: #path("SECURITY.md"). The private reporting of GitHub is enabled since 24 December 2026.
- Error messages and their causes are documented: #path("docs/operations/failures.md").
- The project tells its failures and their corrections: #path("docs/history.md").
- Runbooks are proposed, not merged, including for a compromised server or account (pull request 111).

= What is not done

#gap(title: false)[
  - No alert warns of an incident (NC-03).
  - No exercise took place, no contact was tried.
  - No automatic copy of the logs, hence fragile traces (NC-09).
  - The private reporting of GitHub was never tried (NC-06).
]

= Incident register

The register starts with the ISMS. *No incident is written in it on 24 December 2026.* This does not mean that there was
none: nothing was looking for them. The two deployments corrected on 24 December 2026 (pull requests 87 and 88) are older
than the register. They are cited as experience in risk R-11.

Fields of an entry: number `INC-year-number`, dates of start, detection and end, level, description, affected data,
measures, people told, causes, actions, date of closure.
