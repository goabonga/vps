#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-CTX")

= Purpose and status

This document says what the information security management system (ISMS) protects, for whom, and where it stops. It
answers clauses 4.1 to 4.4 of the standard.

#note(title: "A system that is written, not yet in operation")[The documents are dated 24 December 2026. None is
approved, no audit and no review took place. A certification audit needs several months of records, and only an
accredited body certifies.]

== References

#table(
  columns: (4.2cm, 1fr),
  table.header[Text][Use],
  [ISO/IEC 27001:2022 and its amendment 1:2024], [Requirements. The amendment asks to consider whether climate change matters.],
  [ISO/IEC 27002:2022], [Help for the controls of Annex A.],
  [ISO/IEC 27005:2022], [Help for the risks.],
  [EBIOS Risk Manager, the method of ANSSI, the French cybersecurity agency], [Inspiration for the scenarios.],
)

These are the editions that we found in force on 24 December 2026, without having been able to read the page of ISO.
Their text is protected: only their numbers are cited, the short titles are our own. The owner must obtain the
standards. #todo[a copy of ISO/IEC 27001 acquired or not]

= Context

== The organisation

The platform belongs to a single person, who answers for its design, its development and its operation. This ISMS calls them "the owner".

- Name, and legal status if there is one: kept in the private sheet, outside this repository.
- Purpose of the platform and intended public: #todo[what the service must bring, and to whom]
- Commitments already made to customers or partners: #todo[none, or which ones]

== The platform

One virtual server rented from OVHcloud carries the whole service:

- the system: Ubuntu, SSH, a firewall, a VPN;
- a Kubernetes cluster with a single node (k3s), its network (Cilium) and its deployment (Flux);
- identity and secrets: step-ca, cert-manager, OpenBao;
- data: PostgreSQL and Redis;
- monitoring: Alloy, Loki, Prometheus, Grafana;
- an application in four parts: a page, an api, a worker and its migrations.

Everything is described in this public repository, and deployed by its pipelines. The application has no
feature for a visitor yet, and its database has no table.

== Issues

#table(
  columns: (1fr, 1fr),
  table.header[Internal][External],
  [
    - A single person: everything depends on them.
    - A very recent platform: most of it went into production from 22 to 24 December 2026.
    - A broad use of automation and development tools, with the owner's account.
    - Few means: one server with 8 GB.
  ],
  [
    - A direct exposure to the Internet and to automated attacks.
    - Dependencies on many open source projects.
    - Public code: everybody can read the defects.
    - Suppliers whose terms cannot be negotiated.
  ],
)

*Climate change.* The subject is considered relevant on one point: a flood, a heat wave or a power cut can hit the
data centre that hosts the only server. Risk R-05 deals with it. #to-validate[this conclusion]

= Interested parties

#table(
  columns: (3.4cm, 1fr, 4.2cm),
  table.header[Party][What they expect][Answer in the ISMS],
  [The owner], [A service that comes back within 10 minutes and loses no more than 20 minutes of data. Keeping control of production.], [#ref-doc("ISMS-POL-06"), #ref-doc("ISMS-POL-01")],
  [The visitors], [A site that is available, does not harm them and respects their data.], [#ref-doc("ISMS-POL-10")],
  [Those who reuse the code], [Honest code, without a trap, and a way to report a flaw.], [#ref-doc("ISMS-POL-04"), #ref-doc("ISMS-POL-07")],
  [The suppliers], [Respect of their terms.], [#ref-doc("ISMS-POL-08")],
  [The authorities (data protection, justice)], [Respect of the law, and reports in time.], [#ref-doc("ISMS-POL-07"), #ref-doc("ISMS-POL-10")],
  [Future customers or auditors], [Evidence.], [#ref-doc("ISMS-SOA"), the evidence that it names],
)

== Legal requirements to examine

This list is a first reading, not legal advice. #to-validate[the list, with advice if needed]

#table(
  columns: (4.6cm, 1fr),
  table.header[Text][Why it may apply],
  [General Data Protection Regulation (GDPR)], [The logs of the system may hold IP addresses. It will apply fully with the first data of a user.],
  [French law on trust in the digital economy (LCEN)], [A public site must identify its publisher or its host. The current page has no legal notice.],
  [Texts on cybersecurity (NIS 2, Cyber Resilience Act)], [To verify, depending on the activity, the size and the possible sale of a product.],
  [Copyright and open source licences], [The code is under the MIT licence and reuses the code of others.],
)

= Scope

== Statement

#note(title: "Proposed scope")[The design, development, deployment and operation of the goabonga.com platform, from
the code repository to the server, with the keys, the accounts and the administration computer that give access to it.
#to-validate[this statement]]

== Boundaries

#table(
  columns: (1fr, 1fr),
  table.header[In scope][Out of scope],
  [
    - the production server and everything that runs on it;
    - the storage of the infrastructure states at OVHcloud;
    - this repository, its pipelines and its secrets;
    - the published images and charts;
    - the administration computer, for what concerns the platform;
    - the automation that acts on the platform.
  ],
  [
    - the other projects and repositories of the owner;
    - any private use of a computer;
    - the data centres and the internal systems of the suppliers;
    - the devices of the visitors;
    - the product proposals that are still drafts.
  ],
)

The administration computer stays in scope: it gives access to production. Leaving it out would empty the ISMS of its
meaning.

== What is not published

These documents are public. A legal identity, a contact, an account, the place of a key or the state of a computer is not
written in them. The owner keeps it in a private sheet, outside this repository, which the documents call "the private
sheet". An auditor reads it with the owner. #todo[date since which the private sheet exists]

== Interfaces and dependencies

#table(
  columns: (3.2cm, 1fr, 1fr),
  table.header[Third party][What it provides][What stays with the owner],
  [OVHcloud], [The server (Strasbourg), the storage of the states (Gravelines), the address, the physical security], [Everything inside the server, the rights of the account, the copies],
  [GitHub], [The repository, the pipelines, the ghcr.io registry], [The settings, the secrets, the rights],
  [Image registries], [The images of the components], [The choice of the versions, pinned by digest],
  [Let's Encrypt], [The public certificate], [The renewal, done by cert-manager],
  [DNS and domain name], [The public names], [The records, made by hand; the renewal],
  [Supplier of the development tools], [Tools used to develop and to operate], [What they are shown and allowed],
)

= How the ISMS works

The ISMS follows a loop: assess the risks (#ref-doc("ISMS-RSK-03")), choose the controls (#ref-doc("ISMS-SOA")), apply
them (policies #ref-doc("ISMS-POL-01") to #ref-doc("ISMS-POL-10")), measure (#ref-doc("ISMS-MGT-03")), audit
(#ref-doc("ISMS-MGT-01")), decide (#ref-doc("ISMS-MGT-02")) and correct (#ref-doc("ISMS-MGT-04")). The calendar is in
#ref-doc("ISMS-MGT-05").
