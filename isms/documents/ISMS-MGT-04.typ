#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-MGT-04", depth: 1)

#let data = yaml("/isms/data/nonconformities.yaml").nonconformities
#let of(severity) = data.filter(item => item.severity == severity)

= Purpose

This register follows each gap between what is required and what is done, from its discovery to the evidence of its
correction. It answers clause 10.2. An empty register is not a good sign: it would show that nobody is looking.

= Overview

#table(
  columns: (1.8cm, 1fr, 2.2cm, 2.2cm, 3.4cm),
  table.header[Number][Title][Severity][Status][Actions],
  ..data
    .map(item => (
      item.id,
      item.title,
      item.severity,
      item.status,
      if item.actions.len() == 0 [see the sheet] else { item.actions.join(", ") },
    ))
    .flatten(),
)

#data.len() entries are recorded: #of("major").len() major, #of("minor").len() minor and #of("observation").len()
observations. None is closed. The TA actions are described in #ref-doc("ISMS-RSK-03").

= Rules

+ A gap is written down as soon as it is seen, with the facts and the rule concerned.
+ The effect is corrected at once, if possible.
+ The cause is looked for, and whether the same gap exists elsewhere.
+ An action that prevents its return is chosen, with a due date.
+ It is only closed with evidence, after verifying that the action worked.
+ A major nonconformity is dealt with before any certification audit.

The owner closes. Automation may propose a closure, not decide it. #to-validate[the severity and the due date of each entry]

= Sheets

#for item in data {
  block(breakable: false, above: 1.8em, {
    [== #item.id #item.title]
    [*#upper(item.severity.first())#item.severity.slice(1)*, #item.status, recorded on #long-date(item.opened_on). Origin: #item.origin#if "finding" in item [ (#item.finding)]. Reference: #item.reference.join("; ").]
    parbreak()
    [*Finding.* #item.observation]
    parbreak()
    [*Probable cause.* #item.cause]
    parbreak()
    [*Immediate correction.* #item.correction]
    if item.actions.len() > 0 {
      parbreak()
      [*Corrective action.* #item.actions.join(", ").]
    }
  })
}
