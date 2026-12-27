#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-SOA")

#let data = yaml("/isms/data/soa.yaml")
#let themes = (
  ("A.5", "Organisational controls"),
  ("A.6", "People controls"),
  ("A.7", "Physical controls"),
  ("A.8", "Technical controls"),
)
#let states = ("in place", "partial", "planned", "absent", "not applicable")
#let of(theme, state) = data.controls.filter(item => item.id.starts-with(theme + ".") and item.state == state).len()

= Purpose

The statement of applicability (SoA) goes through the 93 controls of Annex A of ISO/IEC 27001:2022. For each one, it
says whether it applies, why, how far it is, and where to see it. It answers clause 6.1.3 d.

The table is made from #path("isms/data/soa.yaml"). A test verifies that the 93 controls are there, that each control
"in place" has a proof, and that each proof exists in the code.

= How to read it

#table(
  columns: (3cm, 1fr),
  table.header[State][Meaning],
  state-badge("in place"), [Applied in the deployed code. At least one proof, whose text was found in the code.],
  state-badge("partial"), [A part applies. The column "Gap" says the rest.],
  state-badge("planned"), [Written, decided or delegated to a supplier, but nothing in service can be verified.],
  state-badge("absent"), [Nothing is done.],
  state-badge("not applicable"), [Excluded, with its reason.],
)

- *A policy that is not approved does not count as in place.*
- A proof is a file of this repository at the commit #raw(data.code.commit.slice(0, 12)), of #long-date(data.code.date). It shows what the code asks for. It does not show the state of the server, which was not
  consulted.
- The short titles are our own. The text of the standard is not copied.

= Summary

#table(
  columns: (1fr, ..states.map(_ => 2.1cm), 1.4cm),
  table.header[Theme][In place][Partial][Planned][Absent][Not appl.][Total],
  ..themes
    .map(((theme, title)) => (
      theme + " " + title,
      ..states.map(state => str(of(theme, state))),
      str(states.map(state => of(theme, state)).sum()),
    ))
    .flatten(),
  [*Total*],
  ..states.map(state => strong(str(data.controls.filter(item => item.state == state).len()))),
  strong(str(data.controls.len())),
)

#let applicable = data.controls.filter(item => item.applicable).len()
#let done = data.controls.filter(item => item.state == "in place").len()
#done of the #applicable applicable controls are in place, that is #calc.round(100 * done / applicable)%. The technical
controls are the most advanced. The organisational ones mostly wait for an approval, then for regular practice.

#to-validate[the exclusions and their justification]

#landscape[
  = Statement

  #for (theme, title) in themes {
    [== #theme #title]
    table(
      columns: (1.6cm, 3.5cm, 2.6cm, 1fr, 1.25fr, 1.35fr),
      table.header[Control][Short title][State][Justification][Gap][Documents and proofs],
      ..data
        .controls
        .filter(item => item.id.starts-with(theme + "."))
        .map(item => (
          item.id,
          item.title,
          state-badge(item.state),
          item.justification,
          item.at("gap", default: "-"),
          {
            item.at("documents", default: ()).map(ref-doc).join(", ")
            for proof in item.proofs {
              linebreak()
              text(size: 7.6pt, path(proof.path))
            }
          },
        ))
        .flatten(),
    )
  }
]
