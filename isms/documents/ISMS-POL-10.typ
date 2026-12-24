#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-POL-10")

= Classification

#table(
  columns: (2.6cm, 1fr, 1fr),
  table.header[Level][Meaning][Examples],
  [public], [Everybody may read it], [The code, the images, the published pages],
  [internal], [Useful to an attacker, without giving an access], [The policies, the calendar],
  [confidential], [Gives an access, or describes a weakness, or concerns a person], [The keys, the states, the risk register, the logs],
)

== Rules

+ Without a mark, information is internal.
+ What is confidential goes neither to a public repository, nor to an issue, nor to a third party that is not evaluated. The
  documents of the ISMS follow the decision below.
+ A document of the ISMS shows its classification on each page.
+ Confidential information is handed over through an encrypted channel, to a named person. An intermediate file is deleted.
+ *A key is never written in a document*, even a confidential one.

== The documents of this system are public

#note(title: "Decision")[On 24 December 2026, the owner decided that the whole ISMS lives in the public repository of the
platform for now, and that the way to encrypt the sensitive files will be chosen later. Each document is therefore
classified "public".]

The register also keeps the classification that each document would have without this decision. The risk register, the
statement of applicability and most policies would be confidential: they describe weaknesses. This says what to encrypt
first (#ref-doc("ISMS-REG")).

*Publishing is not reversible.*

- The history of Git keeps every version, also after a file is deleted, changed or encrypted.
- The forks, the clones, the caches and the published releases cannot be called back.
- An encryption decided later only protects what is written after it. What is already published stays readable, and must be
  considered as known by an attacker.

What follows from it:

+ Before each publication, the whole change is read as a stranger would read it.
+ A document holds no secret, no private address, no name of a private person and no detail of a computer or of a place.
+ A weakness is described as far as needed to correct it, without the way to use it.
+ What does not follow these rules goes to the private sheet, outside this repository.
+ The weaknesses that are published are corrected first.

This choice is risk R-21. The owner has not accepted it in writing yet. #to-validate[risk R-21, and what to encrypt]

== Durations

#table(
  columns: (1fr, 3.4cm, 5cm),
  table.header[Information][Duration][Where to see it],
  [Logs in Loki], [14 days], path("kubernetes/components/loki/loki.yaml"),
  [Measures], [15 days or 2 GB], path("docs/reference/components/prometheus.md"),
  [Complete deployment plans], [7 days], path("infra/configs/production/config.yaml"),
  [Journal of the system on the server], [Not set], [-],
  [Records of the ISMS], [3 years, proposed], ref-doc("ISMS-REG"),
)

= Personal data

== What exists

- The application stores nothing: its database has no table, and the code of the page writes no cookie.
- The journal of the system may hold the IP addresses of those who connect, or try to, over SSH and the VPN. It is kept for
  14 days in Loki.
- The reporting mailbox receives the addresses of those who write.
- The suppliers process their own connection data.

This list comes from the code. The real content of the logs was not verified on the server.

== First version of the record of processing

#table(
  columns: (2.6cm, 1fr, 2.6cm, 1fr, 2.6cm),
  table.header[Processing][Purpose][Data][Proposed legal basis][Duration],
  [Security logs], [Find a failure or an attack], [IP address, date, account], [Legitimate interest: protect the service], [14 days],
  [Report of a flaw], [Answer and correct], [Address, message], [Legitimate interest], [#todo[duration]],
)

Controller of the processing: its name and its contact are kept in the private sheet until the notice of the site is
written. #to-validate[these legal bases and durations, with
advice if needed]

== Rules before any new data

+ Describe the purpose, then only take what is necessary.
+ Set a duration, and code the deletion with the feature.
+ Tell people what is done, and how to ask for access or deletion.
+ Complete the record of processing.
+ Verify whether an impact assessment is required.
+ Have a backup in service, and a deletion procedure that takes it into account.

= What is not done

#gap(title: false)[
  - The site has neither a legal notice nor information about data. What it must show is still to be confirmed.
  - No procedure answers a request for access or deletion.
  - The secret scanning and the push protection of GitHub are enabled since 24 December 2026, but their effect was not
    verified (NC-06).
  - The media other than the ISMS are not marked.
]
