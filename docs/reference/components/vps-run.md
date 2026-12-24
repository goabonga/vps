# vps-run

The worker of the application, which takes its tasks from the queue.

<!-- BEGIN component vps-run -->

|  |  |
| --- | --- |
| Runs | vps-run `0.1.0` |
| Waits for | [`vps`](vps.md), [`step-issuer`](step-issuer.md), [`redis`](redis.md) |
| When its files go away | it is removed |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-run/certificate.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-run/release.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-run/source.yaml) |

<!-- END -->

Nothing calls it: it listens on no port. It only reaches the DNS of the cluster and
[redis](redis.md), not the database nor the Internet.

- It shows the certificate of `run.vps.svc` to Redis, and checks the one of Redis. A renewed
  certificate is used at the next connection.
- While Redis is away it is not ready, but it is not restarted: it connects again by itself.
- A task that needs more adds it to `ciliumNetworkPolicy.egress` in `release.yaml`, which replaces
  the rule of Redis too.
- **No service sends it a task yet.**
- When an upgrade fails, Flux goes back to the previous release.
