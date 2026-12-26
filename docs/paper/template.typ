// Two-column IEEE-style layout, using only fonts that ship inside Typst.
#let paper(title: "", author: "", affiliation: "", email: "", date: "", abstract: [], body) = {
  set document(title: title, author: author)
  set page("us-letter", columns: 2, margin: (top: 0.75in, bottom: 0.9in, x: 0.625in), numbering: "1")
  set columns(gutter: 0.22in)
  set text(font: "Libertinus Serif", size: 10pt, lang: "en")
  set par(justify: true, leading: 0.5em, spacing: 0.62em, first-line-indent: 1em)
  set list(indent: 0.6em, spacing: 0.6em)
  set enum(indent: 0.2em, spacing: 0.7em)

  show heading: set par(first-line-indent: 0pt, justify: false)
  show heading.where(level: 1): it => block(above: 1.5em, below: 0.8em, width: 100%, sticky: true,
    align(center, text(size: 10pt, weight: "regular", smallcaps(it.body))))
  show heading.where(level: 2): it => block(above: 1.2em, below: 0.65em, sticky: true,
    text(size: 10pt, weight: "regular", style: "italic", it.body))

  // Long identifiers may break after punctuation, so they never overflow a column.
  show raw: set text(font: "DejaVu Sans Mono", size: 0.8em)
  show raw.where(block: false): it => {
    show regex("[_/.:(\[=-]"): m => m + sym.zws
    it
  }
  show link: it => {
    show regex("[/._-]"): m => m + sym.zws
    it
  }

  set table(stroke: none, inset: (x: 3pt, y: 2.2pt), align: left)
  show table: set align(left)
  show table: it => { show raw: set text(size: 1.12em); it }
  show table: set par(justify: false, leading: 0.4em)
  show table.cell.where(y: 0): set text(weight: "bold")
  show table: it => block(stroke: (top: 0.7pt, bottom: 0.7pt), it)
  show figure.where(kind: table): set figure.caption(position: top)
  show figure.where(kind: table): set figure(supplement: "TABLE", numbering: "1")
  show figure.where(kind: image): set figure(supplement: "Fig.")
  show figure.caption: set text(size: 8pt)
  show figure.caption: set par(first-line-indent: 0pt, justify: false)
  set figure.caption(separator: ". ")
  set figure(gap: 0.7em)
  set place(clearance: 1.4em)

  place(top + center, scope: "parent", float: true, clearance: 1.8em, {
    set par(first-line-indent: 0pt, justify: false)
    text(size: 20pt, title)
    v(0.9em)
    text(size: 11pt, author)
    linebreak()
    text(size: 9.5pt, style: "italic", affiliation)
    linebreak()
    text(size: 9.5pt, link("mailto:" + email, email))
    linebreak()
    text(size: 9.5pt, date)
  })

  {
    set text(size: 9pt, weight: "bold")
    set par(first-line-indent: 0pt)
    [_Abstract_—]
    abstract
  }
  body
}

#let references(body) = {
  heading(level: 1)[References]
  set text(size: 7.5pt)
  set par(first-line-indent: 0pt, hanging-indent: 1.6em, justify: false, leading: 0.42em, spacing: 0.5em)
  body
}
