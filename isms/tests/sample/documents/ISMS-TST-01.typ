#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/tests/sample/register.yaml"), id: "ISMS-TST-01")

= A part

A text, #ref-doc("ISMS-TST-01"), #path("roles/ssh/tasks/main.yml"), on #long-date("2027-01-01").

#todo[a value]
#to-validate[a choice]

#note[A note.]
#gap[A gap.]

#table(
  columns: (1fr, 1fr),
  table.header[Control][State],
  [One], state-badge("in place"),
  [Two], state-badge("absent"),
)

#landscape[
  == A wide page

  Some text.
]
