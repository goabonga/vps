# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the backup of PostgreSQL: a lost database comes back from the storage."""

import base64
import hashlib
import re
import time

import pytest
from served import eventually
from storage import KUBECTL, ROOT, ROOT_ACCESS, SETTINGS, Storage, only_on_a_runner

# Has the network of a copy.
CLIENT = """
apiVersion: v1
kind: Pod
metadata: {name: outgoing, namespace: postgresql, labels: {app.kubernetes.io/name: postgresql-backup}}
spec:
  terminationGracePeriodSeconds: 0
  automountServiceAccountToken: false
  dnsConfig: {options: [{name: ndots, value: "1"}]}
  securityContext: {runAsNonRoot: true, runAsUser: 26, seccompProfile: {type: RuntimeDefault}}
  containers:
    - name: outgoing
      image: docker.io/library/busybox:1.37.0
      command: [sleep, infinity]
      securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
"""


@pytest.fixture(scope="module")
def storage(target, cluster, shell, run_components, tmp_path_factory, pytestconfig):
    only_on_a_runner(target)
    storage = Storage(cluster, shell, tmp_path_factory.mktemp("backup"), pytestconfig.pluginmanager.get_plugin("terminalreporter"))
    storage.start()
    assert storage.script("openbao.py", "init", "development", "--directory", storage.directory / "openbao").returncode == 0
    # Everything is ready without any access to a storage: a missing one stops nothing else.
    with run_components("postgresql-backup", settings={"postgresql-backup": SETTINGS}, seconds=900):
        assert eventually(cluster.postgresql_upgraded, 600), cluster.kubectl("-n postgresql describe pods,clusters")
        assert cluster.host.run(f"{KUBECTL} -n postgresql get secret backup-storage").rc != 0
        storage.reach("postgresql")
        yield storage


@pytest.fixture(scope="module")
def sql(storage):
    """Runs SQL as the superuser, from inside of the pod."""

    def run(command, database="vps"):
        # Once its pod is gone, the operator may give it another name.
        pod = storage.cluster.kubectl("-n postgresql get pod -l cnpg.io/cluster=postgresql,cnpg.io/podRole=instance -o name")
        psql = f"psql --no-psqlrc --tuples-only --no-align --set=ON_ERROR_STOP=1 --dbname={database}"
        return storage.host.run(f"{KUBECTL} -n postgresql exec -i {pod} -c postgres -- {psql} <<'SQL'\n{command}\nSQL")

    return run


@pytest.fixture(scope="module")
def copied(storage, sql):
    """A table of the application, and its copy."""
    storage.give_access("postgresql")
    written = sql(
        "set role vps; create table kept (id int generated always as identity primary key, value text unique);"
        "insert into kept (value) values ('a value that nobody else reads'), ('second');"
    )
    assert written.rc == 0, written.stderr
    # Another program has its own database.
    person = "set role auth; create table person (name text primary key); insert into person values ('somebody of the accounts')"
    written = sql(person, "auth")
    assert written.rc == 0, written.stderr
    storage.copy("postgresql")
    return storage.names("postgresql")[-1]


def test_the_copy_has_the_programs_of_the_database():
    """An older pg_dump refuses to read a newer server."""
    components = ROOT / "kubernetes" / "components"
    server = re.search(r"imageName: (\S+)", (components / "postgresql" / "cluster.yaml").read_text())[1]
    assert f"image: {server}\n" in (components / "postgresql-backup" / "job.yaml").read_text()


def test_an_access_that_may_do_more_is_refused(storage):
    run = storage.backup("init", content=storage.output(postgresql=ROOT_ACCESS))
    assert run.returncode == 1
    assert "may read a copy" in run.stderr
    assert "root" not in run.stderr


def test_what_leaves_the_server_is_encrypted(storage, copied):
    path = f"test-recent/postgresql/{copied}.dump.cms"
    content = storage.call("GET", path, "--output", str(storage.directory / "copy"))
    assert content == ""
    sent = (storage.directory / "copy").read_bytes()
    assert len(sent) > 1000
    # The start of a file of pg_dump, and what the table holds.
    assert b"PGDMP" not in sent
    assert b"nobody else reads" not in sent


def test_a_copy_only_reaches_the_storage(storage):
    storage.apply(CLIENT)
    storage.cluster.kubectl("-n postgresql wait pod/outgoing --for=condition=Ready --timeout=120s")

    def reaches(host, port=443):
        return storage.host.run(f"{KUBECTL} -n postgresql exec outgoing -- nc -z -w 5 {host} {port}").rc == 0

    assert eventually(lambda: reaches("s3.gra.io.cloud.ovh.net"), 30)
    assert not reaches("s3.gra.io.cloud.ovh.net", 80)
    assert not reaches("github.com")
    assert not reaches("1.1.1.1")
    storage.cluster.kubectl("-n postgresql delete pod outgoing")


def test_the_role_of_the_copy_only_reads(sql, copied):
    assert sql("set role backup; select count(*) from kept").stdout.split()[-1] == "2"
    refused = sql("set role backup; insert into kept (value) values ('third')")
    assert refused.rc != 0
    assert "permission denied" in refused.stderr


def test_a_dry_run_changes_nothing(storage, sql, copied):
    run = storage.backup("restore", "postgresql", "--dry-run")
    assert run.returncode == 0, run.stderr
    assert copied in run.stdout
    assert sql("select count(*) from pg_database where datname like 'vps_%'").stdout.strip() == "0"


def test_a_copy_goes_next_to_the_live_database(storage, sql, copied):
    assert sql("insert into kept (value) values ('after the copy')").rc == 0
    run = storage.backup("restore", "postgresql", "--name", copied)
    assert run.returncode == 0, run.stderr
    assert sql("select count(*) from kept", "vps_restored").stdout.strip() == "2"
    assert sql("select count(*) from kept").stdout.strip() == "3"
    # A second one does not write over the first.
    run = storage.backup("restore", "postgresql")
    assert run.returncode == 1
    assert "exists already" in run.stderr


def test_a_restored_database_takes_the_place_of_the_live_one(storage, sql, copied):
    run = storage.backup("swap")
    assert run.returncode == 0, run.stderr
    assert sql("select count(*) from kept").stdout.strip() == "2"
    # As the application: it owns its tables again, with their sequences and constraints.
    assert sql("set role vps; insert into kept (value) values ('third'); alter table kept add column more int").rc == 0
    assert sql("insert into kept (value) values ('second')").rc != 0
    acl = "select array(select unnest(datacl)::text order by 1)::text from pg_database where datname like 'vps%'"
    # Who may connect did not change.
    assert len(set(sql(acl).stdout.split())) == 1
    encoding = "select datcollate, datlocale, datlocprovider, encoding, datdba from pg_database where datname like 'vps%'"
    assert len(set(sql(encoding).stdout.split())) == 1
    assert "vps_replaced_" in sql("select datname from pg_database where not datallowconn").stdout


def test_the_accounts_come_back_alone(storage, sql, copied):
    """Their copies are beside the ones of the application, and nothing of it changes."""
    assert storage.names("accounts") and copied in storage.names("accounts")
    sent = storage.directory / "accounts"
    storage.call("GET", f"test-recent/postgresql/auth/{copied}.dump.cms", "--output", str(sent))
    assert len(sent.read_bytes()) > 1000 and b"PGDMP" not in sent.read_bytes()
    before = sql("select count(*) from kept").stdout
    assert sql("insert into person values ('after the copy')", "auth").rc == 0
    run = storage.backup("restore", "accounts", "--name", copied)
    assert run.returncode == 0, run.stderr
    assert sql("select count(*) from person", "auth").stdout.strip() == "2"
    run = storage.backup("swap", "accounts")
    assert run.returncode == 0, run.stderr
    assert sql("select name from person", "auth").stdout.strip() == "somebody of the accounts"
    assert sql("set role auth; alter table person add column more int", "auth").rc == 0
    acl = "select array(select unnest(datacl)::text order by 1)::text from pg_database where datname like 'auth%'"
    assert len(set(sql(acl).stdout.split())) == 1
    encoding = "select datcollate, datlocale, datlocprovider, encoding, datdba from pg_database where datname like 'auth%'"
    assert len(set(sql(encoding).stdout.split())) == 1
    assert sql("select count(*) from kept").stdout == before
    # Who copies may still read it.
    storage.copy("postgresql")


def test_a_database_that_is_closed_does_not_stop_the_others(storage, sql, copied):
    """As a new one, until the owner opens it to the role of the copies."""
    known = storage.names("postgresql"), storage.names("accounts")
    assert sql("revoke connect on database auth from backup").rc == 0
    job = storage.start_copy("postgresql")
    failed = f"{KUBECTL} -n postgresql wait job/{job} --for=condition=Failed --timeout=240s"
    assert storage.host.run(failed).rc == 0
    assert len(storage.names("postgresql")) > len(known[0])
    assert storage.names("accounts") == known[1]
    # Nor does a deployment go on with the copy of the other one.
    run = storage.script("copy-database.py")
    assert run.returncode == 1
    assert "Nothing was deployed" in run.stderr
    run = storage.backup("open")
    assert run.returncode == 0, run.stderr
    storage.copy("postgresql")
    assert len(storage.names("accounts")) == len(known[1]) + 1


def test_a_migration_does_not_wait_for_a_copy(storage, sql, copied):
    """The migrations give up after 5 seconds, which makes a release fail."""
    made = sql(
        "set role vps; create table large as select n, now() + n * interval '1.234 second' as at, random() as x, md5(n::text) as text"
        " from generate_series(1, 8000000) n"
    )
    assert made.rc == 0, made.stderr
    job = storage.start_copy("postgresql")
    reading = "select count(*) from pg_stat_activity where application_name = 'pg_dump' and query like 'COPY%large%'"
    assert eventually(lambda: sql(reading).stdout.strip() == "1", 60)
    altered = sql("set role vps; set lock_timeout = '5s'; alter table large add column added int")
    assert altered.rc == 0, altered.stderr
    begin = time.monotonic()
    said = storage.end_copy("postgresql", job)
    storage.measure("copy that gave way", time.monotonic() - begin)
    assert "attempt 1 failed" in storage.host.run(f"{KUBECTL} -n postgresql logs job/{job} -c dump 2>&1").stdout, said
    storage.copy("postgresql")
    begin = time.monotonic()
    assert storage.backup("restore", "postgresql", "--database", "large_restored").returncode == 0
    storage.measure("restoration of the large database", time.monotonic() - begin)
    assert sql("select count(*) from large where added is null", "large_restored").stdout.strip() == "8000000"
    assert sql("drop table large").rc == 0
    assert sql("drop database large_restored", "postgres").rc == 0


def test_a_migration_gets_a_copy_that_is_kept(storage, copied):
    """What the pipeline runs before it deploys a migration."""
    run = storage.script("copy-database.py")
    assert run.returncode == 0, run.stderr
    name = re.search(r"The copy (\S+) is in the storage", run.stdout)[1]
    for what, place in (("postgresql", "postgresql"), ("accounts", "postgresql/auth")):
        assert name in storage.names(what)
        assert storage.call("GET", f"test-daily/{place}/{name}.dump.cms", "--output", str(storage.directory / "kept")) == ""
    run = storage.backup("restore", "postgresql", "--name", name, "--dry-run")
    assert run.returncode == 0, run.stderr


def test_a_lost_database_comes_back(storage, sql, copied):
    kept = sql("select id, value from kept order by id").stdout
    assert "nobody else reads" in kept
    storage.copy("postgresql")
    storage.cluster.kubectl("-n postgresql delete cluster postgresql --timeout=120s")
    assert eventually(lambda: storage.cluster.get("-n postgresql pvc") == [], 120)
    begin = time.monotonic()
    storage.reconcile("postgresql")

    def runs():
        found = storage.cluster.get("-n postgresql clusters.postgresql.cnpg.io")
        conditions = found[0].get("status", {}).get("conditions", []) if found else []
        return any(c["type"] == "Ready" and c["status"] == "True" for c in conditions)

    assert eventually(runs, 420)
    storage.measure("new empty database", time.monotonic() - begin)
    assert sql("select count(*) from pg_tables where tablename = 'kept'").stdout.strip() == "0"
    run = storage.backup("restore", "postgresql", "--replace")
    assert run.returncode == 0, run.stderr
    storage.measure("lost volume of PostgreSQL, until the data is back", time.monotonic() - begin)
    assert sql("select id, value from kept order by id").stdout == kept
    # The operator makes the database of the accounts again, empty.
    assert eventually(lambda: sql("select 1", "auth").rc == 0, 180)
    run = storage.backup("restore", "accounts", "--replace")
    assert run.returncode == 0, run.stderr
    assert "somebody of the accounts" in sql("select name from person", "auth").stdout
    # The next copy works without any other step.
    assert "copied bytes=" in storage.copy("postgresql")


def test_a_thief_cannot_remove_a_copy(storage, copied):
    """With the access of the server, somebody can only add another version under a name."""
    path = f"test-recent/postgresql/{copied}.dump.cms"
    digest = base64.b64encode(hashlib.md5(b"junk", usedforsecurity=False).digest()).decode()
    storage.call("PUT", path, "--data-raw", "junk", "--header", f"Content-MD5: {digest}", access=storage.accesses["postgresql"])
    assert storage.call("GET", path) == "junk"
    run = storage.backup("restore", "postgresql", "--name", copied, "--dry-run")
    assert run.returncode == 0, run.stderr
