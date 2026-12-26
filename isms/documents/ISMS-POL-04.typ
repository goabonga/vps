#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-POL-04")

= Rules

+ Everything that comes from elsewhere is named by a digest, and verified before it is used.
+ A project that is known, maintained and under a suitable licence is preferred. As few as possible are added.
+ What builds has no secret; what has a secret runs nothing of what was built.
+ Every known vulnerability is evaluated. The proposed delays of correction are:

#table(
  columns: (3cm, 1fr, 3.6cm),
  table.header[Severity][Situation][Delay],
  [Critical], [Exploited, or exploitable from the Internet without an access], [2 days],
  [High], [Reachable, or gives the production], [7 days],
  [Medium], [Supposes an access already], [30 days],
  [Low], [Little effect here], [at the next update],
)

#to-validate[these delays]

5. Without a fix, the exposure is reduced or the feature is stopped, and it is written down.
6. An exception to a scan carries its reason.

= What is done

== Pinning

#table(
  columns: (4.6cm, 1fr, 5cm),
  table.header[What][How][Where to see it],
  [GitHub actions], [Complete commit], path(".github/workflows/ci.yml"),
  [Images of the components], [SHA-256 digest], path("kubernetes/components/redis/release.yaml"),
  [Charts and manifests], [Digest or commit], path("kubernetes/components/cilium/source.yaml"),
  [Downloaded programs], [SHA-256 checksum verified], path("roles/k3s/defaults/main.yml"),
  [Python and npm packages], [Lock files], [#path("uv.lock"), #path("application/uv.lock"), #path("application/web/package-lock.json")],
  [OpenTofu providers], [Lock file], path("infra/ovh/vps/.terraform.lock.hcl"),
)

The measures of 24 December 2026 are in #ref-doc("ISMS-MGT-03").

== What we publish

The images of the application have a signed origin and a signed list of contents (SBOM), which anybody can verify:
#path("docs/operations/deploy.md"). The code is under the MIT licence.

== Looking for vulnerabilities

The CI fails if a locked package has a known flaw, or if one of our images has a high or critical flaw with a fix. It is
also scheduled every week without a change. The exceptions of the scan of the settings are justified in
#path(".trivyignore.yaml").

= What is not done

#gap(title: false)[
  - The images of the cluster components and the Ubuntu system are followed by no scan (NC-08).
  - Nothing updates by itself. Update pipelines are proposed, not merged (pull requests 106, 108, 113 and 121).
  - Dependabot gives alerts, but opens no update. No alert was used to verify that it reaches the owner (NC-06).
  - The attestations are not verified before anything runs, and the charts have none (NC-19).
  - The repository accepts any action, even one that is not pinned (NC-22).
  - The licences of the dependencies are not checked.
  - No watch is organised.
]

= Procedures

== Watch, every week

+ Read the bulletins of CERT-FR, the French national computer emergency response team, and the announcements of k3s,
  Cilium, OpenBao, PostgreSQL, OpenVPN and Ubuntu.
+ For each flaw: are we concerned, can it be reached, which delay?
+ Open a pull request, or write why not.

== Update a component

+ Read the release notes, then change the version and the digest together.
+ Try it in development, let the CI finish, then follow #ref-doc("ISMS-POL-03").
+ For a database or a storage, have a copy that can be restored first.

== Deal with a report

Follow #path("SECURITY.md"): acknowledged within 3 business days, a fix or a plan before any disclosure. Every report goes
to the incident register.
