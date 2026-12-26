# Floods

What limits a flood of connections on the public web, for every application behind the gateway, and what
does not.

## What is protected

| Where | What it does | Where to change it |
| --- | --- | --- |
| OVHcloud | its Anti-DDoS, [included with a VPS](https://docs.us.ovhcloud.com/en/bare-metal-cloud/vps/faq), filters the attacks on the network before the server | nothing to set |
| The kernel | SYN cookies and queues of 4096 connections: a flood of connections that never finish to open does not fill it | the profiles of the [sysctl](../reference/roles/sysctl.md) role |
| The firewall | one address, or one /64 network of IPv6, opens 300 connections to the web at once, then 10 in each second | `firewall_limit_*` in `inventories/<env>/group_vars/all/firewall.yml` |
| The gateway | a request that makes no progress for 60 seconds ends, headers that never finish included. It was 300 | `proxy-stream-idle-timeout-seconds` in `kubernetes/components/cilium/release.yaml` |

The gateway also adds the address of the caller at the end of `X-Forwarded-For`. What the caller wrote
stays before it: **a service must only believe the last address**, and limit its own costly requests with
it.

## What is not protected

- **A large distributed attack.** Each address stays below its limit, and the line or the processor of one
  server fills up anyway.
- **The number of open connections of one address.** Cilium takes the connections of the gateway out of the
  tracking of the kernel, and nftables cannot count them. A connection without a request stays open for an
  hour in the gateway.
- **The number of requests.** One connection carries several, at the same time in HTTP/2. The gateway of
  Cilium 1.20 has no limit of requests: neither the Gateway API nor the chart offers one. Each service must
  limit its own.
- **A body that is sent slowly.** Each piece counts as progress: the service must set a time limit.

A lower `envoy.maxGlobalDownstreamConnections` looks like a solution and is not one: once this total is
reached, the gateway also refuses the check of its own health, and Kubernetes restarts it.

## Change the limit

Change `firewall_limit_burst` or `firewall_limit_rate` in
`inventories/<env>/group_vars/all/firewall.yml`, on the development VM first. Many people can share one
address, in an office or at a mobile operator: rather raise the values than lower them.

For the gateway, 60 seconds is also the longest silence of a service that prepares its answer, or of a
WebSocket. Raise it before you publish a service that needs more.

## After the deployment

The run of Ansible proves that SSH still answers, not the web:

```sh
curl -sI https://goabonga.com | head -1                                 # from outside
sudo nft list chain inet goabonga_vps limit_callers                     # the packets that were refused
sudo nft list set inet goabonga_vps callers4                            # the addresses that are followed
kubectl -n gateway get ciliumenvoyconfig cilium-gateway-public -o yaml | grep streamIdleTimeout
```

A count of refused packets that rises on a normal day means that the limit is too low. Nothing collects
this count: no alert tells it.

## Undo

SSH, the VPN and the containers never pass through the limit, and the firewall puts its previous rules back
by itself when no new connection to SSH works. So the way in stays open to undo the rest:

- **At once**, on the server. The limit is back after the next deployment, or a reboot:

    ```sh
    sudo nft flush chain inet goabonga_vps limit_callers
    ```

- **For good**: set `firewall_limited_tcp_ports: []`, and [deploy](deploy.md).
- **The gateway**: remove `proxy-stream-idle-timeout-seconds`, and deploy `kubernetes/`.

If SSH itself does not answer, start the server in the rescue mode of OVHcloud and remove
`/etc/goabonga-vps-firewall.nft` from its disk: the server then starts without these rules. This was not
tried.

## A filter outside

Only a network larger than the attack stops a large distributed one. A CDN with a filter, such as
Cloudflare, stands in front of the server. Nothing of this is set up, and it is a decision of the owner:

- **Cost.** At Cloudflare the protection without a limit of traffic is in the
  [free plan](https://www.cloudflare.com/plans/network-cdn/). The Pro plan is at 20 to 25 dollars a month
  and Business at 200 to 250, in December 2026.
- **Who reads the traffic.** The provider ends the TLS of the visitor and opens another one to the server:
  it can read everything, passwords and sessions included.
- **What changes here.** The DNS moves to the provider. The ports 80 and 443 must then only accept its
  networks, or an attacker goes around it. Every visitor comes from these networks: the limit of the
  firewall must be raised or removed, and the address of the caller read from another place.
