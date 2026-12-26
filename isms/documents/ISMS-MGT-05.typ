#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-MGT-05")

= Purpose

This calendar gathers everything that the ISMS asks to do on a fixed date. Each line leaves a dated record: without it, an
auditor considers that nothing was done.

The total time is estimated at half a day a month, plus three to five days a year. #to-validate[this rhythm, and the chosen
day]

= What comes back

#table(
  columns: (2.6cm, 1fr, 4.4cm, 3.6cm),
  table.header[Rhythm][What][Record][Document],
  [Every day], [Look at the site and at the alerts, while nothing sends them], [none, except for an anomaly], ref-doc("ISMS-POL-05"),
  [Every week], [Read the bulletins and the new versions. Look at the result of the scheduled checks], [note or pull request], ref-doc("ISMS-POL-04"),
  [Every month], [Read the indicators. Try an alert. Read one policy again. Follow the actions. Compare the settings of GitHub with the code, until a check does it (TA-23)], [reading in the repository], ref-doc("ISMS-MGT-03"),
  [Every quarter], [Review the accesses. Try a restore. Read the inventory again. One training action], [report], [#ref-doc("ISMS-POL-01"), #ref-doc("ISMS-POL-06")],
  [Every year], [Exercise the disaster recovery plan. Review the risks and the suppliers. Internal audit. Management review. Read all the documents again], [report, minutes, new version], [#ref-doc("ISMS-MGT-01"), #ref-doc("ISMS-MGT-02")],
)

= The first year

The months are counted from the day when the owner approves, called M. No date is set until they have done so.

#table(
  columns: (2.6cm, 1fr),
  table.header[When][What],
  [Before M], [Complete, decide, approve. Decide what to encrypt (TA-22). Actions TA-03, TA-05 and TA-11: keys, accounts, computer],
  [M + 1], [First management review, short. Alerts and backups in service (TA-01, TA-02). First access review],
  [M + 2], [First restore and first exercise of the disaster recovery plan (TA-08). Follow-up of the updates (TA-07)],
  [M + 3], [First quarterly assessment: indicators, nonconformities, plan],
  [M + 4], [Suppliers evaluated (TA-13). Logs outside the server (TA-09)],
  [M + 6], [Review of the risks. Second quarterly assessment. Decision on the standby (TA-19)],
  [M + 6 to 9], [Internal audit by an independent person (TA-17)],
  [M + 9 to 10], [Corrections, then a complete management review],
  [M + 10 to 12], [At the earliest, certification audit, stage 1 then stage 2, if the owner decides so],
)

= The due dates that nothing announces

#table(
  columns: (1fr, 4.4cm, 4.4cm),
  table.header[What][When][Effect of an oversight],
  [Intermediate of step-ca], [December 2028; renew it in the autumn of 2028], [The services refuse each other],
  [Domain name], [In the diary of the owner], [The site disappears],
  [OVHcloud server and storage], [In the diary of the owner], [Stop, then deletion],
  [GPG key], [In the diary of the owner], [No deployment any more],
  [Token of the pipelines], [An issue opens 14 days before], [No deployment any more],
)

The diary gives a warning one month before. #todo[date since which it holds these dates]
