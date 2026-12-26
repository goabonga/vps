#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-POL-05")

= Rules

+ What helps to understand a failure or an intrusion is kept, and nothing more.
+ No secret in a log. An IP address in a log is personal data.
+ A copy of the logs that are useful to an investigation is outside the server.
+ An alert reaches somebody, says what to do and is tested every month.
+ The monitoring does not only depend on what it watches.
+ All the machines have the same time, and this is verified.

= What is done

#table(
  columns: (4.2cm, 1fr, 3cm, 4.2cm),
  table.header[Source][Content][Duration][Where to see it],
  [Services of the cluster], [Output of each container], [14 days], path("kubernetes/components/loki/loki.yaml"),
  [System], [Journal of systemd, including SSH and k3s], [14 days in Loki], path("kubernetes/components/alloy/files/config.alloy"),
  [OpenBao], [Each access, values masked], [14 days], path("kubernetes/components/openbao/config/server.hcl"),
  [Measures], [Processor, memory, disk, certificates, Flux], [15 days or 2 GB], path("docs/reference/components/prometheus.md"),
  [Changes], [Commits, pull requests, runs, approvals], [Retention by GitHub, to verify], [GitHub],
)

A single program collects. Loki and Prometheus only answer the certificates that are named.

== Alerts

#table(
  columns: (4.6cm, 1fr),
  table.header[Rule][Fires when],
  [`MeasuresMissing`], [nothing has measured the server for 10 minutes],
  [`DiskAlmostFull`], [less than 15% of a disk has been free for 15 minutes],
  [`MemoryAlmostFull`], [less than 10% of the memory has been free for 10 minutes],
  [`CertificateNotRenewed`], [a certificate is more than two hours late],
  [`FluxNotReady`], [an object of Flux has not been ready for 20 minutes],
)

Source: #path("kubernetes/components/prometheus/files/rules.yaml").

= What is not done

#gap(title: false)[
  - *No alert is sent*, and nothing watches the site from outside (NC-03).
  - The logs are only on the server: after an intrusion, they can no longer be trusted (NC-09).
  - The code does not enable the audit of the cluster API. The duration of the journal on the server itself is not set.
  - The time of the server is neither set nor checked by the code (NC-18).
  - The rules watch the health of the service. None is about an intrusion.
]

= Procedures

== Every day, while nothing sends the alerts

+ Open the site, then Grafana: #path("docs/operations/daily.md").
+ Look at the alerts, the disk, the memory, the certificates and Flux.
+ Any anomaly: judge it with #ref-doc("ISMS-POL-07").

== Every month

- Provoke a harmless alert, and verify that it arrives. Possible after action TA-02.
- Read the SSH and VPN connections of the month, and the accesses refused by OpenBao.
- Read the indicators: `make -C isms indicators`.
