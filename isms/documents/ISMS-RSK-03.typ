#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-RSK-03", depth: 1)

#let data = yaml("/isms/data/risks.yaml")
#let level(item) = item.likelihood * item.impact
#let sorted = data.risks.sorted(key: item => (-level(item), item.id))

= Purpose

This register describes the risks of the platform, what limits them already and what is proposed. The method and the
scales are in #ref-doc("ISMS-RSK-01").

#note(title: "Proposals")[The scores, the plan and the remaining risks are proposed, and not discussed with
anybody yet. No risk is accepted.
The owner decides for each one, and nobody else does.]

= Overview

#let cells(select) = range(4, 0, step: -1).map(impact => (
  [*Impact #impact*],
  ..range(1, 5).map(likelihood => {
    let found = data.risks.filter(item => select(item).likelihood == likelihood and select(item).impact == impact)
    let (background, _) = risk-colors(likelihood * impact)
    table.cell(fill: background, found.map(item => item.id).join(", "))
  }),
)).flatten()
#let matrix(select) = table(
  columns: (2.2cm, 1fr, 1fr, 1fr, 1fr),
  table.header[][Likelihood 1][Likelihood 2][Likelihood 3][Likelihood 4],
  ..cells(select),
)

== Today

#matrix(item => item)

== After the plan, if everything is done

#matrix(item => item.residual)

#let count(low, high, value) = data.risks.filter(item => value(item) >= low and value(item) <= high).len()
Out of #data.risks.len() risks, #count(12, 16, level) are critical and #count(8, 9, level) are high today.
The plan, carried out in full, would leave #count(1, 6, item => level(item.residual)) of them at a medium or low level. This
forecast supposes that each action is done and verified.

#landscape[
  = Summary

  #table(
    columns: (1.4cm, 1.6fr, 2.3cm, 1.8cm, 1fr, 2.3cm, 5.2cm),
    table.header[Risk][Title][Level][Option][Actions][Remaining][Decision of the owner],
    ..sorted
      .map(item => (
        item.id,
        item.title,
        risk-badge(level(item)),
        item.option,
        item.actions.join(", "),
        risk-badge(level(item.residual)),
        if item.decision == none { to-validate[accept or not] } else { item.decision },
      ))
      .flatten(),
  )

  = Risk treatment plan

  Priority 1 goes before the rest. The horizon is proposed and counted from the approval.
  #to-validate[the priorities, the horizons and the means]

  #table(
    columns: (1.4cm, 2fr, 1.6cm, 2.8cm, 3cm, 1.4fr, 1fr),
    table.header[Action][What][Priority][Effort][Horizon][Risks][Progress],
    ..data
      .actions
      .sorted(key: item => (item.priority, item.id))
      .map(item => (
        item.id,
        item.title,
        str(item.priority),
        item.effort,
        item.horizon,
        data.risks.filter(risk => item.id in risk.actions).map(risk => risk.id).join(", "),
        item.state,
      ))
      .flatten(),
  )
]

= Risk sheets

#let assets = yaml("/isms/data/assets.yaml").assets
#for item in sorted {
  [== #item.id #item.title]
  block(breakable: false, {
    [#risk-badge(level(item)) likelihood #item.likelihood, impact #item.impact. Source: #lower(item.source.first())#item.source.slice(item.source.first().len()).]
    parbreak()
    item.scenario
    parbreak()
    [*Already in service.* #item.measures]
    parbreak()
    [*Assets.* #item.assets.map(id => assets.find(asset => asset.id == id).name).join("; ").]
    parbreak()
    [*Proposal.* #upper(item.option.first())#item.option.slice(item.option.first().len()), through #item.actions.join(", "). Expected remaining risk: likelihood #item.residual.likelihood, impact #item.residual.impact. Controls of Annex A: #item.controls.join(", ").]
  })
}
