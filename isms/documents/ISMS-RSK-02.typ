#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-RSK-02")

= Purpose

This inventory says what the platform owns, where it is and what losing it would cost. It is the basis of
#ref-doc("ISMS-RSK-03").

The software components and their versions are not copied here: the code makes the exact list, in
#path("docs/reference/components/index.md") and #path("docs/reference/versions.md").

= Security needs

Each asset gets three scores from 1 (low) to 4 (vital): confidentiality (C), integrity (I) and availability (A).
#to-validate[the scores]

#let assets = yaml("/isms/data/assets.yaml").assets
#for kind in ("Information", "Hardware", "Software", "Service", "Person") {
  heading(level: 1, kind)
  table(
    columns: (1.5cm, 1.3fr, 1.2fr, 2.3cm, 0.8cm, 0.8cm, 0.8cm),
    table.header[Asset][Name][Where][Classification][C][I][A],
    ..assets
      .filter(item => item.kind == kind)
      .map(item => (item.id, item.name, item.where, item.class, str(item.c), str(item.i), str(item.d)))
      .flatten(),
  )
}

= Upkeep

An asset is added at the same time as what creates it: an account, a service, a key. The inventory is read again at each
access review, every quarter.

= What is kept out of this document

This inventory is public. The owner completes the rest in the private sheet:

- the administration computer and the VPN devices;
- the copies of the keys, with their media, their places and their dates;
- the suppliers of the domain name and of the DNS, with the expiry;
- the other accounts linked to the platform.

Date of the last check of the private sheet: #todo[date]

#note[No password, no key and no recovery code goes to the private sheet either. Saying where they are is enough.]
