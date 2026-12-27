#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-REG")

= Purpose

This register lists the documents of the ISMS, their version and their state. It is made from the file that holds
the metadata, #path("isms/register.yaml"): it cannot differ from it.

= Documents of the package "isms"

#let register = yaml("/isms/register.yaml")

#table(
  columns: (2.5cm, 1fr, 1.7cm, 2.4cm, 2.7cm, 2.7cm),
  table.header[Identifier][Title][Version][Classification][State][Next review],
  ..register
    .documents
    .map(item => (
      ref-doc(item.id),
      item.title,
      item.version,
      item.classification,
      item.state,
      long-date(item.next_review),
    ))
    .flatten(),
)

Every document is public. The next table says the classification that each one would have without this decision: it is
the order in which to encrypt them later. #ref-doc("ISMS-POL-10") gives the reasons and the consequences.

#table(
  columns: (3.4cm, 1fr),
  table.header[Otherwise][Documents],
  ..("confidential", "internal").map(level => (
    level,
    register.documents.filter(item => item.otherwise == level).map(item => ref-doc(item.id)).join(", "),
  )).flatten(),
)

= Management rules

== Identifiers

An identifier never changes and is never used again. `ISMS-CTX`, `ISMS-ISP` and `ISMS-SOA` are unique; `ISMS-RSK` is
about risks, `ISMS-POL` holds the policies, `ISMS-MGT` the steering.

== Versions and states

Each document has its version, of the form 0.1 or 1.0. Each package also has its own, of the form 1.0.0, which says
which documents go together.

#table(
  columns: (2.8cm, 1fr),
  table.header[State][Meaning],
  [draft], [being written; cannot be approved],
  [to be approved], [complete draft; without value until the owner has signed],
  [approved], [in force; any change sends the document back to "to be approved"],
)

== Approval and signature

Only the owner approves. They do it in two steps, each in a terminal, with #path("isms/scripts/approval.py"):

+ *approve* refuses to go on while something is left to complete or to validate. It asks for a name and a sentence, and
  writes them with the date in the register. The change goes through a pull request, and the pipelines release 1.0.0.
+ *sign* makes the files of that version again from its tag, and signs the list of their digests.

The pipelines also sign, but they say something else. The two must not be confused:

#table(
  columns: (4.2cm, 1fr, 1fr),
  table.header[Signature][Made by][What it says],
  [Attestation of a release], [The release pipeline, for every version], [This repository built these files from this commit. *Nothing about an approval.*],
  [Signature of a commit], [The owner, or the pipelines after a merge], [The commit comes from one of their keys. Nothing about an approval],
  [Signature of the checksums], [The owner, with a key that the pipelines do not hold], [The owner approves these files],
)

A key that the pipelines hold is refused for an approval. #todo[the key that will sign the approvals]

A version 0.x waits for an approval: each of its pages says so, and it is published as a pre-release.

#table(
  columns: (3.6cm, 1fr, 1fr),
  table.header[Technique][What it proves][What it does not prove],
  [Detached GPG signature (chosen)],
  [The files have not changed, and the holder of the key signed them. A single signature covers the whole package.],
  [The civil identity of the signer: it rests on the trust in their key.],

  [RFC 3161 time stamp (chosen)],
  [The signature existed at a date given by a third party. Only a digest is sent to it.],
  [The content or the identity. Only a qualified time stamp is presumed accurate (eIDAS regulation, Article 41).],

  [Signature inside the PDF (PAdES)],
  [The same as GPG, visible in a PDF reader. With a recognised certificate, the identity too.],
  [With a self-made certificate, nothing more than GPG. It changes the file, which can no longer be reproduced.],
)

*Legal value.* The GPG signature is an electronic signature: it cannot be refused as evidence for that sole reason,
but its author must be able to show that it is reliable. Only a qualified signature is equal to a handwritten one
(eIDAS, Article 25; French civil code, Article 1367). ISO/IEC 27001 does not ask for one: it asks for an approval
that can be identified and for controlled documents. If a third party demands a qualified signature, the owner signs
the PDF at a qualified provider, in addition. This is not legal advice.

== Retention

The approved versions, their signatures and the records are kept for at least three years, the length of a
certification cycle. #to-validate[this duration]

#gap[Nothing verifies that the versions and their signatures can be read again after three years. They depend on GitHub and
on the clones.]
