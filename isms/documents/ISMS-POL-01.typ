#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-POL-01")

= Rules

+ An access has a name, a reason and an end. It is refused by default.
+ A person, an automation, a service and a pipeline never use the same identity.
+ An administration access asks for a key, and for a second factor when the service allows it.
+ The accesses are reviewed every quarter. An access without use is removed.
+ A lost or doubtful access is removed first, studied afterwards.
+ Only the owner acts on production. Other people will be able to one day, through pipelines and a list of names.

= What is done

== The entry points

#table(
  columns: (3.2cm, 1fr, 5cm),
  table.header[Entry point][Protection][Where to see it],
  [SSH, port 22], [Keys only. Root and passwords refused, 3 attempts at most], path("inventories/production/group_vars/all/ssh.yml"),
  [VPN, port 1194], [One key and one certificate per device. A removed device is cut and refused], path("roles/openvpn/templates/server.conf.j2"),
  [Web, ports 80 and 443], [The page and the api. Port 80 only redirects and answers Let's Encrypt], path("kubernetes/components/gateway/gateway.yaml"),
  [Cluster API, port 6443], [Closed to the Internet; open to the VPN and to the server], path("inventories/production/group_vars/all/firewall.yml"),
  [Grafana], [No public entry point; password made again at each start], path("docs/reference/components/grafana.md"),
)

== The people and the pipelines

#table(
  columns: (3.8cm, 1fr),
  table.header[Identity][Rights],
  [The owner], [Administrator of the server, of GitHub and of OVHcloud],
  [Plan pipelines], [Without an approval, from the main branch only. The Terragrunt one reads OVHcloud; the Ansible one connects to the server over SSH; the Kubernetes one compares two versions],
  [Apply pipelines], [Each one waits for an approval. Terragrunt changes the server at OVHcloud, Ansible the system, Kubernetes the version that Flux applies],
  [`GH_PAT` token], [Broad rights on the repository, including the workflows. Checked every day],
)

The rights of the pipelines on the storage and at OVHcloud are in #path("infra/configs/production/config.yaml").

== The services

- Each service proves its name with a certificate of 24 hours. The api and the worker have no password for the database
  or for the queue.
- PostgreSQL and Redis only accept the certificates that are named; OpenBao only shows an application its own secrets.
- In the namespaces of the application and of the monitoring, everything is closed except the DNS and what is opened
  service by service: #path("kubernetes/components/vps/policies.yaml").
- The containers run without privilege in the namespaces of the project ("restricted" profile).

= What is not done

#gap(title: false)[
  - Automation works with the owner's account and may have been allowed to merge and approve (NC-04).
  - The administrator bypasses the protections of the branches and of the environments (NC-07).
  - The plans use production credentials without an approval (NC-23).
  - No access review took place, and the list of the VPN devices is not recorded (NC-17).
  - No check of the second factor of the accounts is recorded. #todo[date of the check; the details stay in the private
    sheet]
  - The list of the people allowed to start a pipeline does not exist yet. One is proposed for the runbooks, not merged
    (pull request 112).
]

= Procedures

== Give an access

+ Write who, to what, why and until when, in the private sheet.
+ Give the smallest right. For the VPN, one name per device: see #path("docs/operations/vpn.md").
+ Verify that the access works, and that a neighbouring one is refused.

== Remove an access

+ Remove it everywhere on the same day: server, VPN, GitHub, OVHcloud.
+ Replace the secrets that the person could read.
+ Write down the date.

== Quarterly review

List and compare with the inventory: GitHub and OVHcloud accounts, SSH keys of the server, VPN devices, secrets and dates
of the GitHub environments, access keys of the storage. Record the date, the differences and what was removed.
