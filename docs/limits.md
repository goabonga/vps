# Known limits

What is missing, or not decided, today. When one of these is solved, change this page in the same pull
request.

## Data

- **No copy was restored from OVHcloud in full**: on 26 December 2026 one of each was read back and checked, with
  `--dry-run`. The ci restores for real, from a storage of its own.
- **Only PostgreSQL and OpenBao have a [backup](operations/backup.md)**: the VPN and the rest only exist on the server.
- Both the buckets and the server are at OVHcloud, under one account.
- **No tested recovery.** [Rebuilding the server](operations/backup.md#rebuild-the-server) is a list of steps
  that nobody ran from end to end.
- **One server.** Everything runs once, on one disk. A restart is a short outage.

## Monitoring

- **The alerts are only sent once the owner gives a mail server**, see [Alerts by email](operations/alerts.md). Until
  then they are seen in Prometheus and in Grafana.
- **Nothing watches from outside.** When the server stops, its monitoring stops too, and
  [no email says so](operations/alerts.md#what-watches-the-server-itself).
- Nothing warns before the intermediate of step-ca expires, after two years.
- Let's Encrypt has no e-mail address to warn.

## Network

- **The cluster can take any name of `goabonga.com` in the DNS of the VPN**, the public ones too:
  see [who can do what](architecture/network.md#the-names-of-the-vpn). Nothing warns when it does.
- **A phone on Android sends all its questions to the DNS of the server** while it is connected: the server and its
  provider can see them. What each client does with this DNS is
  [not tested](operations/vpn.md#what-a-device-needs), but for `openvpn` on Linux.
- **No device gets a certificate of the internal authority yet**, although step-ca is ready to sign for them by ACME.
- The gateway does not show a certificate to the services: Cilium 1.20 cannot. A network policy proves
  who calls.
- The records of the public DNS are made by hand.
- **A large distributed attack is not stopped.** One address is limited, many addresses together are
  not: see [Floods](operations/floods.md#what-is-not-protected).

## Application

- The api has no function but its health and its version. The worker has one task, and nothing sends it.
- The api connects to PostgreSQL, but there is no table yet. The worker does not use it.
- No service of the application uses OpenBao, but the accounts.
- The [accounts](architecture/accounts.md) are on the Internet, and no outside pentest was done. Only Grafana uses them,
  and each update stops them for less than a minute. They are
  [weaker than a well known server](architecture/accounts-threats.md#weaker-than-a-well-known-server) in
  some ways.
- A new release of a service is not deployed by itself: its version is
  [changed by hand](operations/deploy.md#deploy-a-new-version-of-the-application) in `kubernetes/`.

## Environments

- Development does not run by itself what needs the internal authority:
  [see why](start/development.md#the-cluster-of-the-vm).
- [OpenShell](reference/components/openshell.md#before-production) only runs in development.
- The names of the owner are in several files: a fork must
  [change them](start/first-deployment.md#what-to-change-first).
- The roles `k3s` and `cilium` are for amd64 only.

## Pipelines

- They act with a personal access token that has wide rights on the repository, and expires.
- The rulesets do not ask for an approval, and the administrators can bypass them. The approval of the
  applies is what protects production.
- A merge into `main` during an apply [makes its record fail](operations/failures.md#a-push-to-main-was-refused-at-the-end-of-an-apply).
- For Ansible, what is compared before the apply is a check mode: it cannot see everything.
- The base of the images has known vulnerabilities that Debian has not fixed yet. The ci only fails once
  a fix exists.
- The images have attestations, but nothing checks them before the cluster runs an image.
- The ci checks the links of this site, but not that its tables are up to date.
