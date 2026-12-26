#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-POL-09")

= Why a policy for the administration computer

The platform is administered from a computer. What gives access to production passes through it. *Its security is that of
the platform.* It is the first risk of the register (R-01).

This document is public. It gives the rules, never the state of a computer, its place or its content.

= Rules

== The computer

+ The disk is encrypted, and the session locks alone within 5 minutes at most.
+ The system and the browser are updated at least every week.
+ Daily work is done without administrator rights.
+ The keys are encrypted by a passphrase, or on a hardware token.
+ No software of unknown origin. The code of a third party is tried in an isolated machine.
+ A lost, stolen or doubtful computer: all its keys are replaced the same day.
+ A medium or a computer that is thrown away is erased securely, or destroyed.

== The place and the journeys

+ A stranger cannot see the screen, and it is locked as soon as one walks away.
+ No key and no recovery code on paper in plain sight.
+ The administration goes through SSH or the VPN, never through somebody else's computer.
+ When travelling, only the necessary keys are taken.

#to-validate[all these rules; they change the working habits]

= What is done

- The administration is encrypted and asks for a key (#ref-doc("ISMS-POL-01")).
- The key of the root of the authority is encrypted by a password: #path("scripts/step-ca.py").
- No permanent administrator access to OVHcloud is needed: the token lasts about an hour
  (#path("docs/operations/ovhcloud.md")).

The owner checks the rest against the rules above, and keeps the result in the private sheet: disk encryption, automatic
locking, updates, users, place, passphrases. Date of the last check: #todo[date]

= What is not done

#gap(title: false)[
  - Automation works with the owner's account (NC-04).
  - The copy of the keys of OpenBao is not encrypted (NC-05).
  - No check verifies these rules.
]

= Procedure when the computer is lost

+ From another safe device: change the password of GitHub and of OVHcloud, and close the sessions.
+ Remove the SSH key from the server and the device from the VPN.
+ Replace the token of the pipelines, the GPG key and the accesses to the storage, in that order.
+ Verify the last commits, deployments and connections.
+ Follow the runbook of the project for a compromised computer (pull request 111, not merged), and open an incident.
