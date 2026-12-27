#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-POL-08")

= Rules

+ Before depending on a third party, what it does, what it sees and how to do without it are written down.
+ Its evidence is asked for: certificate with its scope, report, service commitment.
+ What its terms cover, and what they leave to the owner, is read.
+ A vital third party is reviewed every year, and at each announced change of its terms.
+ Two vital dependencies are not placed under the same account when it can be avoided.

= The suppliers

The importance goes from A (stops the platform or can take control of it) to C (a nuisance). It is a proposal.

#table(
  columns: (3.4cm, 1cm, 1fr, 1fr, 2.6cm),
  table.header[Supplier][Rank][What it can see or do][If it disappears][Evaluation],
  [OVHcloud, server and storage], [A], [The whole server, the states and their secrets], [Complete stop. Rebuild elsewhere, without a procedure that was tried], [To do],
  [GitHub, repository, pipelines, registry], [A], [The secrets of the pipelines, the code, what is deployed], [The site goes on; no deployment any more], [To do],
  [Domain name and DNS, named in the private sheet], [A], [Divert the site, obtain a certificate], [The site can no longer be reached], [To do],
  [Supplier of the development tools], [A], [What the tools read, and what their rights allow], [Slower work], [To do, with NC-04],
  [Image registries: ghcr.io, docker.io, quay.io, gcr.io, registry.k8s.io], [B], [Nothing, the digests are verified], [A new server cannot start], [To do],
  [Let's Encrypt], [B], [The public names], [The certificate still holds for weeks], [To do],
  [Mailbox and password manager, named in the private sheet], [A], [The recovery of all the accounts], [Accesses lost], [To do],
)

#to-validate[the ranks]

= What we know about OVHcloud

- The physical security of the data centre is entirely delegated to it (controls A.7).
- Its public page of ISO/IEC 27001 certified products, read on 24 December 2026, names the object storage. *We did not find
  the VPS offer there.* It must be asked whether this server is inside a certified scope, and the certificate must be
  obtained.
- A certificate of the supplier only covers what it does: neither the system, nor the accesses, nor the backups of the
  owner.

= What is done

- The resources and the rights at OVHcloud are described and limited in the code:
  #path("infra/configs/production/config.yaml").
- Each pipeline has its own access: #path("docs/decisions/scoped-credentials.md").
- The proposed business continuity plan says what still works without each supplier; it is a deduction, not a test.

= What is not done

#gap(title: false)[No supplier is evaluated, no terms are analysed, no exit plan is written (NC-15).]

= Evaluation procedure

One sheet per supplier of rank A or B, of one page. What concerns an account stays in the private sheet:

+ service provided, account, cost, expiry;
+ data and accesses entrusted;
+ evidence received, with its scope and its end date;
+ commitments: availability, backup, delay of warning after an incident, place of the data;
+ what stays with us;
+ exit: what to recover, how, how long it takes;
+ decision of the owner and date of the next review.
