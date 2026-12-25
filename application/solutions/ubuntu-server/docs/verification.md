# Verification

## The state of the server

```sh
ansible-playbook check.yml
```

This playbook changes nothing. It reads what the server **really does**, not what its files say:

- the settings that `sshd` applies (`sshd -T`): a key is needed, and never `root`;
- the rules that nftables has loaded, and that they start with the server;
- the timer of the security updates;
- three settings of the kernel.

`harden.yml` ends with the same checks. Run `check.yml` from time to time, for example from a
scheduled task: when it fails, somebody or something changed the server.

## From outside

```sh
nmap -Pn 192.0.2.10
ssh -o PreferredAuthentications=password admin@192.0.2.10
```

The first command must only show your ports. The second one must be refused.

## What this solution does not do

- It backs up nothing.
- It does not watch your applications, and does not detect an intrusion.
- It does not make you compliant with a standard (CIS, ISO 27001...).
- It was not made for a Kubernetes node, which needs other network rules.
