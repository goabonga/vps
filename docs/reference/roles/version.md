# version

Prints on the host the version that is deployed: `deployment_version`. This also proves that
Ansible reaches the host.

In production, the pipelines give the value with `-e deployment_version=...`. After a
successful deployment they also write it in
`inventories/production/group_vars/all/ansible.yml`. In development it is always the word
`development`: nothing is released from there.
