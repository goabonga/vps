# sysctl

Sets the parameters of the Linux kernel. It writes them to one file of `/etc/sysctl.d`,
applies them, then reads them back.

If one parameter cannot be applied, the role puts back the previous values and the previous
file as far as it can, then fails and says what it could not restore.

## The profiles

A profile is a named set of parameters: `security`, `network`, `memory` and `filesystem`. Their
content is in `roles/sysctl/vars/main.yml`. Both environments use the four profiles.

They are careful on purpose. Most values of `security` are the defaults of Ubuntu: setting
them shows when something else changes them later.

Both environments also set `kernel.unprivileged_bpf_disabled` to 1, over the 2 of the profile.
Cilium sets it to 1, and only a reboot can undo this: the 2 would be refused at every
deployment. Programs without privileges cannot load BPF code with either value.

## Variables

<!-- BEGIN role sysctl -->

### `sysctl_enabled`

bool, `true` by default.

- When false the role does nothing, on the host as in its persistent configuration.

### `sysctl_parameters`

dict, `{}` by default.

- Kernel parameters to manage, as a mapping from the parameter name to its value.
- An empty mapping leaves the host untouched.
- These parameters win over the ones of the profiles.

### `sysctl_persistent`

bool, `true` by default.

- Write the parameters to `sysctl_config_file` so that they survive a reboot.
- When false the role creates and modifies no configuration file.

### `sysctl_config_file`

str, `"/etc/sysctl.d/90-goabonga-vps.conf"` by default.

- The only file the role manages, written with the parameters sorted by name.
- It must be a `.conf` file directly inside `/etc/sysctl.d`. The role never touches `/etc/sysctl.conf` nor any other file.

### `sysctl_apply`

bool, `true` by default.

- Apply the parameters to the running kernel, only the ones that differ from their desired value.
- Together with `sysctl_persistent` it gives four modes. Both true applies and persists. Only `sysctl_apply` applies without persisting. Only `sysctl_persistent` persists for the next boot. Both false only validates the configuration.

### `sysctl_verify`

bool, `true` by default.

- Read every parameter back from the running kernel and fail with the list of the ones that differ from their desired value.
- Without `sysctl_apply` it reports the drift of the running kernel without changing it.

### `sysctl_strict`

bool, `true` by default.

- Fail, before any change, when a parameter does not exist in the running kernel.
- When false such a parameter is skipped with a warning, and is neither applied nor written to the configuration file.
- The check only tells that the parameter exists in the running kernel, not that the kernel accepts the value. A parameter that a kernel module provides is reported while the module is not loaded.

### `sysctl_profiles`

list of str, `[]` by default.

- Named sets of parameters to manage in addition to `sysctl_parameters`. The profiles are applied in the given order, then `sysctl_parameters` wins over all of them.
- `security` is a conservative baseline for a generic Ubuntu VPS. Most of its values are the Ubuntu defaults, kept to detect a drift. It changes the ICMP redirects (accepting and sending them, IPv4 and IPv6), which only matters to a host that routes for others.
- `network` raises the queues of pending connections (`net.core.somaxconn`, `net.ipv4.tcp_max_syn_backlog` and `net.core.netdev_max_backlog`) for a host that serves many clients. They are only ceilings, and nothing is allocated before use.
- `memory` tunes the memory for a server. It swaps less (`vm.swappiness` 10), keeps the file metadata caches longer (`vm.vfs_cache_pressure` 50) and flushes dirty pages earlier and in smaller batches (`vm.dirty_background_ratio` 5 and `vm.dirty_ratio` 15). It leaves `vm.overcommit_memory` alone.
- `filesystem` raises the inotify limits (`fs.inotify.max_user_watches` 262144 and `fs.inotify.max_user_instances` 512) for the tools that follow many files. It leaves `fs.file-max` alone, which Ubuntu already sets practically unlimited.
- Stricter values are not part of the profile. Set them in `sysctl_parameters` when they suit the host. In `kernel.kptr_restrict` 2 hides the pointers even from root (it gets in the way of perf). In `kernel.yama.ptrace_scope` 2 lets only root attach a debugger. In `kernel.unprivileged_bpf_disabled` 1 cannot be undone before a reboot. In `net.core.bpf_jit_harden` 2 costs a little CPU in the BPF JIT. In `kernel.kexec_load_disabled` 1 forbids kexec and kdump until a reboot. In `kernel.io_uring_disabled` 2 breaks the programs that use io_uring. In `fs.protected_fifos` 2 can surprise some scripts. In `fs.suid_dumpable` 0 removes the core dumps of setuid programs. In `net.ipv4.tcp_rfc1337` 1 and `net.ipv4.conf.all.secure_redirects` 0 there is no known cost. In `net.ipv4.conf.all.rp_filter` and `net.ipv4.conf.default.rp_filter` 1 breaks asymmetric routing, VPNs and Kubernetes. In `net.ipv4.conf.all.log_martians` 1 makes the logs noisier.

<!-- END -->
