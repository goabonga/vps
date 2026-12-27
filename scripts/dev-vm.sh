#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
#
# Creates and drives the VM of the development environment on local KVM
# (libvirt, system connection): the same Ubuntu cloud image as the VPS, alone on
# a network of its own, at the fixed address of inventories/development/hosts.yml.
# The network is the /24 of this address: change it there if something else uses it.
#
# Everything generated lives in .dev/ (not committed): the SSH key pair used by
# Ansible, created once, and the downloaded image, so neither is recreated
# when the VM is. The disks are volumes of the libvirt storage pool below.
#
# Usage: scripts/dev-vm.sh up|down|destroy|status|ssh [command...]
#        scripts/dev-vm.sh deploy [--branch <name>] [--build <service>,...]
#        scripts/dev-vm.sh reset
#        scripts/dev-vm.sh pages [--password]
#   up       create the VM and its network if needed, start them with 8 GB of memory
#            and wait for SSH
#   down     shut the VM down (its disk is kept)
#   destroy  delete the VM, its disks and its network (the key and the image are kept)
#   status   state of the VM
#   ssh      open a shell (or run a command) on the VM
#   deploy   run the whole stack in the VM from the working tree, or from a branch, and
#            build the images of application/ from this code: see scripts/dev_deploy.py
#   reset    follow main on GitHub again, and remove what deploy made
#   pages    open the pages of the VPN, such as Grafana, from this computer until Ctrl+C

set -euo pipefail

NAME=vps-dev-01
MAC=52:54:00:00:00:61
CPUS=2
MEMORY_MIB=8192
SPARE_MIB=1024
DISK_SIZE=20G
NETWORK=vps-dev
BRIDGE=virbr-vps-dev
POOL=images
IMAGE_URL=https://cloud-images.ubuntu.com/releases/resolute/release
IMAGE_FILE=ubuntu-26.04-server-cloudimg-amd64.img

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
IP=$(awk '$1 == "ansible_host:" { print $2 }' "${ROOT}/inventories/development/hosts.yml")
SUBNET=${IP%.*}
STATE="${ROOT}/.dev"
KEY="${STATE}/ssh/id_ed25519"
SYSTEM_VOLUME="${NAME}-system.qcow2"
SEED_VOLUME="${NAME}-seed.iso"

fail() {
  echo "dev-vm.sh: $1" >&2
  exit 1
}

# Its output is read with "grep > /dev/null": -q stops early, which pipefail takes for a failure.
virsh() { LC_ALL=C command virsh -c qemu:///system "$@"; }

SSH_EXTRA=()

ssh_vm() {
  ssh -i "$KEY" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    -o LogLevel=ERROR -o BatchMode=yes -o ConnectTimeout=3 \
    ${SSH_EXTRA[@]+"${SSH_EXTRA[@]}"} "ubuntu@${IP}" "$@"
}

domain_exists() { virsh dominfo "$NAME" > /dev/null 2>&1; }
domain_running() { [ "$(virsh domstate "$NAME" 2> /dev/null)" = "running" ]; }
volume_exists() { virsh vol-info --pool "$POOL" "$1" > /dev/null 2>&1; }

ensure_key() {
  if [ ! -f "$KEY" ]; then
    mkdir -p "${STATE}/ssh"
    chmod 700 "${STATE}/ssh"
    ssh-keygen -q -t ed25519 -N "" -C "${NAME}" -f "$KEY"
    echo "generated ${KEY}"
  fi
}

ensure_image() {
  local image="${STATE}/${IMAGE_FILE}"
  if [ ! -f "$image" ]; then
    mkdir -p "$STATE"
    echo "downloading ${IMAGE_FILE}"
    curl -fL --progress-bar -o "${image}.part" "${IMAGE_URL}/${IMAGE_FILE}"
    local expected actual
    expected=$(curl -fsSL "${IMAGE_URL}/SHA256SUMS" | awk -v f="*${IMAGE_FILE}" '$2 == f { print $1 }')
    actual=$(sha256sum "${image}.part" | awk '{ print $1 }')
    if [ -z "$expected" ] || [ "$expected" != "$actual" ]; then
      rm -f "${image}.part"
      echo "checksum of ${IMAGE_FILE} does not match" >&2
      exit 1
    fi
    mv "${image}.part" "$image"
  fi
}

# Says what is missing on this computer before anything is made.
check_host() {
  command -v virsh > /dev/null || fail "virsh is not installed: the VM needs libvirt"
  virsh uri > /dev/null 2>&1 || fail "libvirt does not answer: is libvirtd running, and is your user in the group libvirt?"
  virsh pool-info "$POOL" 2> /dev/null | grep '^State: *running' > /dev/null ||
    fail "the storage pool ${POOL} of libvirt does not run: virsh -c qemu:///system pool-start ${POOL}"
}

check_memory() {
  local free
  if domain_running; then return 0; fi
  free=$(awk '/^MemAvailable/ { print int($2 / 1024) }' /proc/meminfo)
  if [ "$free" -lt $((MEMORY_MIB + SPARE_MIB)) ]; then
    fail "this computer has ${free} MiB of memory left, and the VM needs ${MEMORY_MIB} and ${SPARE_MIB} to spare"
  fi
}

network_exists() { virsh net-info "$NETWORK" > /dev/null 2>&1; }
# The address of the VM is reserved for it in the network that this script made.
network_is_ours() { virsh net-dumpxml "$NETWORK" | grep "mac='${MAC}'" > /dev/null; }

# The VM used to be on the network named "default", which other VMs may share: only the
# reservation of its address is removed there.
remove_old_reservation() {
  local reservation scope=(--config)
  reservation=$(virsh net-dumpxml default 2> /dev/null | grep -o "<host mac='${MAC}'.*/>" || true)
  if [ -z "$reservation" ]; then return 0; fi
  if virsh net-info default | grep '^Active: *yes' > /dev/null; then scope+=(--live); fi
  virsh net-update default delete ip-dhcp-host "$reservation" "${scope[@]}" > /dev/null
  echo "removed the reservation of ${NAME} on the network default"
}

check_old_network() {
  if domain_exists && ! virsh domiflist "$NAME" | awk '{ print $3 }' | grep -x "$NETWORK" > /dev/null; then
    fail "this VM was made before it had a network of its own. Make a new one: scripts/dev-vm.sh destroy, then up"
  fi
}

# Neither a route of this computer nor another network of libvirt may have these addresses.
check_free_range() {
  local range="${SUBNET}.0/24" used other
  used=$({ ip -4 route show root "$range"; ip -4 route show match "$range"; } |
    grep -vE '^(default|0\.0\.0\.0/1|128\.0\.0\.0/1) ' || true)
  if [ -n "$used" ]; then
    fail "${range} is already used on this computer (${used%%$'\n'*}): change ansible_host in inventories/development/hosts.yml"
  fi
  if ip link show "$BRIDGE" > /dev/null 2>&1; then
    fail "an interface named ${BRIDGE} already exists, and this script did not make it"
  fi
  for other in $(virsh net-list --all --name); do
    if virsh net-dumpxml "$other" | grep -E "<ip address='${SUBNET//./\\.}\.|<bridge name='${BRIDGE}'" > /dev/null; then
      fail "the network ${other} of libvirt already uses ${range} or ${BRIDGE}: change ansible_host in inventories/development/hosts.yml"
    fi
  done
}

define_network() {
  virsh net-define /dev/stdin > /dev/null << XML
<network xmlns:dnsmasq='http://libvirt.org/schemas/network/dnsmasq/1.0'>
  <name>${NETWORK}</name>
  <forward mode='nat'/>
  <bridge name='${BRIDGE}' stp='on' delay='0'/>
  <dns enable='no'/>
  <ip address='${SUBNET}.1' netmask='255.255.255.0'>
    <dhcp>
      <host mac='${MAC}' name='${NAME}' ip='${IP}'/>
    </dhcp>
  </ip>
  <dnsmasq:options>
    <dnsmasq:option value='dhcp-option=option:dns-server,1.1.1.1,9.9.9.9'/>
  </dnsmasq:options>
</network>
XML
}

check_network() {
  if ! network_exists; then
    check_free_range
  elif ! network_is_ours; then
    fail "a network named ${NETWORK} already exists, and this script did not make it"
  elif ! virsh net-dumpxml "$NETWORK" | grep "ip='${IP}'" > /dev/null; then
    fail "the network ${NETWORK} was made for another address than ${IP}: scripts/dev-vm.sh destroy, then up"
  fi
}

ensure_network() {
  if ! network_exists; then
    define_network
    echo "made the network ${NETWORK}, ${SUBNET}.0/24"
  fi
  if ! virsh net-info "$NETWORK" | grep '^Active: *yes' > /dev/null; then
    virsh net-start "$NETWORK" > /dev/null || fail "the network ${NETWORK} does not start"
  fi
}

remove_network() {
  if ! network_exists || ! network_is_ours; then return 0; fi
  if virsh net-info "$NETWORK" | grep '^Active: *yes' > /dev/null; then virsh net-destroy "$NETWORK" > /dev/null; fi
  virsh net-undefine "$NETWORK" > /dev/null
}

# Uploads a file into a new volume of the pool.
create_volume() {
  local volume=$1 format=$2 capacity=$3 file=$4
  virsh vol-create-as "$POOL" "$volume" "$capacity" --format "$format" > /dev/null
  virsh vol-upload --pool "$POOL" "$volume" "$file" > /dev/null
}

ensure_volumes() {
  if ! volume_exists "$SYSTEM_VOLUME"; then
    create_volume "$SYSTEM_VOLUME" qcow2 "$(stat -c %s "${STATE}/${IMAGE_FILE}")B" "${STATE}/${IMAGE_FILE}"
    virsh vol-resize --pool "$POOL" "$SYSTEM_VOLUME" "$DISK_SIZE" > /dev/null
  fi
  if ! volume_exists "$SEED_VOLUME"; then
    local seed="${STATE}/seed"
    rm -rf "$seed"
    mkdir -p "$seed"
    printf 'instance-id: %s\nlocal-hostname: %s\n' "$NAME" "$NAME" > "${seed}/meta-data"
    printf '#cloud-config\nssh_authorized_keys:\n  - %s\n' "$(cat "${KEY}.pub")" > "${seed}/user-data"
    xorriso -as genisoimage -quiet -output "${seed}.iso" -volid cidata -joliet -rock \
      "${seed}/user-data" "${seed}/meta-data"
    create_volume "$SEED_VOLUME" raw "$(stat -c %s "${seed}.iso")B" "${seed}.iso"
  fi
}

define_domain() {
  virsh define /dev/stdin > /dev/null << XML
<domain type='kvm'>
  <name>${NAME}</name>
  <memory unit='MiB'>${MEMORY_MIB}</memory>
  <vcpu>${CPUS}</vcpu>
  <os>
    <type arch='x86_64' machine='q35'>hvm</type>
    <boot dev='hd'/>
  </os>
  <features><acpi/><apic/></features>
  <cpu mode='host-passthrough'/>
  <devices>
    <disk type='volume' device='disk'>
      <driver name='qemu' type='qcow2'/>
      <source pool='${POOL}' volume='${SYSTEM_VOLUME}'/>
      <target dev='vda' bus='virtio'/>
    </disk>
    <disk type='volume' device='disk'>
      <driver name='qemu' type='raw'/>
      <source pool='${POOL}' volume='${SEED_VOLUME}'/>
      <target dev='vdc' bus='virtio'/>
      <readonly/>
    </disk>
    <interface type='network'>
      <source network='${NETWORK}'/>
      <mac address='${MAC}'/>
      <model type='virtio'/>
    </interface>
    <serial type='pty'/>
    <console type='pty'/>
  </devices>
</domain>
XML
}

# A VM created with another amount keeps it: it only changes while the VM is off.
set_memory() {
  virsh setmaxmem "$NAME" "${MEMORY_MIB}MiB" --config > /dev/null
  virsh setmem "$NAME" "${MEMORY_MIB}MiB" --config > /dev/null
}

wait_for_ssh() {
  for _ in $(seq 1 60); do
    if ssh_vm true 2> /dev/null; then
      echo "${NAME} is ready: ubuntu@${IP}"
      return 0
    fi
    sleep 3
  done
  echo "${NAME} did not answer on SSH within 3 minutes" >&2
  return 1
}

cmd_up() {
  check_host
  check_old_network
  check_network
  check_memory
  remove_old_reservation
  ensure_key
  ensure_image
  ensure_network
  ensure_volumes
  domain_exists || define_domain
  if ! domain_running; then
    set_memory
    virsh start "$NAME" > /dev/null
  fi
  wait_for_ssh
}

cmd_down() {
  if domain_running; then virsh shutdown "$NAME" > /dev/null; fi
}

cmd_destroy() {
  if domain_running; then virsh destroy "$NAME" > /dev/null; fi
  if domain_exists; then virsh undefine "$NAME" > /dev/null; fi
  for volume in "$SYSTEM_VOLUME" "$SEED_VOLUME"; do
    if volume_exists "$volume"; then virsh vol-delete --pool "$POOL" "$volume" > /dev/null; fi
  done
  remove_network
  remove_old_reservation
  rm -rf "${STATE}/seed" "${STATE}/seed.iso"
}

cmd_status() {
  if domain_exists; then
    echo "${NAME}: $(virsh domstate "$NAME") (${IP})"
  else
    echo "${NAME}: not created"
  fi
}

case "${1:-}" in
  deploy | reset | pages) DEV_VM_ADDRESS=$IP DEV_VM_KEY=$KEY exec python3 "${ROOT}/scripts/dev_deploy.py" "$@" ;;
  up) cmd_up ;;
  down) cmd_down ;;
  destroy) cmd_destroy ;;
  status) cmd_status ;;
  ssh) shift; SSH_EXTRA=(-t); ssh_vm "$@" ;;
  *) sed -n '/^# Usage/,/^$/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
