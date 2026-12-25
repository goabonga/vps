# Installation

Allow a quarter of an hour for a first server. Nothing is installed on your computer but Ansible.

## Before you start

- A **new** server with Ubuntu 24.04. On a server that is already in use, read the
  [settings](settings.md) first: the firewall closes everything that you do not open.
- An ed25519 key. To make one: `ssh-keygen -t ed25519`.
- Ansible on your computer: `pipx install ansible-core`.
- Another way in, such as the web console of your host. You should not need it, but check that it
  works.

## 1. Describe your server

```sh
unzip ubuntu-server-1.0.0.zip
cd ubuntu-server-1.0.0
cp inventory/hosts.yml.example inventory/hosts.yml
```

Write the address of the server in `inventory/hosts.yml`, then the ports to open. For a web site:
`firewall_tcp_ports: [22, 80, 443]`.

## 2. Check who the server is

```sh
ssh root@192.0.2.10
```

Compare the fingerprint with the one that your host gives, then accept it. After that, Ansible
refuses a server whose fingerprint changes.

## 3. Create your administration account

```sh
ansible-playbook bootstrap.yml -u root
```

Some hosts give an account `ubuntu` instead of `root`: write `-u ubuntu`. If it asks for a password
for `sudo`, add `--ask-become-pass`.

Try the new account before you go on:

```sh
ssh admin@192.0.2.10 sudo true
```

## 4. See what will change, then harden

```sh
ansible-playbook harden.yml --check --diff
ansible-playbook harden.yml
```

On a new server, the first command may stop at a package or a service that is not installed yet:
this is expected, and nothing has changed.

## What if I am locked out?

Before it touches SSH and the firewall, the server keeps the former settings and starts a countdown
of three minutes. Ansible then connects again with the new ones. If it cannot, nobody stops the
countdown, and **the server puts the former settings back by itself**.

Wait three minutes, correct, start again.
