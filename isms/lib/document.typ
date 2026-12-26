// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

// The common format of every document: title page, metadata, contents, and the marks that each
// page carries. The metadata only live in the register of the package.

#let ink = rgb("#1c2733")
#let muted = rgb("#51606e")
#let rule = rgb("#c4ccd4")
#let band = rgb("#e9eef2")
#let accent = rgb("#17496b")
#let alert = rgb("#a3231a")

#let months = (
  "January", "February", "March", "April", "May", "June", "July", "August", "September",
  "October", "November", "December",
)

// "2026-12-24" becomes "24 December 2026".
#let long-date(value) = {
  let parts = str(value).split("-").map(int)
  [#parts.at(2)~#months.at(parts.at(1) - 1)~#parts.at(0)]
}

// What only the owner knows. The approval is refused while one is left.
#let todo(body) = box(
  fill: rgb("#fff1c9"),
  outset: (y: 2.5pt),
  inset: (x: 3pt),
  radius: 1.5pt,
  text(fill: rgb("#5c3d00"), weight: "bold")[TO COMPLETE: #body],
)

// What is proposed, and that only the owner can decide.
#let to-validate(body) = box(
  fill: rgb("#e4ecff"),
  outset: (y: 2.5pt),
  inset: (x: 3pt),
  radius: 1.5pt,
  text(fill: rgb("#1d3a78"), weight: "bold")[TO VALIDATE: #body],
)

#let note(title: "Note", body) = block(
  width: 100%,
  fill: band,
  inset: (x: 10pt, y: 8pt),
  stroke: (left: 2.5pt + accent),
  breakable: true,
)[*#title.* #body]

// What is not done. Every policy has this part, so that nobody takes a rule for a fact.
// title: false when the heading just above already says it.
#let gap(title: true, body) = block(
  width: 100%,
  fill: rgb("#fbeeec"),
  inset: (x: 10pt, y: 8pt),
  stroke: (left: 2.5pt + alert),
  breakable: true,
)[#if title [*What is not done.* ]#body]

#let states = (
  "in place": (rgb("#dff0e2"), rgb("#1c5a2a")),
  "partial": (rgb("#fff1c9"), rgb("#5c3d00")),
  "planned": (rgb("#e4ecff"), rgb("#1d3a78")),
  "absent": (rgb("#f8dedb"), rgb("#8a1c14")),
  "not applicable": (rgb("#e9eef2"), rgb("#44525f")),
)

#let state-badge(value) = {
  let (background, foreground) = states.at(value, default: (band, ink))
  box(
    fill: background,
    inset: (x: 3.5pt),
    outset: (y: 2.5pt),
    radius: 1.5pt,
    text(fill: foreground, weight: "bold", value),
  )
}

// The level of a risk: likelihood times impact, from 1 to 16.
#let risk-colors(level) = if level >= 12 {
  (rgb("#f3c9c4"), rgb("#7d150e"))
} else if level >= 8 { (rgb("#fbdcb4"), rgb("#6b3a00")) } else if level >= 4 {
  (rgb("#fff1c9"), rgb("#5c3d00"))
} else { (rgb("#dff0e2"), rgb("#1c5a2a")) }

#let risk-badge(level) = {
  let (background, foreground) = risk-colors(level)
  let name = if level >= 12 [critical] else if level >= 8 [high] else if level >= 4 [medium] else [low]
  box(
    fill: background,
    inset: (x: 3.5pt),
    outset: (y: 2.5pt),
    radius: 1.5pt,
    text(fill: foreground, weight: "bold")[#name #level],
  )
}

// The name of another document of the system.
#let ref-doc(id) = strong(text(hyphenate: false, id.replace("-", "\u{2011}")))

// A path of the code: it may break after a slash.
#let path(value) = raw(value.replace("/", "/\u{200B}"))

#let landscape(body) = page(flipped: true, body)

#let document(register: none, id: none, depth: 2, body) = {
  let entry = register.documents.find(item => item.id == id)
  assert(entry != none, message: "no document " + str(id) + " in the register")
  let approved = entry.state == "approved"
  let edition = sys.inputs.at("edition", default: "working edition, not published")
  let commit = sys.inputs.at("commit", default: "unknown")
  let mark = if approved [Approved] else if entry.state == "draft" [DRAFT, without value] else [
    TO BE APPROVED, without value until it is approved
  ]

  set std.document(
    title: entry.id + " - " + entry.title,
    author: entry.author,
    description: "Version " + entry.version + ", " + entry.state + ", " + entry.classification,
    keywords: ("ISMS", entry.id, entry.classification, entry.state),
  )
  set text(font: "Libertinus Serif", size: 10.5pt, lang: "en", region: "GB", fill: ink)
  set par(justify: false, leading: 0.62em, spacing: 0.95em)
  set list(indent: 0.6em, spacing: 0.7em)
  set enum(indent: 0.6em, spacing: 0.7em)
  show raw: set text(font: "DejaVu Sans Mono", size: 0.82em)
  show link: set text(fill: accent)
  // The texts of the data files have straight apostrophes.
  show regex("\\p{L}'\\p{L}"): it => it.text.replace("'", "’")
  set table.cell(breakable: false)
  set table(
    stroke: (x, y) => (bottom: 0.5pt + rule),
    fill: (x, y) => if y == 0 { accent },
    inset: (x: 5pt, y: 5pt),
    align: left + top,
  )
  show table: set text(size: 8.8pt, hyphenate: true)
  show table: set par(leading: 0.52em, spacing: 0.6em)
  show table.cell.where(y: 0): set text(fill: white, weight: "bold")
  show figure: set block(breakable: true)

  set heading(numbering: "1.1")
  show heading: set text(fill: accent)
  show heading.where(level: 1): set text(size: 15pt)
  show heading.where(level: 1): set block(above: 1.8em, below: 0.9em)
  show heading.where(level: 2): set text(size: 12pt)
  show heading.where(level: 2): set block(above: 1.4em, below: 0.7em)
  show heading.where(level: 3): set text(size: 10.5pt)

  let watermark = if not approved {
    rotate(-52deg, text(size: 62pt, weight: "bold", fill: rgb("#f1f3f5"))[
      #if entry.state == "draft" [DRAFT] else [TO BE APPROVED]
    ])
  }

  set page(
    paper: "a4",
    margin: (x: 2.1cm, top: 2.4cm, bottom: 2.2cm),
    background: watermark,
    header: context {
      set text(size: 8pt, fill: muted)
      grid(
        columns: (1fr, auto),
        text(weight: "bold", fill: if approved { muted } else { alert }, mark),
        [Classification: #entry.classification],
      )
      v(-5pt)
      line(length: 100%, stroke: 0.5pt + rule)
    },
    footer: context {
      set text(size: 8pt, fill: muted)
      line(length: 100%, stroke: 0.5pt + rule)
      v(-5pt)
      grid(
        columns: (1fr, auto),
        [#entry.id · version #entry.version · #long-date(entry.date)],
        [Page #counter(page).display() of #counter(page).final().first()],
      )
    },
  )

  // Title page.
  v(2.2cm)
  text(size: 11pt, fill: muted, weight: "bold", register.title)
  v(0.3cm)
  block(below: 0.6cm, text(size: 25pt, weight: "bold", fill: accent, hyphenate: false, title(entry.title)))
  text(size: 12pt)[#entry.id · version #entry.version]
  v(0.8cm)
  {
    set table(fill: none, inset: (x: 0pt, y: 5.5pt))
    show table.cell.where(y: 0): set text(fill: ink, weight: "regular")
    show table: set text(size: 10pt)
    show table.cell.where(x: 0): set text(fill: muted, weight: "regular")
    let owned(value) = if value == none { todo[name of the owner] } else { value }
    table(
      columns: (4.4cm, 1fr),
      [State], [#text(weight: "bold", fill: if approved { ink } else { alert }, entry.state)],
      [Date of the version], long-date(entry.date),
      [Classification],
      if entry.otherwise == entry.classification [#entry.classification] else [
        #entry.classification, decided by the owner; it would otherwise be #entry.otherwise
      ],
      [Author], entry.author,
      [Owner of the document], owned(entry.owner),
      [Approval],
      if approved [#entry.approver, on #long-date(entry.approved_on)] else [
        pending; only the owner approves
      ],
      [Next review], long-date(entry.next_review),
      [Edition], edition,
      [Commit of the source], raw(commit),
    )
  }
  v(0.6cm)
  text(weight: "bold", fill: accent)[History]
  {
    show table.cell.where(y: 0): set text(fill: white)
    table(
      columns: (1.8cm, 3.6cm, 1fr),
      table.header[Version][Date][Change],
      ..entry.history.map(item => (item.version, long-date(item.date), item.change)).flatten(),
    )
  }
  if not approved {
    v(0.4cm)
    note(title: "Status")[This document is a proposal. It describes the system as it is written, not a
      system in operation, and it is neither a certification nor a declaration of conformity.]
  }
  pagebreak()

  outline(title: [Contents], depth: depth, indent: auto)
  v(0.6cm)

  body
}
