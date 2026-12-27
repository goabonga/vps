# redis

The queue of the worker of the application.

<!-- BEGIN component redis -->

|  |  |
| --- | --- |
| Runs | redis `8.12.2-alpine` |
| Waits for | [`step-issuer`](step-issuer.md) |
| When its files go away | it stays in the cluster |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/redis/certificate.yaml), [`config/probe.sh`](https://github.com/goabonga/vps/blob/main/kubernetes/components/redis/config/probe.sh), [`config/redis.conf`](https://github.com/goabonga/vps/blob/main/kubernetes/components/redis/config/redis.conf), [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/redis/namespace.yaml), [`network.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/redis/network.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/redis/release.yaml) |

<!-- END -->

`redis.redis.svc:6379` only speaks TLS, and only to who shows a certificate of the internal
authority. There is no password: **the common name of the certificate is the user of Redis**.
Another name can do nothing, and the network only lets the pods of the worker in.

| User | What it may do |
| --- | --- |
| `run.vps.svc`, the worker | everything but empty, stop or change Redis, on the keys of Celery and of its queue |
| `ssr.vps.svc`, the ssr | the commands of its sessions, on the keys that start with `vps-ssr:` |

Neither can list the keys. The network lets the ssr in only where [its sign-in](vps-ssr.md) is on.

- Each change is written on the volume every second: a crash loses the last second at most.
- When its 64 MB are full, a new task is refused with an error. None is dropped.
- Redis only reads a renewed certificate when it is told to. Its liveness probe does so every 30
  seconds, and the open connections stay open.
- The probes run in the container, with the certificate of Redis itself.
