#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-POL-06")

= Targets

Set by the owner on 24 December 2026, for the whole platform:

#table(
  columns: (1fr, 3cm, 1fr),
  table.header[Target][Value][Today],
  [Acceptable interruption], [*10 minutes*], [Should hold when a container stops, according to the proposed business continuity plan; never measured. Missed for a loss of the server, and when nobody is watching],
  [Acceptable loss of data], [*20 minutes*], [Missed: everything that is only on the server is lost],
)

The database has no table yet and OpenBao no secret yet: the loss would be small today. *No real data must come in before
the second target is met.*

= Rules

+ What cannot be made again is copied outside the server, at a third party or on a separate medium.
+ A copy is encrypted. Its key is not with it.
+ A copy can be neither changed nor deleted by what writes it.
+ A backup only exists once a restore has succeeded. It is tried every quarter.
+ A failed backup fires an alert.
+ The disaster recovery plan and the business continuity plan are exercised once a year, with measured durations.
+ During a crisis, the rules on access and secrets stay the same.

= What is done

- The whole configuration is in the repository: the server can be rebuilt without guessing it.
- The infrastructure states are in a storage that keeps their versions:
  #path("infra/configs/production/config.yaml").
- The data survive the restart of a service and of the server: #path("docs/architecture/data.md").
- A wrong setting of SSH or of the firewall is undone alone.
- A page says what would be lost and what to copy by hand: #path("docs/operations/backup.md").

= What is proposed

Nothing in this part is merged or in service on 24 December 2026.

#table(
  columns: (4cm, 1fr, 2.8cm),
  table.header[Proposal][Content][Pull request],
  [Storage of the copies], [Two private and locked buckets in Gravelines, away from the server: 3 days for the frequent copies, 35 days for the daily ones], [107, draft],
  [Backup jobs], [Copies of PostgreSQL and OpenBao, alerts when they are late, restores tried in the tests. Off in production until the owner turns them on], [110, draft],
  [Runbooks, disaster recovery plan, business continuity plan], [About thirty runbooks and eight scenarios of loss, `PRA-1` to `PRA-8`], [111, not merged],
  [Runbooks on demand], [A pipeline for a diagnosis, a restart or a return to an earlier release. Each run waits for an approval], [112, not merged],
)

One limit remains: the storage is at the same supplier as the server. The loss of the account would take both (risk
R-08).

= What is not done

#gap(title: false)[
  - No backup is in service (NC-01).
  - The rebuild is estimated at 3 to 4 hours by the proposed disaster recovery plan, and was never measured (NC-02).
  - The two plans were never exercised.
  - There is no standby server, and nobody to act in the owner's place.
  - The authority of the VPN has no known copy.
]

= What the owner must decide

Ten minutes after the loss of the server suppose a second server that is ready, and somebody awake. Three ways:

#table(
  columns: (1fr, 1fr, 1fr),
  table.header[Way][Effect][Price],
  [Keep the target, and build a standby], [About 10 minutes if a person is there], [A second server, and two to three weeks of work],
  [Split the targets: 10 minutes for a failure, a few hours for a disaster], [Targets that can be met and measured], [Accept risk R-05, in writing],
  [Keep the target and change nothing], [A permanent gap], [An auditor will raise it],
)

#to-validate[the chosen way]

= Procedures

== Restore test, every quarter

+ Take the last copy, and restore it on the development machine.
+ Compare the number of tables and the date of the last row.
+ Record the date, the duration, the age of the copy and what was missing.

== Exercise of the disaster recovery plan, every year

Choose a scenario, start from an empty machine, follow the plan without adapting it. Write down each time and each
difference. Correct the plan, then open the gaps in #ref-doc("ISMS-MGT-04").
