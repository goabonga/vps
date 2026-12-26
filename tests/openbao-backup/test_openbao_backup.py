# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the backup of OpenBao: its secrets come back in a new one, with the key of the owner."""

import base64
import time

import pytest
from served import eventually
from storage import KUBECTL, SETTINGS, Storage, only_on_a_runner

VALUE = "a value that OpenBao encrypts"
# A secret of the same application, that External Secrets copies.
WANTED = """
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata: {name: kept, namespace: openbao}
spec:
  refreshInterval: 1h
  secretStoreRef: {kind: SecretStore, name: backup}
  target: {name: kept}
  data: [{secretKey: value, remoteRef: {key: openbao/backup/kept, property: value}}]
"""


class Openbao(Storage):
    def keys(self):
        return self.script("openbao.py", "init", "development", "--directory", self.directory / "openbao")

    def admin(self, command):
        login = "export BAO_TOKEN=$(bao login -method=cert -token-only name=admin)"
        return self.host.run(f"{KUBECTL} -n openbao exec openbao-0 -c configure -- sh -ec '{login}; {command}'")

    def read(self):
        """The secret, read again in OpenBao."""
        self.cluster.kubectl("-n openbao delete secret kept --ignore-not-found")
        self.synchronize("openbao", "kept")
        assert eventually(lambda: self.host.run(f"{KUBECTL} -n openbao get secret kept").rc == 0, 60)
        return base64.b64decode(self.cluster.kubectl("-n openbao get secret kept -o jsonpath={.data.value}")).decode()


@pytest.fixture(scope="module")
def openbao(target, cluster, shell, run_components, tmp_path_factory, pytestconfig):
    only_on_a_runner(target)
    openbao = Openbao(cluster, shell, tmp_path_factory.mktemp("backup"), pytestconfig.pluginmanager.get_plugin("terminalreporter"))
    openbao.start()
    assert openbao.keys().returncode == 0
    # Everything is ready without any access to a storage: a missing one stops nothing else.
    with run_components("openbao-backup", settings={"openbao-backup": SETTINGS}, seconds=900):
        assert cluster.host.run(f"{KUBECTL} -n openbao get secret backup-storage").rc != 0
        assert openbao.keys().returncode == 0
        openbao.reach("openbao")
        yield openbao


@pytest.fixture(scope="module")
def copied(openbao):
    """A secret, and the copy that holds it."""
    openbao.give_access("openbao")
    assert openbao.script("openbao.py", "put", "openbao/backup", "kept", content=VALUE).returncode == 0
    openbao.apply(WANTED)
    assert openbao.read() == VALUE
    openbao.copy("openbao")
    return openbao.names("openbao")[-1]


def test_a_copy_does_not_show_the_secrets(openbao, copied):
    openbao.call("GET", f"test-recent/openbao/{copied}.snap", "--output", str(openbao.directory / "copy.tar.gz"))
    state = openbao.host.check_output(f"tar -xzOf {openbao.directory}/copy.tar.gz state.bin | base64 -w 0")
    assert len(state) > 1000
    assert VALUE.encode() not in base64.b64decode(state)


def test_the_role_of_the_copy_only_takes_snapshots(openbao, copied):
    capabilities = "bao read -field=policy sys/policies/acl/snapshot"
    assert openbao.admin(capabilities).stdout.count("path ") == 1
    # The certificate of the copy, asking for another role.
    said = openbao.admin("bao read -field=allowed_dns_sans auth/cert/certs/snapshot")
    assert "backup.openbao.svc" in said.stdout


def test_a_restoration_must_be_asked_for(openbao, copied):
    assert openbao.backup("restore", "openbao").returncode == 2
    run = openbao.backup("restore", "openbao", "--dry-run")
    assert run.returncode == 0, run.stderr


def test_a_lost_openbao_comes_back(openbao, copied):
    """With its volume and its Secret, as on a new server: only the files of the owner are left."""
    openbao.cluster.kubectl("-n openbao delete statefulset openbao --timeout=120s")
    openbao.cluster.kubectl("-n openbao delete pvc data-openbao-0 --timeout=120s")
    openbao.cluster.kubectl("-n openbao delete secret openbao-seal")
    begin = time.monotonic()
    openbao.reconcile("openbao")
    assert openbao.keys().returncode == 0
    assert eventually(lambda: openbao.host.run(f"{KUBECTL} -n openbao get statefulset openbao").rc == 0, 60)
    openbao.cluster.kubectl("-n openbao rollout status statefulset/openbao --timeout=240s")
    openbao.measure("new empty OpenBao", time.monotonic() - begin)
    assert openbao.admin("bao kv metadata get kv/openbao/backup/kept").rc != 0
    run = openbao.backup("restore", "openbao", "--replace")
    assert run.returncode == 0, run.stderr
    openbao.measure("lost volume of OpenBao, until the data is back", time.monotonic() - begin)
    assert openbao.read() == VALUE
    # Its recovery key came back with it: it is the one of the owner again.
    assert openbao.keys().returncode == 0
    # The next copy works without any other step.
    openbao.synchronize("openbao", "backup-storage")
    assert "copied bytes=" in openbao.copy("openbao")
