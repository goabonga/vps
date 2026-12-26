# The site or the api does not answer

**First, from your computer. The answers say where the problem is:**

```sh
for url in https://goabonga.com https://api.goabonga.com/api/health https://api.goabonga.com/api/ready; do
  curl -sS -m 10 -o /dev/null -w "%{http_code} $url\n" "$url"
done
```

| | |
| --- | --- |
| Identifier | `RB-site-or-api-down` |
| Use it when | a visitor or you cannot open the site, or the api fails |
| Who, access | the owner, with SSH on the server, or the control panel of OVHcloud when SSH does not answer |
| Pipeline | [`diagnose`](../operations/run-a-runbook.md) for step 2, with an approval |
| Impact | the visitors see an error |
| Duration | 5 minutes to know the cause, estimated |
| Last verified | deduced from the code |

## Check first

| You get | It means | Go to |
| --- | --- | --- |
| 200 three times | it works from here: ask from where, and at what time, it failed | |
| 200 for the site, 503 for both others | the api or its database is down | step 2 |
| 503 everywhere | the gateway works, not what is behind it | step 2 |
| 404 | the gateway has no route for this name | [Flux is not ready](alert-flux-not-ready.md) |
| an error about the certificate | the public certificate | [Public certificate](public-certificate.md) |
| `Could not resolve host` | the DNS. Compare `dig +short goabonga.com` with the address of the server | your DNS provider |
| a timeout or `Connection refused` everywhere | the server or its network | step 1 |

When PostgreSQL is down the whole api answers 503, `/api/health` included: its pod is only ready with a database.

## Steps

1. Does the server answer? `ssh -i ~/.ssh/ovh_vps ubuntu@<server> uptime`
    - **Yes**: go to step 2.
    - **No**: look at the state of the server and at its screen (KVM) in the control panel of OVHcloud, and at
      the incidents that OVHcloud announces. Restart it from there **once**, as in
      [Restart the server](restart-server.md). Still nothing: open the
      [PRA](../continuity/disaster-recovery.md#1-the-server-is-lost).

2. [Connect](index.md#connect) and look at what is not ready:

    ```sh
    kubectl get nodes
    kubectl get pods --all-namespaces | grep -v -E 'Running|Completed'
    kubectl -n vps get pods
    kubectl -n gateway get gateways,certificates
    ```

    | You see | Go to |
    | --- | --- |
    | kubectl does not answer, or the node is `NotReady` | `sudo systemctl status k3s`, then `sudo systemctl restart k3s`: the containers go on meanwhile |
    | `postgresql-1` is not ready | [PostgreSQL is down](postgresql-down.md) |
    | a pod of `vps` restarts, or is not ready | [A pod restarts](pod-restarts.md) |
    | a pod `cilium` of `kube-system` is not ready | read its logs. If it follows a deployment: [go back](go-back.md) |
    | everything is ready, and the answer is 503 | [Internal certificates](internal-authority.md) |

3. It began with a deployment (`gh run list --workflow kubernetes-apply --limit 3`):
   [go back](go-back.md) before you look for the cause.

4. Tell the visitors, if it lasts: see [Warn the users](../continuity/business-continuity.md#warn-the-users).

## It worked when

The first command of this page prints 200 three times.

## Go back

A restart has nothing to undo.

## If it fails

After 10 minutes, the target for an interruption is passed. After 30 minutes without a cause, choose between
waiting and the [PRA](../continuity/disaster-recovery.md#decide).
