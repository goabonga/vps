#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-POL-02")

= Rules

+ Every exchange that carries a secret, an access or data is encrypted, also inside the cluster.
+ A key has a use, a place, a duration and a way to replace it.
+ A key that opens other secrets is never kept in clear text.
+ Each vital key has two encrypted copies, in two other places than the one where it is used.
+ No algorithm is invented. The usual settings of recognised projects are used: TLS 1.2 at least, 1.3 preferably.
+ A suspected key is replaced. Whether it was used is not looked for first.

= What is done

== The exchanges

#table(
  columns: (4.4cm, 1fr, 5.2cm),
  table.header[Exchange][Protection][Where to see it],
  [Visitor to the site], [TLS, certificate of Let's Encrypt], path("kubernetes/components/letsencrypt/issuers.yaml"),
  [Between the services], [TLS, most often with a certificate on both sides], path("docs/architecture/identity.md"),
  [To PostgreSQL], [TLS 1.3 at least], path("kubernetes/components/postgresql/cluster.yaml"),
  [Device to the VPN], [TLS 1.2 at least, AES-256-GCM or ChaCha20-Poly1305], path("roles/openvpn/templates/server.conf.j2"),
)

The exceptions are known and listed on the page of each component: the kubelet, the gateway and a few measures in clear
text, limited by network policies.

== At rest

- The Kubernetes secrets are encrypted on the disk: #path("roles/k3s/templates/config.yaml.j2").
- OpenBao encrypts its data. Its unseal key is in a secret of the same server: it protects against the loss of a disk or
  of a copy, not against an administrator of the server.
- The encryption of the disk of the server is not described in the code.

== The keys

#table(
  columns: (3.8cm, 3.6cm, 1fr),
  table.header[Key][Duration][Replacement],
  [Certificates of the services], [24 hours], [Automatic, 8 hours before the end],
  [Public certificate], [Set by Let's Encrypt], [Automatic],
  [Intermediate of step-ca], [2 years, ends in December 2028], [By hand: `scripts/step-ca.py renew`. Nothing gives a warning],
  [Root of step-ca], [20 years], [No procedure],
  [Authority of the VPN], [7300 days], [No procedure],
  [Certificates of the VPN], [3650 days], [By hand, for each device],
  [GPG key of the pipelines], [Set by the owner], [Written, not tried],
  [SSH key of the server], [Without an end], [Written, not tried],
  [`GH_PAT` token], [Set by the owner], [An issue opens 14 days before],
  [OVHcloud and storage accesses], [Without an end], [Written, not tried],
)

Source: #path("docs/operations/certificates.md").

= What is not done

#gap(title: false)[
  - The copy of the keys of OpenBao is not encrypted (NC-05).
  - No encrypted copy of the other keys is recorded. #todo[date of the copies; their media and places stay in the private sheet]
  - No replacement of a key by hand was exercised.
  - The GPG key of the pipelines is a secret of the whole repository, not of one environment.
]

= Procedures

== Make the copies of the keys

+ Gather the keys that #path("docs/operations/backup.md") lists.
+ Encrypt them in a single archive, with a passphrase kept elsewhere.
+ Write two media, store them in two places, and try to read one back.
+ Delete the working archive, and write the date in the private sheet.

== Replace a key

Follow #path("docs/operations/certificates.md") and the runbooks of the project (pull request 111, not merged on 24
December 2026). After the operation: verify that the old key is refused, make the copies again, record the date.
