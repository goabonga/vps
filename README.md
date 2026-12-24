# vps

Deploys and runs a small OVHcloud server: its resources, its system, a k3s cluster and the
application that runs in it. Everything is described here, and nothing reaches production
without a review.

| Directory | Holds | Its own README |
| --- | --- | --- |
| `infra/` | the server and the storage of the states, with OpenTofu and Terragrunt | [infra](infra/README.md) |
| `roles/`, `playbooks/`, `inventories/` | the Ansible collection `goabonga.vps`, which configures the system | |
| `kubernetes/` | what Flux runs in the cluster | [kubernetes](kubernetes/README.md) |
| `application/` | the api, the page and the worker | [application](application/README.md) |
| `isms/` | the documents that manage its security: risks, policies, controls | [isms](isms/README.md) |

## Documentation

The documentation is in `docs/`. Its pages can be read on GitHub, or as a site:

```sh
uv run --only-group docs zensical serve
```

| Subject | Page |
| --- | --- |
| How it is made, and why | [Architecture](docs/architecture/index.md), [Decisions](docs/decisions/index.md) |
| Try it in a virtual machine | [Development](docs/start/development.md) |
| Install a server from nothing | [First deployment](docs/start/first-deployment.md) |
| Bring a change to production, approve it, go back | [Deploy](docs/operations/deploy.md) |
| Set up the environments, the secrets and the branches of GitHub | [GitHub](docs/reference/github.md) |
| Add a role, a component, an environment | [Add to the project](docs/operations/extend.md) |
| Give access to a device | [VPN](docs/operations/vpn.md) |
| The variables of the roles | [Roles](docs/reference/roles/index.md) |
| What is missing | [Known limits](docs/limits.md) |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for the commits and the checks, and
[SECURITY.md](SECURITY.md) to report a vulnerability.
