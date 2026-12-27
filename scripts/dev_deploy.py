#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Runs the whole stack in the development VM from the code of this computer.

scripts/dev-vm.sh calls it, and tells it how to reach the VM. Nothing is pushed to GitHub
nor to a registry: the VM holds a Git repository, whose commits are signed by a key made
there, and Flux follows it. The images are built in the VM by BuildKit, as in the ci.

  deploy  makes the VM run the files of the working tree, with the changes that are not
          committed. It starts the VM, runs the playbook when what it reads changed, makes
          the keys of step-ca, OpenBao and the accounts that it lacks, builds the services
          of application/ that changed since main, and waits until everything is ready.
          The other services run the images that kubernetes/ names.
  reset   makes Flux follow main on GitHub again, with the released images, and removes
          from the VM what deploy put there. The data stays: "scripts/dev-vm.sh destroy"
          gives a new VM.
  pages   opens the pages of the VPN from this computer, without its VPN, until Ctrl+C: a
          tunnel of SSH from 127.0.0.2 to the VM, which calls the gateway. It asks sudo for
          the port 443, since the pages only work at their real addresses, and says which
          line /etc/hosts needs.

Usage: scripts/dev-vm.sh deploy [--branch <name>] [--build <service>,...]
       scripts/dev-vm.sh reset
       scripts/dev-vm.sh pages [--password]
  --branch  a branch, a tag or a commit that this computer has, instead of the working
            tree, which is left as it is. Its playbook runs on this computer, with your
            rights: read the code of somebody else, or of a fork, before.
  --build   the services to build, changed or not, or "all", instead of the changed ones
  --password  prints the password of the user "admin" of Grafana too
"""

import argparse
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
MAIN = "origin/main"
ENVIRONMENT = "kubernetes/environments/development"
KEYS = Path.home() / ".local/share/goabonga-vps"

# Everything that is put in the VM, but for the images, is there.
WORK = "/var/lib/goabonga-vps-local"
SERVER = "goabonga-vps-local"
# Not the port of the tests, which serve a repository too.
PORT = 18084
KUBECTL = "/usr/local/bin/k3s kubectl"
CTR = "/usr/local/bin/k3s ctr"
# No registry has this name, and Kubernetes is told not to ask any.
IMAGES = "localhost/vps-"

# https://github.com/moby/buildkit/releases. Change the version and the SHA-256 together.
BUILDKIT = "v0.35.2"
BUILDKIT_DIGEST = "4c4f173e211d644cc02b04f6af5701d570888edcc28509e2b2835fa1cff49b67"
BUILDER = "goabonga-vps-buildkit"
SOCKET = f"unix:///run/{BUILDER}.sock"
# BuildKit runs the commands of a Dockerfile in this group, out of its own service.
BUILD_GROUP = "/sys/fs/cgroup/buildkit"
# In MiB, in the VM: what a build may take, and what must be free before it starts.
BUILD_MEMORY = 2048
FREE_MEMORY = 1024
READY_SECONDS = 1800
PODS_SECONDS = 300

# What scripts/openbao.py makes for the accounts, and for what knows people by them: Grafana, the
# api and the ssr.
ACCOUNTS_KEY = ("make", "auth/auth", "encryption-keys")
GRAFANA_SECRET = ("share", "auth/auth", "monitoring/grafana", "grafana-client")
API_SECRET = ("share", "auth/auth", "vps/api", "api-client")
SSR_SECRET = ("share", "auth/auth", "vps/ssr", "ssr-client")
SESSIONS_KEY = ("make", "vps/ssr", "session-keys")

# Where "pages" opens the pages of the VPN: not where a program of this computer usually listens.
LOCAL = "127.0.0.2"

# What the VM does not need.
UNUSED = ("infra/", "docs/", "tests/", ".github/", "inventories/production/", "kubernetes/environments/production/")
# Names of secrets. A file that Git does not know may have one without being ignored.
SECRETS = (".env", ".env.*", "*.key", "*.pem", "*.p12", "*.pfx", "*.kdbx", "id_*", "credentials*", "kubeconfig*", ".vault_pass")
# What the playbook reads: it runs again when one of them changes.
PLAYBOOK = (
    "roles/",
    "playbooks/",
    "inventories/",
    "galaxy.yml",
    "requirements.yml",
    "ansible.cfg",
    "kubernetes/components/cilium/",
    "kubernetes/components/flux/",
    "kubernetes/components/gateway-api/",
    f"{ENVIRONMENT}/cilium.yaml",
)
# What the playbook gets from the environment: neither the tokens nor the agents of the owner.
PASSED = re.compile(r"PATH|HOME|USER|TERM|LANG|LC_.*|TMPDIR|SSL_CERT_\w+|UV_\w+|XDG_CACHE_HOME|(?i:https?_proxy|no_proxy)")


class Failure(Exception):
    """Something that the owner can read and act on."""


def output(*command, check=True):
    run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    if check and run.returncode:
        raise Failure(f"{shlex.join(command)} failed: {run.stderr.strip()}")
    return run.stdout if run.returncode == 0 else ""


# --- What to deploy ----------------------------------------------------------


@dataclass
class Source:
    """The code to deploy: a commit, or the working tree over it."""

    commit: str
    local: bool
    title: str = ""
    changed: tuple = ()

    @property
    def revision(self):
        """What the images say of the code they come from."""
        dirty = self.local and output("git", "status", "--porcelain", "--", "application").strip()
        return f"{self.commit}-dirty" if dirty else self.commit


def is_secret(path):
    return any(fnmatch(PurePosixPath(path).name.lower(), pattern) for pattern in SECRETS)


def untracked():
    return output("git", "ls-files", "-z", "--others", "--exclude-standard").split("\0")[:-1]


def find(name):
    """The commit of a branch, a tag or a commit. A branch of this computer comes first."""
    for reference in (f"refs/heads/{name}", f"refs/remotes/origin/{name}", f"refs/tags/{name}", name):
        found = output("git", "rev-parse", "--verify", "--quiet", "--end-of-options", f"{reference}^{{commit}}", check=False)
        if found:
            return found.split()[-1]
    raise Failure(f"no branch, tag nor commit is named {name} on this computer. If it is on GitHub: git fetch origin")


def choose(branch):
    """The source, and the files that changed since it left main."""
    commit = find(branch) if branch else output("git", "rev-parse", "HEAD").strip()
    base = output("git", "merge-base", commit, MAIN, check=False).strip()
    if not base:
        raise Failure(f"{MAIN} is needed to know what changed: git fetch origin")
    versions = [base, commit] if branch else [base]
    changed = output("git", "diff", "-z", "--name-only", "--no-renames", *versions).split("\0")[:-1]
    if not branch:
        changed += [path for path in untracked() if not is_secret(path)]
    subject = output("git", "log", "-1", "--format=%h %s", commit).strip()
    title = f"{branch}, at {subject}" if branch else f"the working tree, on {subject}"
    return Source(commit, not branch, title, tuple(changed))


def export(source, tree):
    """Copies the files of the source in a directory. Gives the ones left out for their name."""
    if not source.local:
        archive = subprocess.run(["git", "archive", source.commit], cwd=ROOT, stdout=subprocess.PIPE, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            files.extractall(tree, [one for one in files if not one.name.startswith(UNUSED)], filter="tar")
        return []
    new = untracked()
    left_out = {path for path in new if is_secret(path)}
    for path in {*output("git", "ls-files", "-z").split("\0")[:-1], *new} - left_out:
        # A removed file is still known until the next commit.
        if path.startswith(UNUSED) or not os.path.lexists(ROOT / path):
            continue
        (tree / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / path, tree / path, follow_symlinks=False)
    return sorted(left_out)


# --- What to build -----------------------------------------------------------


@dataclass
class Service:
    """A service of application/ that the cluster runs, from its image and its chart."""

    name: str
    component: str
    chart: Path
    tag: str
    version: str

    @property
    def image(self):
        return f"{IMAGES}{self.name}:{self.tag}"

    @property
    def id(self):
        """The name of its chart in the cluster: another one for each content."""
        return f"{self.component}-{self.tag.rsplit('-', 1)[1]}"


def deployed(tree):
    """The services that the environment runs, and the component of kubernetes/ of each."""
    found = {}
    for path in sorted(tree.glob("kubernetes/components/*/source.yaml")):
        name = re.search(r"^  url: oci://ghcr\.io/goabonga/charts/vps-([a-z0-9-]+)$", path.read_text(), re.MULTILINE)
        if name and (tree / ENVIRONMENT / f"{path.parent.name}.yaml").exists():
            found[name[1]] = path.parent.name
    return found


def reads(tree, service):
    """The paths that an image and its chart are made of, from the root of the repository."""
    dockerfile = tree / "application" / service / "Dockerfile"
    if not dockerfile.exists():
        raise Failure(f"application/{service}/Dockerfile does not exist in this code")
    text = dockerfile.read_text().replace("\\\n", " ")
    copied = {".dockerignore", f"{service}/Dockerfile", f"{service}/charts/"}
    for arguments in re.findall(r"^\s*(?:COPY|ADD)\s+(.+)$", text, re.MULTILINE | re.IGNORECASE):
        if "--from=" not in arguments:
            copied.update(word for word in arguments.split()[:-1] if not word.startswith("--"))
    return [f"application/{path}" for path in sorted(copied)]


def is_read(path, inputs):
    # The .dockerignore leaves the tests out.
    if "/tests/" in path:
        return False
    return any(path == one or path.startswith(one.rstrip("/") + "/") for one in inputs)


def fingerprint(tree, inputs):
    """The same for the same content, whatever the commit or the dates."""
    found = hashlib.sha256()
    for path in sorted(path for path in tree.rglob("*") if path.is_symlink() or path.is_file()):
        name = str(path.relative_to(tree))
        if is_read(name, inputs):
            content = os.readlink(path).encode() if path.is_symlink() else path.read_bytes()
            found.update(f"{name}\0{path.lstat().st_mode & 0o111}\0{len(content)}\0".encode() + content)
    return found.hexdigest()[:12]


def select(tree, changed, asked=None):
    """The services to build, and the ones that changed but keep their released image."""
    services = deployed(tree)
    different = {name for name in services if any(is_read(path, reads(tree, name)) for path in changed)}
    if asked is None:
        return sorted(different), []
    names = set(services) if asked == "all" else {name for name in asked.split(",") if name}
    if unknown := sorted(names - set(services)):
        raise Failure(f"--build: the cluster has no service named {', '.join(unknown)}. It has {', '.join(sorted(services))}")
    if not names:
        raise Failure("--build needs the name of a service")
    return sorted(names), sorted(different - names)


def describe(tree, name):
    """What the image and the chart of a service are called."""
    chart = tree / "application" / name / "charts" / f"vps-{name}"
    text = (chart / "Chart.yaml").read_text()
    versions = [re.search(rf'^{key}: "?([0-9][^"\s]*)"?$', text, re.MULTILINE) for key in ("version", "appVersion")]
    if not all(versions):
        raise Failure(f"application/{name}/charts/vps-{name}/Chart.yaml has no version or no appVersion")
    # A hyphen: a part of a version may not be a number that starts with 0.
    end = f"-local-{fingerprint(tree, reads(tree, name))}"
    return Service(name, deployed(tree)[name], chart, versions[1][1] + end, versions[0][1] + end)


# --- What Flux reads ---------------------------------------------------------


def follow_built(services):
    """The files that Flux starts from: the environment, whose releases use what was built."""
    charts, patches = [], []
    for service in services:
        source = {"kind": "GitRepository", "name": "cluster"}
        charts.append(
            {
                "apiVersion": "source.toolkit.fluxcd.io/v1",
                "kind": "HelmChart",
                "metadata": {"name": service.id, "namespace": "flux-system"},
                "spec": {"interval": "10m", "chart": f"./local/charts/vps-{service.name}", "sourceRef": source},
            }
        )
        image = {"repository": f"{IMAGES}{service.name}", "tag": service.tag, "pullPolicy": "Never"}
        release = {
            "apiVersion": "helm.toolkit.fluxcd.io/v2",
            "kind": "HelmRelease",
            "metadata": {"name": service.component, "namespace": "flux-system"},
            "spec": {"chartRef": {"kind": "HelmChart", "name": service.id}, "values": {"image": image}},
        }
        patch = [{"op": "add", "path": "/spec/patches", "value": [{"patch": json.dumps(release)}]}]
        target = {"group": "kustomize.toolkit.fluxcd.io", "kind": "Kustomization", "name": service.component}
        patches.append({"target": target, "patch": json.dumps(patch)})
    listed = {
        "apiVersion": "kustomize.config.k8s.io/v1beta1",
        "kind": "Kustomization",
        "resources": [f"../{ENVIRONMENT}", *(["charts.yaml"] if charts else [])],
        "patches": patches,
    }
    # JSON is YAML too.
    files = {"kustomization.yaml": json.dumps(listed, indent=2) + "\n"}
    if charts:
        files["charts.yaml"] = "---\n".join(json.dumps(chart, indent=2) + "\n" for chart in charts)
    return files


def write_repository(tree, services):
    """Adds local/ to the files: what Flux starts from, and the charts of what was built."""
    local = tree / "local"
    if os.path.lexists(local):
        raise Failure("this code already has something named local, which deploy writes")
    local.mkdir()
    for service in services:
        # follow_built() would replace them.
        if re.search(r"^  patches:", (tree / ENVIRONMENT / f"{service.component}.yaml").read_text(), re.MULTILINE):
            raise Failure(f"{ENVIRONMENT}/{service.component}.yaml has patches: {service.name} cannot be built")
        copy = local / "charts" / f"vps-{service.name}"
        shutil.copytree(service.chart, copy, symlinks=True)
        text = (copy / "Chart.yaml").read_text()
        text = re.sub(r"^version: .*$", f"version: {service.version}", text, flags=re.MULTILINE)
        text = re.sub(r"^appVersion: .*$", f'appVersion: "{service.tag}"', text, flags=re.MULTILINE)
        (copy / "Chart.yaml").write_text(text)
    for name, content in follow_built(services).items():
        (local / name).write_text(content)


def pack(tree, *names):
    """An archive of some directories, without who owns their files."""
    archive = io.BytesIO()

    def anonymous(item):
        item.uid = item.gid = 0
        item.uname = item.gname = "root"
        return item

    with tarfile.open(fileobj=archive, mode="w:gz", compresslevel=1) as files:
        for name in names:
            files.add(tree / name, name, filter=anonymous)
    return archive.getvalue()


# --- The VM ------------------------------------------------------------------


class Machine:
    def __init__(self, address, key):
        self.address, self.key = address, key
        self.options = "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"
        self.ssh = ["ssh", "-i", key, *self.options.split(), "-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
        self.ssh.append(f"ubuntu@{address}")
        # The scripts that this one calls must never reach another cluster.
        self.environment = {**os.environ, "KUBECTL": shlex.join([*self.ssh, "sudo", *KUBECTL.split()])}

    def try_root(self, script, content=None):
        """Runs a script of sh as root."""
        command = [*self.ssh, f"sudo sh -eu -c {shlex.quote(script)}"]
        return subprocess.run(command, input=content, capture_output=True, check=False)

    def root(self, script, content=None, what="a command"):
        run = self.try_root(script, content)
        if run.returncode:
            lines = (run.stdout + run.stderr).decode(errors="replace").strip().splitlines()[-40:]
            raise Failure("\n".join([f"{what} failed in the VM:", *lines]))
        return run.stdout.decode().strip()

    def kubectl(self, command):
        return self.root(f"{KUBECTL} {command}", what=f"kubectl {command}")

    def exists(self, what):
        return bool(self.kubectl(f"{what} --ignore-not-found --output=name"))

    def has_cluster(self):
        """False on a new VM. After a start of the VM, the cluster needs some time to answer."""
        script = f"""
systemctl is-enabled --quiet k3s.service 2> /dev/null || exit 1
for _ in $(seq 1 60); do
  ! {KUBECTL} get --raw /readyz > /dev/null 2>&1 || exit 0
  sleep 2
done
exit 1
"""
        return self.try_root(script).returncode == 0

    def script(self, name, *arguments):
        """Runs a script of this checkout, never the one of a branch."""
        command = [sys.executable, ROOT / "scripts" / name, *arguments]
        return subprocess.run(command, env=self.environment, check=False).returncode == 0


def server():
    """The program that the tests also use to serve a repository."""
    sys.path.append(str(ROOT / "tests"))
    from served import SERVER as program

    return program


UNIT = f"""[Unit]
Description=The repository that Flux follows, made by scripts/dev-vm.sh deploy
After=network-online.target

[Service]
Environment=HOME=/root
ExecStart=/usr/bin/python3 {WORK}/server.py {PORT} {WORK}
Restart=always
NoNewPrivileges=true
ProtectSystem=strict
PrivateTmp=true

[Install]
WantedBy=multi-user.target
"""
GIT = f"GNUPGHOME={WORK}/gpg git -C {WORK}/repository -c user.name=local -c user.email=local@example.com"


def prepare_repository(vm):
    """Makes the repository, its key and what serves it, once. Gives the public key."""
    script = f"""
umask 077
mkdir -p {WORK}/gpg
[ -d {WORK}/repository/.git ] || git init -q -b main {WORK}/repository
export GNUPGHOME={WORK}/gpg
gpg --batch --quiet --list-secret-keys local@example.com > /dev/null 2>&1 ||
  gpg --batch --quiet --passphrase '' --quick-gen-key local@example.com ed25519 sign never
cat > {WORK}/server.new
if ! cmp -s {WORK}/server.new {WORK}/server.py; then
  mv {WORK}/server.new {WORK}/server.py
  printf %s {shlex.quote(UNIT)} > /etc/systemd/system/{SERVER}.service
  chmod 644 /etc/systemd/system/{SERVER}.service
  systemctl daemon-reload
  systemctl enable --quiet {SERVER}.service
  systemctl restart {SERVER}.service
fi
rm -f {WORK}/server.new
gpg --armor --export local@example.com
"""
    return vm.root(script, server().encode(), "making the repository")


def commit(vm, tree):
    """Commits the files in the VM, when they changed. Gives the commit that Flux must run."""
    script = f"""
umask 077
cd {WORK}/repository
rm -rf kubernetes local
tar -xz
{GIT} add --all --force
{GIT} diff --cached --quiet || {GIT} commit --quiet -Slocal@example.com --message local
{GIT} rev-parse HEAD
"""
    return vm.root(script, pack(tree, "kubernetes", "local"), "writing the files that Flux reads").splitlines()[-1]


# --- Images ------------------------------------------------------------------


def built(vm):
    """The images that were built before and that the cluster still has."""
    if not vm.has_cluster():
        return set()
    return {name for name in vm.root(f"{CTR} images list --quiet").splitlines() if name.startswith(IMAGES)}


STOP_BUILDER = f"""
systemctl stop {BUILDER}.service 2> /dev/null || true
[ ! -d {BUILD_GROUP} ] || find {BUILD_GROUP} -depth -type d -exec rmdir {{}} +
rm -f /run/{BUILDER}.sock /run/{BUILDER}.sock.lock
"""


def start_builder(vm):
    free = int(vm.root("awk '/^MemAvailable/ {print int($2 / 1024)}' /proc/meminfo"))
    if free < FREE_MEMORY:
        raise Failure(f"the VM has only {free} MiB of memory left, and a build needs {FREE_MEMORY}")
    archive = f"https://github.com/moby/buildkit/releases/download/{BUILDKIT}/buildkit-{BUILDKIT}.linux-amd64.tar.gz"
    script = f"""
umask 077
if [ "$(cat {WORK}/buildkit/version 2> /dev/null)" != {BUILDKIT_DIGEST} ]; then
  rm -rf {WORK}/buildkit/bin
  mkdir -p {WORK}/buildkit
  curl -fsSL --retry 3 -o {WORK}/buildkit/archive {archive}
  echo "{BUILDKIT_DIGEST}  {WORK}/buildkit/archive" | sha256sum --check --quiet
  tar -xzf {WORK}/buildkit/archive -C {WORK}/buildkit bin/buildkitd bin/buildctl bin/buildkit-runc
  rm {WORK}/buildkit/archive
  echo {BUILDKIT_DIGEST} > {WORK}/buildkit/version
fi
cat > {WORK}/buildkit/buildkitd.toml
{STOP_BUILDER}
mkdir {BUILD_GROUP}
echo {BUILD_MEMORY}M > {BUILD_GROUP}/memory.max
systemd-run --quiet --collect --unit={BUILDER} \\
  --setenv=PATH={WORK}/buildkit/bin:/usr/sbin:/usr/bin \\
  {WORK}/buildkit/bin/buildkitd --config {WORK}/buildkit/buildkitd.toml --root {WORK}/buildkit/cache --addr {SOCKET}
for _ in $(seq 1 30); do
  {WORK}/buildkit/bin/buildctl --addr {SOCKET} debug workers > /dev/null 2>&1 && exit 0
  sleep 1
done
journalctl --no-pager --lines=20 --unit={BUILDER}
exit 1
"""
    settings = '[worker.oci]\n  gc = true\n  maxUsedSpace = "3GB"\n[worker.containerd]\n  enabled = false\n'
    vm.root(script, settings.encode(), "starting BuildKit")


def build(vm, tree, services, revision):
    """Builds the images in files of the VM: the cluster may not be there yet."""
    context = f"{WORK}/context/application"
    start_builder(vm)
    try:
        unpack = f"umask 077; rm -rf {WORK}/context; mkdir -p {WORK}/context {WORK}/images; tar -xz -C {WORK}/context"
        vm.root(unpack, pack(tree, "application"), "sending application/")
        for service in services:
            started = time.monotonic()
            options = [
                "--progress=plain",
                "--frontend=dockerfile.v0",
                f"--local=context={context}",
                f"--local=dockerfile={context}/{service.name}",
                f"--opt=label:org.opencontainers.image.revision={revision}",
                f"--output=type=docker,name={service.image},dest={WORK}/images/{service.id}.tar",
            ]
            command = shlex.join([f"{WORK}/buildkit/bin/buildctl", "--addr", SOCKET, "build", *options])
            vm.root(command, what=f"the build of {service.name}")
            print(f"{service.image} is built in {time.monotonic() - started:.0f} s", flush=True)
    finally:
        vm.try_root(f"{STOP_BUILDER}\nrm -rf {WORK}/context")


def load(vm, services):
    """Gives the images to the cluster, which must not remove them to make room."""
    for service in services:
        file = f"{WORK}/images/{service.id}.tar"
        script = f"""
{CTR} images import {file} > /dev/null
{CTR} images label {service.image} io.cri-containerd.pinned=pinned > /dev/null
rm {file}
"""
        vm.root(script, what=f"giving {service.image} to the cluster")


def remove_images(vm, kept=()):
    for image in sorted(built(vm) - set(kept)):
        vm.root(f"{CTR} images remove --sync {shlex.quote(image)} > /dev/null", what=f"removing {image}")


def running(pods):
    """What the containers of the application run: the image that was asked, and its digest."""
    found = {}
    for pod in pods:
        if "deletionTimestamp" in pod["metadata"]:
            continue
        ids = {one["name"]: one["imageID"] for one in pod.get("status", {}).get("containerStatuses", [])}
        for container in pod["spec"]["containers"]:
            name = re.search(r"/vps-([a-z0-9-]+):", container["image"])
            if name:
                found.setdefault(name[1], set()).add((container["image"], ids.get(container["name"], "")))
    return found


def mismatch(service, seen, digests):
    """Why the cluster does not run what was built, or None."""
    if not seen:
        return f"no pod runs {service.name}"
    for image, identifier in sorted(seen):
        if image != service.image:
            return f"a pod of {service.name} runs {image}, not {service.image}"
        if not any(digest in identifier for digest in digests):
            return f"a pod of {service.name} runs {identifier or 'nothing yet'}, not {' or '.join(sorted(digests))}"
    return None


def check_images(vm, services):
    """Compares the digests of the running containers with the ones of the images that were built."""
    images = {}
    for service in services:
        image = json.loads(vm.root(f"/usr/local/bin/k3s crictl inspecti --output json {service.image}"))
        listed = vm.root(f"{CTR} images list name=={service.image}")
        labels = image["info"]["imageSpec"]["config"]["Labels"]
        digests = {image["status"]["id"], *re.findall(r"sha256:[0-9a-f]{64}", listed)}
        images[service.name] = (digests, labels["org.opencontainers.image.revision"])
    deadline = time.monotonic() + 120
    while True:
        seen = running(json.loads(vm.kubectl("get pods --all-namespaces --output=json"))["items"])
        wrong = [mismatch(one, seen.get(one.name), images[one.name][0]) for one in services]
        if not any(wrong):
            break
        if time.monotonic() > deadline:
            raise Failure("the cluster does not run what was built:\n" + "\n".join(filter(None, wrong)))
        time.sleep(3)
    for name, containers in sorted(seen.items()):
        code = f"built from {images[name][1]}" if name in images else "released"
        for image, identifier in sorted(containers):
            print(f"{name}: {code}\n  {image}\n  {identifier}")


# --- Steps -------------------------------------------------------------------


def duration(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes} min {seconds:02d}" if minutes else f"{seconds} s"


class Steps:
    """Says what is done, and how long each step took."""

    def __init__(self):
        self.started = time.monotonic()
        self.titles, self.starts = [], []

    def __call__(self, title):
        self.titles.append(title)
        self.starts.append(time.monotonic())
        print(f"\n==> {title}", flush=True)

    def summary(self):
        now = time.monotonic()
        ends = [*self.starts[1:], now]
        lines = [(duration(end - start), title) for title, start, end in zip(self.titles, self.starts, ends, strict=True)]
        return "\n".join(f"{time:>10}  {title}" for time, title in [*lines, (duration(now - self.started), "in all")])


def start_vm():
    if subprocess.run([ROOT / "scripts" / "dev-vm.sh", "up"], check=False).returncode:
        raise Failure("the VM does not run: see above")


def play(vm, tree, variables):
    """Runs the playbook of the tree. Whatever its inventory says, it only reaches the VM."""
    if not (tree / "requirements.yml").exists():
        # Older code took it from Ansible Galaxy.
        shutil.copy2(ROOT / "requirements.yml", tree / "requirements.yml")
    environment = {name: value for name, value in os.environ.items() if PASSED.fullmatch(name)}
    environment["UV_PROJECT"] = str(ROOT)
    forced = {
        "ansible_host": vm.address,
        "ansible_user": "ubuntu",
        "ansible_connection": "ssh",
        "ansible_ssh_private_key_file": vm.key,
        "ansible_ssh_common_args": vm.options,
    }
    playbook = ["ansible-playbook", "-i", "inventories/development", "goabonga.vps.site"]
    playbook += ["-e", json.dumps({**variables, **forced})]
    for command in ([ROOT / "scripts" / "install-collection.sh", "local"], ["uv", "run", "--no-sync", *playbook]):
        if subprocess.run(command, cwd=tree, env=environment, check=False).returncode:
            raise Failure("it failed: see above")


def make_step_ca(vm):
    if not sys.stdin.isatty():
        raise Failure("a password is asked for the root key of step-ca: run this in a terminal")
    print("The root key of this environment stays on this computer. Its password is asked here.", flush=True)
    if not vm.script("step-ca.py", "init", "development"):
        raise Failure("scripts/step-ca.py init development failed: see above")


def set_aside(directory):
    """A new OpenBao makes a new recovery key: the one of a VM that is gone gets another name."""
    old = directory / "recovery.key"
    if old.exists():
        kept = old.rename(directory / f"recovery.key.{datetime.now():%Y%m%d-%H%M%S}")
        print(f"The recovery key of the previous VM is now {kept}.", flush=True)


def make_openbao(vm):
    if not vm.script("openbao.py", "init", "development"):
        raise Failure("scripts/openbao.py init development failed: see above")


def make_accounts(vm, commands):
    """The accounts wait for what only an OpenBao that runs can keep."""
    script = f"""
for _ in $(seq 1 {READY_SECONDS // 15}); do
  ! {KUBECTL} --namespace openbao get pod openbao-0 > /dev/null 2>&1 ||
    ! {KUBECTL} --namespace openbao wait pod/openbao-0 --for=condition=Ready --timeout=10s > /dev/null 2>&1 || exit 0
  sleep 5
done
{KUBECTL} --namespace flux-system get kustomizations
exit 1
"""
    with hurried(vm):
        vm.root(script, what="waiting for OpenBao")
    for command in commands:
        if not vm.script("openbao.py", *command):
            raise Failure(f"scripts/openbao.py {shlex.join(command)} failed: see above")


def make_first(vm, commands):
    """In a VM that already runs OpenBao: the accounts stop when an application of theirs has no
    secret, and Flux then goes back to the previous release. Says whether it did."""
    if vm.try_root(f"{KUBECTL} --namespace openbao wait pod/openbao-0 --for=condition=Ready --timeout=60s").returncode:
        return False
    make_accounts(vm, commands)
    return True


def restart_grafana(vm):
    """It only reads its secret when it starts, and may have started before the secret was there."""
    script = f"""
kubectl="{KUBECTL} --namespace monitoring"
$kubectl wait externalsecret/grafana-accounts --for=condition=Ready --timeout=360s > /dev/null
$kubectl rollout restart deployment/grafana > /dev/null
$kubectl rollout status deployment/grafana --timeout=180s
"""
    vm.root(script, what="starting Grafana again")


def waiting(reason):
    """A command that names the Kustomizations of Flux that are in a state."""
    fields = '{range .items[*]}{.metadata.name} {.status.conditions[?(@.type=="Ready")].reason}{"\\n"}{end}'
    listed = f"{KUBECTL} --namespace flux-system get kustomizations --output=jsonpath={shlex.quote(fields)}"
    return f"""{listed} | awk '$2 == "{reason}" {{ print $1 }}'"""


def stop_waiting(vm):
    """Flux waits up to 15 minutes for code that does not work before it reads new files: it starts again."""
    script = f"""
[ -n "$({waiting("Progressing")})" ] || exit 0
{KUBECTL} --namespace flux-system delete pod --selector=app=kustomize-controller --wait=true
{KUBECTL} --namespace flux-system rollout status deployment/kustomize-controller --timeout=120s
"""
    vm.root(script, what="starting Flux again")


@contextmanager
def hurried(vm):
    """Flux looks again at what waits for something else after 30 s: it is asked to do it at once."""
    done = threading.Event()
    script = f"""
names=$({waiting("DependencyNotReady")})
[ -z "$names" ] || {KUBECTL} --namespace flux-system annotate --overwrite kustomization $names \\
  reconcile.fluxcd.io/requestedAt=$(date +%s)
"""

    def hurry():
        while not done.wait(5):
            vm.try_root(script)

    thread = threading.Thread(target=hurry, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()


def late_pods(vm):
    """The pods that are not ready. The ones that are finished, well or not, do not count."""
    running = "--field-selector=status.phase!=Succeeded,status.phase!=Failed"
    pods = vm.kubectl(f"get pods --all-namespaces {running} --no-headers").splitlines()
    return [line for line in pods if not re.search(r"\b(\d+)/\1 +Running", line)]


def wait(vm, revision):
    with hurried(vm):
        ready = vm.script("kubernetes-wait.py", revision, str(READY_SECONDS))
    # Just after a start of the VM, Flux still says what was true before.
    deadline = time.monotonic() + PODS_SECONDS
    while (late := late_pods(vm)) and ready and time.monotonic() < deadline:
        time.sleep(3)
    if late or not ready:
        warnings = vm.kubectl("get events --all-namespaces --field-selector=type=Warning --sort-by=.lastTimestamp --no-headers")
        said = ["not everything is ready: see above. The pods that wait:", *late]
        raise Failure("\n".join([*said, "The last warnings of the cluster:", *warnings.splitlines()[-10:]]))


def published(routes):
    """The names that each gateway answers to: the public one, and the one of the VPN."""
    names = {"public": set(), "vpn": set()}
    for route in routes:
        parents = {parent["name"] for parent in route["spec"].get("parentRefs", [])}
        names["vpn" if "vpn" in parents else "public"].update(route["spec"].get("hostnames", []))
    # They go to a terminal, and into /etc/hosts.
    return {one: sorted(name for name in found if re.fullmatch(r"[a-z0-9][a-z0-9.-]*", name)) for one, found in names.items()}


def addresses(address, names, vpn_address):
    """How to reach the names of each gateway."""
    lines = ["The public gateway publishes nothing."]
    if names["public"]:
        lines = [
            "To open:",
            *(f"  https://{name}" for name in names["public"]),
            "This computer finds them once /etc/hosts has this line:",
            f"  {address} {' '.join(names['public'])}",
            "Their certificate is self-signed: the browser asks to accept it, once for each name.",
        ]
    if names["vpn"]:
        lines += [
            "Only for a device of the VPN of the VM, which docs/operations/vpn.md tells how to add:",
            *(f"  https://{name}" for name in names["vpn"]),
            "A device that does not ask the DNS of the VPN needs this line in its /etc/hosts:",
            f"  {vpn_address} {' '.join(names['vpn'])}",
            "Without the VPN, open them from this computer: scripts/dev-vm.sh pages",
        ]
    return "\n".join(lines)


def vpn_gateway(vm):
    """Its address, or nothing."""
    field = shlex.quote("jsonpath={.status.addresses[0].value}")
    return vm.kubectl(f"--namespace gateway get gateway vpn --ignore-not-found --output={field}")


def list_names(vm):
    return published(json.loads(vm.kubectl("get httproutes --all-namespaces --output=json"))["items"])


def show_addresses(vm):
    names = list_names(vm)
    print(addresses(vm.address, names, vpn_gateway(vm) if names["vpn"] else ""))


def deploy(vm, options, step):
    source = choose(options.branch)
    with tempfile.TemporaryDirectory(prefix="goabonga-vps-") as directory:
        tree = Path(directory)
        step(f"Read {source.title}")
        remote = output("git", "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{options.branch}", check=False).strip()
        if remote not in ("", source.commit):
            print(f"origin/{options.branch} is at another commit, {remote[:8]}: this is the one of this computer")
        for path in export(source, tree):
            print(f"{path} is left out: its name is the one of a secret")
        if not (tree / ENVIRONMENT / "kustomization.yaml").exists():
            raise Failure(f"this code has no {ENVIRONMENT}")
        names, left = select(tree, source.changed, options.build)
        services = [describe(tree, name) for name in names]
        print(f"Built from this code: {', '.join(names) or 'nothing'}")
        print(f"Released images: {', '.join(sorted(set(deployed(tree)) - set(names))) or 'none'}")
        if left:
            print(f"WARNING: {', '.join(left)} changed, but --build leaves it out: the released image does not have this code")
        write_repository(tree, services)

        step("Start the VM")
        start_vm()
        key = prepare_repository(vm)

        have = built(vm)
        missing = [service for service in services if service.image not in have]
        if missing:
            step(f"Build {', '.join(service.name for service in missing)}")
            build(vm, tree, missing, source.revision)

        variables = {
            "flux_repository": f"http://{vm.address}:{PORT}/repository/.git",
            "flux_path": "local",
            "flux_branch": "main",
            "flux_tag": "",
            "flux_public_keys": [key],
        }
        done = fingerprint(tree, PLAYBOOK) + hashlib.sha256(json.dumps(variables).encode()).hexdigest()[:12]
        if not vm.has_cluster() or vm.root(f"cat {WORK}/playbook 2> /dev/null || true") != done:
            step("Run the playbook")
            # A run that stops in the middle is not done.
            vm.root(f"rm -f {WORK}/playbook")
            play(vm, tree, variables)
            vm.root(f"echo {done} > {WORK}/playbook")

        has = {name for name in ("step-ca", "openbao", "vps-auth") if (tree / ENVIRONMENT / f"{name}.yaml").exists()}
        # "share" replaces what exists: it is only called without it.
        secrets = {
            ACCOUNTS_KEY: "auth get secret auth-keys",
            GRAFANA_SECRET: "monitoring get secret grafana-accounts",
            API_SECRET: "vps get secret api-accounts",
            SSR_SECRET: "vps get secret ssr-sign-in",
            SESSIONS_KEY: "vps get secret ssr-sign-in",
        }
        lacking = [command for command, one in secrets.items() if "vps-auth" in has and not vm.exists(f"--namespace {one}")]
        if lacking:
            step("Make the keys of the accounts, if OpenBao runs")
        made = bool(lacking) and make_first(vm, lacking)

        step("Give the images and the files to the cluster")
        load(vm, missing)
        revision = commit(vm, tree)
        stop_waiting(vm)

    if "step-ca" in has and not (
        vm.exists("--namespace step-ca get secret step-ca-provisioner")
        and vm.exists("--namespace flux-system get configmap step-ca-settings")
    ):
        step("Make the keys of step-ca")
        make_step_ca(vm)
    if "openbao" in has and not vm.exists("--namespace openbao get secret openbao-seal"):
        step("Make the key of OpenBao")
        set_aside(KEYS / "openbao" / "development")
        make_openbao(vm)
    if lacking and not made:
        step("Make the keys of the accounts, once OpenBao runs")
        make_accounts(vm, lacking)

    step("Wait until everything is ready")
    wait(vm, revision)
    if GRAFANA_SECRET in lacking and vm.exists("--namespace monitoring get externalsecret grafana-accounts"):
        step("Start Grafana again, with its secret")
        restart_grafana(vm)
    if "openbao" in has and not (KEYS / "openbao" / "development" / "recovery.key").exists():
        step("Make the recovery key of OpenBao")
        make_openbao(vm)

    step("Check what runs")
    check_images(vm, services)
    remove_images(vm, [service.image for service in services])
    show_addresses(vm)


def clean(vm):
    """Removes what deploy put in the VM, but for the images, which may still run."""
    script = f"""
{STOP_BUILDER}
systemctl disable --quiet --now {SERVER}.service 2> /dev/null || true
rm -f /etc/systemd/system/{SERVER}.service
systemctl daemon-reload
[ ! -d {WORK}/gpg ] || GNUPGHOME={WORK}/gpg gpgconf --kill all
awk '$2 ~ "^{WORK}/" {{print $2}}' /proc/mounts | sort -r | xargs -r umount
rm -rf {WORK}
"""
    vm.root(script, what="removing what deploy made")


def reset(vm, options, step):
    inventory = (ROOT / "inventories/development/group_vars/all/flux.yml").read_text()
    repository, branch = (re.search(rf"^{name}: (\S+)$", inventory, re.MULTILINE)[1] for name in ("flux_repository", "flux_branch"))
    step(f"Read {branch} of {repository}")
    # As Flux does, without a key of this computer. No branch changes here.
    git = ["env", "GIT_CONFIG_GLOBAL=/dev/null", "GIT_TERMINAL_PROMPT=0", "git"]
    revision = output(*git, "ls-remote", "--exit-code", repository, f"refs/heads/{branch}").split()[0]
    output(*git, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", repository, revision)
    with tempfile.TemporaryDirectory(prefix="goabonga-vps-") as directory:
        export(Source(revision, local=False), Path(directory))
        step("Start the VM")
        start_vm()
        step("Run the playbook")
        play(vm, Path(directory), {})
    step("Remove what deploy made")
    clean(vm)
    stop_waiting(vm)
    step("Wait until everything is ready")
    wait(vm, revision)
    remove_images(vm)
    show_addresses(vm)


def pages(vm, options, step):
    """The gateway does not change: the VM calls it, as its own programs may."""
    if vm.try_root("true").returncode:
        raise Failure("the VM does not answer: scripts/dev-vm.sh up")
    names = list_names(vm)["vpn"]
    address = vpn_gateway(vm)
    if not names or not address:
        raise Failure("the VPN has no page: scripts/dev-vm.sh deploy")
    call = f"curl -sk --output /dev/null --max-time 10 --resolve {names[0]}:443:{address} https://{names[0]}/"
    vm.root(call, what=f"calling https://{names[0]}")
    print("\n".join(["To open:", *(f"  https://{name}" for name in names)]))
    print(f"This computer finds them once /etc/hosts has this line:\n  {LOCAL} {' '.join(names)}")
    print(f"The browser trusts them with the root of this environment, {KEYS}/step-ca/development/root.crt, or asks to accept them.")
    if options.password:
        shown = "--namespace monitoring exec deployment/grafana --container=grafana -- cat /run/secrets/grafana/admin-password"
        print(f"The user admin of Grafana has the password {vm.kubectl(shown)}")
    print("They stay open until Ctrl+C. sudo is only for the port 443.", flush=True)
    tunnel = ["-F", "none", "-N", "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=15", "-L", f"{LOCAL}:443:{address}:443"]
    program, *others = vm.ssh
    # It takes the place of this program: nothing is left once it stops.
    os.execvp("sudo", ["sudo", program, *tunnel, *others])  # noqa: S606, S607


def parse(arguments):
    parser = argparse.ArgumentParser(
        prog="scripts/dev-vm.sh", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    actions = parser.add_subparsers(dest="action", required=True)
    action = actions.add_parser("deploy", help="run the code of this computer in the VM")
    action.add_argument(
        "--branch",
        metavar="NAME",
        help="a branch, a tag or a commit, instead of the working tree. Its playbook runs on this computer, "
        "with your rights: read the code of somebody else, or of a fork, before",
    )
    action.add_argument("--build", metavar="SERVICE,...", help='the services to build, or "all", instead of the changed ones')
    action.set_defaults(run=deploy)
    action = actions.add_parser("reset", help="follow main on GitHub again, and remove what deploy made")
    action.set_defaults(run=reset)
    action = actions.add_parser("pages", help="open the pages of the VPN from this computer, until Ctrl+C")
    action.add_argument("--password", action="store_true", help='print the password of the user "admin" of Grafana too')
    action.set_defaults(run=pages)
    return parser.parse_args(arguments)


def main():
    options = parse(sys.argv[1:])
    step = Steps()
    try:
        address, key = os.environ.get("DEV_VM_ADDRESS"), os.environ.get("DEV_VM_KEY")
        if not address or not key:
            raise Failure("call it with scripts/dev-vm.sh")
        if not shutil.which("uv") or not (ROOT / ".venv").is_dir():
            raise Failure("Ansible is not installed: uv sync")
        options.run(Machine(address, key), options, step)
    except Failure as failure:
        where = f"{step.titles[-1]}: " if step.titles else ""
        sys.exit(f"\ndev-vm.sh: {where}{failure}")
    except KeyboardInterrupt:
        sys.exit("\ndev-vm.sh: stopped. Run it again to go on.")
    print(f"\n{step.summary()}")


if __name__ == "__main__":
    main()
