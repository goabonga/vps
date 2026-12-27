#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-MGT-01")

= Purpose

The internal audit verifies that the ISMS follows the standard and its own rules, and that it works. It answers clause
9.2.

#note(title: "State")[No internal audit took place as of 24 December 2026 (NC-13). What exists for
24 December 2026 is a self-assessment on the code and the settings, neither independent nor complete. It does not count as
an internal audit.]

= Who can audit

The auditor does not audit their own work. The owner therefore cannot hold this role, and neither can a
tool that takes part in the work.

- Chosen person: #todo[chosen or not; the name, the competence and the link with the owner go to the private sheet]
- Possible solutions: a peer, in return for the same; a consultant, one to three days; a member of a professional
  association.
- The auditor signs a confidentiality commitment before receiving what is not published.

= Programme over three years

The first audit covers everything. The next ones cover clauses 4 to 10 every year, and a third of the controls, always with
those of the highest risks. #to-validate[this programme]

#table(
  columns: (1.8cm, 2.8cm, 1fr, 2.6cm),
  table.header[Audit][When][Content][Estimated length],
  [IA-1], [6 to 9 months after the approval], [Clauses 4 to 10, and all the applicable controls], [2 to 3 days],
  [IA-2], [one year later], [Clauses 4 to 10; access, cryptography, suppliers, follow-up of IA-1], [1 to 2 days],
  [IA-3], [one year later], [Clauses 4 to 10; development, vulnerabilities, continuity, follow-up of IA-2], [1 to 2 days],
)

= Sequence

+ Set the scope, the criteria and the date, one month before.
+ Give access to the documents, to the evidence and to the private sheet.
+ The auditor chooses their own samples: at least three deployments, two accesses, one incident, one restore.
+ They write their findings: conforming, observation, minor or major nonconformity, each with its evidence.
+ The owner writes them in #ref-doc("ISMS-MGT-04") within ten days.
+ The report goes to the management review and is kept.

= Checks between two audits

They do not replace the audit. They avoid surprises:

- the CI checks the technical rules at each change, and must do so every week;
- the Ansible and Terragrunt plans, scheduled every week, look for a difference between the code and the server;
- the owner compares the settings of GitHub with the code every month, until a check does it (TA-23);
- `make -C isms check test` checks the documents of this ISMS and its proofs;
- the owner reads one policy a month again, against what they really do.
