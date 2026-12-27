#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-MGT-03")

#let data = yaml("/isms/data/objectives.yaml")
#let measures = yaml("/isms/data/measures.yaml").measures

= Purpose

This document says how we know whether security improves. It answers clauses 6.2 and 9.1. Two targets come from the owner;
the others are proposed. #to-validate[the targets marked "proposed"]

= Indicators

#for goal in data.objectives {
  [== #goal.id #goal.title]
  table(
    columns: (1.9cm, 1fr, 1.6fr, 2.8cm, 2.6cm),
    table.header[Indicator][Name][Definition][Target][Rhythm],
    ..data
      .indicators
      .filter(item => item.objective == goal.id)
      .map(item => (
        item.id,
        item.title,
        [#item.definition. _Source: #item.source._],
        [#item.target #if item.decided [*(decided)*] else [(proposed)]],
        item.frequency,
      ))
      .flatten(),
  )
}

= Measures

#if measures.len() == 0 [No measure was read.] else {
  for measure in measures.rev() {
    [== Reading of #long-date(measure.date)]
    [Code at the commit #raw(measure.commit.slice(0, 12)). Values read by #path("isms/scripts/indicators.py").#if "note" in measure [ #measure.note]]
    table(
      columns: (1.9cm, 1fr, 5.6cm, 4cm),
      table.header[Indicator][Name][Value][Target],
      ..data
        .indicators
        .map(item => (
          item.id,
          item.title,
          if item.measure == none [_nothing measures it yet_] else {
            measure.values.at(item.measure, default: [not read])
          },
          item.target,
        ))
        .flatten(),
    )
  }
}

= How to read them

- The first values cover few days: the platform is recent. They do not show a trend.
- A run that was cancelled, replaced by a newer one, is not counted.
- "Successful deployments" says that the pipeline finished, not that the change was good.
- *The two indicators that matter most, the interruption and the loss of data, are not measured.* They will be with
  actions TA-01 and TA-02.

= Upkeep

On the first working day of the month: `make -C isms indicators`, then a commit. A past measure is never
corrected. A target missed twice in a row opens a nonconformity in #ref-doc("ISMS-MGT-04").
