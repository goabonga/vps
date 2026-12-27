#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-MGT-02")

= Purpose

The management review is the moment when the owner leaves operation to decide: is the ISMS suitable, sufficient, effective?
It answers clause 9.3.

#note(title: "State")[No review took place as of 24 December 2026 (NC-14).]

= Rhythm

- A first short review, one month after the approval.
- A complete review every year, after the internal audit and before a certification audit.
- An exceptional review after a critical incident or a change of the scope.

#to-validate[this rhythm]

A person alone can hold this review. For it to make sense, it is done on a date set in advance, with the documents at hand,
and preferably with somebody from outside who asks the questions.

= Agenda

#table(
  columns: (0.8cm, 1fr, 5.4cm),
  table.header[][Input][Source],
  [1], [Follow-up of the previous reviews], [Previous minutes],
  [2], [Changes of the context, including the climate, the law and the suppliers], ref-doc("ISMS-CTX"),
  [3], [Expectations of the interested parties], ref-doc("ISMS-CTX"),
  [4], [Nonconformities and corrective actions], ref-doc("ISMS-MGT-04"),
  [5], [Indicators and objectives], ref-doc("ISMS-MGT-03"),
  [6], [Results of the audits], [Reports],
  [7], [Incidents, exercises and restores], [#ref-doc("ISMS-POL-07"), #ref-doc("ISMS-POL-06")],
  [8], [Risks and progress of the plan], ref-doc("ISMS-RSK-03"),
  [9], [Ideas for improvement], [All],
)

= Expected decisions

- Keep or change the scope, the policy and the objectives.
- Accept or refuse each remaining risk, with the date and the reason.
- Give time and money to the actions, or give them up in writing.
- Apply for a certification or not.

= Minutes

They are kept and hold: the date, the people present, the documents read, the decisions with who is responsible and the due
date, and the date of the next review. They are never filled in beforehand, and are kept outside this repository.
