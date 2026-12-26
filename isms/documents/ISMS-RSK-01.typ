#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-RSK-01")

= Purpose

This document says how the risks are found, measured, treated and accepted. It answers clauses 6.1.2, 6.1.3, 8.2 and
8.3 of the standard. The same method, applied twice, must give comparable results.

= Approach

The method is simple, at the size of one person. It takes from EBIOS Risk Manager, the method of the French cybersecurity
agency, the idea of starting from scenarios and sources of risk, and from ISO/IEC 27005 the general sequence. It does not
claim to follow either of them entirely. None of their texts is copied.

#table(
  columns: (0.8cm, 3.4cm, 1fr, 3.6cm),
  table.header[][Step][What is done][Result],
  [1], [Frame], [Read the scope and the targets of the owner again], [#ref-doc("ISMS-CTX")],
  [2], [List the assets], [Say what matters, where it is, and how much], [#ref-doc("ISMS-RSK-02")],
  [3], [Write scenarios], [For each vital asset: who or what, which way, with which effect. Start from the code and from the failures already seen], [#ref-doc("ISMS-RSK-03")],
  [4], [Measure], [Likelihood and impact, with the measures already in service], [a level],
  [5], [Treat], [Reduce, avoid, share or accept; choose controls and compare them with Annex A], [treatment plan, #ref-doc("ISMS-SOA")],
  [6], [Decide], [The owner accepts the remaining risk, or asks for more], [dated decision],
)

= Scales

#let data = yaml("/isms/data/risks.yaml")

== Likelihood

#table(
  columns: (1.4cm, 3.6cm, 1fr),
  table.header[Score][Name][Meaning],
  ..range(1, 5).map(level => {
    let item = data.scale.likelihood.at(str(level), default: none)
    (str(level), item.name, item.meaning)
  }).flatten(),
)

== Impact

#table(
  columns: (1.4cm, 3.6cm, 1fr),
  table.header[Score][Name][Meaning],
  ..range(1, 5).map(level => {
    let item = data.scale.impact.at(str(level), default: none)
    (str(level), item.name, item.meaning)
  }).flatten(),
)

The impact is measured against the targets of the owner: 10 minutes of interruption, 20 minutes of data.

== Level

The level is the product of the two scores.

#table(
  columns: (2.6cm, 2.6cm, 1fr),
  table.header[Product][Level][Rule],
  [12 to 16], risk-badge(12), [Unacceptable. To treat without waiting; can only be accepted for a time, with a date.],
  [8 and 9], risk-badge(8), [To treat in the plan.],
  [4 to 6], risk-badge(4), [To treat if the effort is reasonable, otherwise to accept in writing.],
  [1 to 3], risk-badge(1), [Acceptable. To watch.],
)

#to-validate[the scales and the acceptance threshold]

= Rules

+ A score is an estimate, without statistics behind it. The scenario and the measures matter more than the number.
+ When in doubt, the higher score is taken.
+ A measure only counts if it is in service. A draft only lowers the expected remaining risk.
+ Each risk has an owner: here, always the owner of the platform.
+ *Only the owner accepts.* Anybody else, and any tool, only proposes.

= When to do it again

- every year, before the management review;
- before the first personal data, a new product or a new important supplier;
- after a serious incident;
- when a measure of the plan comes into service, for the risk that it concerns.

= Limits of this first assessment

- It comes from reading the code, its pages and the settings visible on GitHub. The server was not consulted.
- The state of the accounts and of the administration computer is only known to the owner.
- The scores are proposed. They have not been discussed with anybody yet.
