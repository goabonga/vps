# Project history

The first commit is from the 2nd of November 2026. The project then grew in two bursts: the base in
November, and everything from the VPN to the application between the 22nd and the 24th of December. This
page tells it by theme. The changelogs hold the exact list of the changes.

```mermaid
timeline
  title From an empty repository to a running application
  November 2026 : roles version and sysctl
                : infrastructure as code
                : plan, review, apply
  22 December : hardened pipelines
              : ssh, VPN, firewall
  23 December : k3s, Cilium, Flux
              : application
              : certificates, data, secrets, monitoring
  24 December : everything in production
              : one chain for main, security checks
```

## The base: a role, a release, a deployment

The repository started with a collection of two roles, `version` and `sysctl`, the development VM, and the
idea that still holds: libraries are released from `main`, and a deployment pins a release. The pipelines
came at once: ci, release, signed commits, and the path from a plan to an apply through a pull request.

Then `infra/` described the server at OVHcloud: a script that creates the storage of the states by hand, a
module for the server, and an import of the one that existed. The first two deployments went through the new
pipelines: [Terragrunt (#2)](https://github.com/goabonga/vps/pull/2) and
[Ansible (#4)](https://github.com/goabonga/vps/pull/4).

## Safer pipelines

Seven weeks later, the pipelines were made strict before anything important depended on them:

- the tools that run next to the secrets are locked ([#6](https://github.com/goabonga/vps/pull/6),
  [#34](https://github.com/goabonga/vps/pull/34), [#35](https://github.com/goabonga/vps/pull/35)), and an
  issue announces the end of the token ([#8](https://github.com/goabonga/vps/pull/8));
- an unknown error of a plan is a failure, not an empty plan
  ([#12](https://github.com/goabonga/vps/pull/12)), and the applies run one at a time
  ([#14](https://github.com/goabonga/vps/pull/14));
- each pipeline got its own credentials ([#19](https://github.com/goabonga/vps/pull/19));
- an apply only does what was reviewed, for [Terragrunt (#22)](https://github.com/goabonga/vps/pull/22) and
  for [Ansible (#29)](https://github.com/goabonga/vps/pull/29). The first use failed: the stored plan could
  not be read, and the message was wrong. Reading it now tries again and says why it fails
  ([#28](https://github.com/goabonga/vps/pull/28));
- the states are locked during a run ([#31](https://github.com/goabonga/vps/pull/31)).

The roles also got tests on a real machine ([#30](https://github.com/goabonga/vps/pull/30)).

## Closing the server

- The role [ssh (#36)](https://github.com/goabonga/vps/pull/36) brought the settings that undo themselves.
- The [VPN (#41)](https://github.com/goabonga/vps/pull/41) came next. A trial with Cilium showed that its
  acceleration went around the network of the cluster: it was turned off
  ([#44](https://github.com/goabonga/vps/pull/44)).
- The [firewall (#45)](https://github.com/goabonga/vps/pull/45) closed the rest, with the same protection as
  ssh.

## A cluster that follows Git

- [k3s (#50)](https://github.com/goabonga/vps/pull/50) without a network, then
  [Cilium (#52)](https://github.com/goabonga/vps/pull/52). The trials on the VM found two conflicts before
  production: the firewall stopped the containers ([#51](https://github.com/goabonga/vps/pull/51)), and one
  setting of the kernel was fought over.
- [Flux (#55)](https://github.com/goabonga/vps/pull/55), then `kubernetes/` as the only place of the versions
  ([#58](https://github.com/goabonga/vps/pull/58)).
- The [third deployment (#61)](https://github.com/goabonga/vps/pull/61): production follows a branch that
  moves after a review.
- Applying a change took minutes, because Flux waited for a controller that was not installed. It now takes
  seconds ([#66](https://github.com/goabonga/vps/pull/66)).

## The application

The [api (#65)](https://github.com/goabonga/vps/pull/65), the
[page (#67)](https://github.com/goabonga/vps/pull/67) and the
[worker (#68)](https://github.com/goabonga/vps/pull/68) came with their images, their charts and their own
versions. What builds an image has no secret, and what publishes it runs nothing of it.

The tests were split at the same time: only the needed ones for a pull request
([#64](https://github.com/goabonga/vps/pull/64)), and one runner for each component
([#69](https://github.com/goabonga/vps/pull/69)).

## Certificates, data, secrets, monitoring

Each brick was added in development first:

- [cert-manager, the public gateway and Let's Encrypt (#72)](https://github.com/goabonga/vps/pull/72);
- [TLS between the gateway and the services (#74)](https://github.com/goabonga/vps/pull/74);
- [the internal authority (#73)](https://github.com/goabonga/vps/pull/73);
- [Redis and PostgreSQL (#75)](https://github.com/goabonga/vps/pull/75);
- OpenBao and External Secrets ([#76](https://github.com/goabonga/vps/pull/76)) and the monitoring
  ([#77](https://github.com/goabonga/vps/pull/77)), both merged with
  [the application in the cluster (#78)](https://github.com/goabonga/vps/pull/78).

## Everything in production

[One pull request (#79)](https://github.com/goabonga/vps/pull/79) turned everything on in production, one
commit for each component, once the owner had made the keys and the DNS records. It was deployed by
[#86](https://github.com/goabonga/vps/pull/86). The size of these deployments, and the real server, showed
what the tests had not:

- the plans failed when more than 30 commits waited ([#80](https://github.com/goabonga/vps/pull/80)), and
  GitHub does not rebase more than 100: a deployment now has one commit
  ([#83](https://github.com/goabonga/vps/pull/83));
- a registry refused the server over IPv6, so an image never came: k3s now uses IPv4
  ([#87](https://github.com/goabonga/vps/pull/87));
- the memory limits of Alloy and Grafana were too small for the programs
  themselves ([#88](https://github.com/goabonga/vps/pull/88)).

## One chain for main

17 of the last 43 runs of the ci had been cancelled: each merge was tested twice, before and after its commits
were signed. [#91](https://github.com/goabonga/vps/pull/91) put everything that a push to `main` starts in one
workflow, in order: sign, test, release, plan.

- multicz, which only gave versions, now also says what to test, to build and to deploy. Each directory
  describes its own components.
- The ci looks for secrets, vulnerable images and unsafe settings, tests the services together, and attacks
  them with OWASP ZAP. ZAP found a missing header, which made the versions 0.1.1 of the api and of the ssr.
- These images are the first ones with a signed origin.

## The database

The api and the worker got a package for the database, with its models and its migrations
([#93](https://github.com/goabonga/vps/pull/93)). The cluster then ran the migrations before the api, and connected
the api ([#103](https://github.com/goabonga/vps/pull/103)), before the first table: the safest moment.

What comes next is in [Known limits](limits.md).
