#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Prints the objects that the cluster of an environment gets, without a cluster.

scripts/kubernetes-render.py stops at what the repository holds: the name and the digest of a
chart. This goes on, as Flux does: it downloads the charts and the files of the other projects,
checks them against their digest, and makes their objects with the settings of the repository.

What it downloads is not run, but Helm and Kustomize read it: use it in a job without secrets.
It needs git, helm and kubectl, and no cluster. What it does not know how to make is an error.

Usage: scripts/deployed_objects.py <env> [component...]
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path

import yaml
from registry import Registry

ROOT = Path(__file__).resolve().parent.parent
CHART = "application/vnd.cncf.helm.chart.content.v1.tar+gzip"
# What each object of Flux may say: anything else would be ignored here, and not by Flux.
KNOWN = {
    "Kustomization": {"interval", "retryInterval", "timeout", "sourceRef", "path", "prune", "wait", "patches"},
    "HelmRelease": {
        *("interval", "timeout", "chartRef", "releaseName", "targetNamespace", "storageNamespace"),
        *("values", "upgrade", "dependsOn", "postRenderers"),
    },
}


class NotUnderstood(Exception):
    """The objects would not be the ones of the cluster."""


def script(name):
    """A script whose name is not the one of a module."""
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(*command, **options):
    """The output of a program, which finds no cluster and no settings of the person."""
    environment = {**os.environ, "KUBECONFIG": "/dev/null", "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_GLOBAL": "/dev/null"}
    done = subprocess.run(command, env=environment, capture_output=True, text=True, check=False, **options)
    if done.returncode:
        raise NotUnderstood(f"{command[0]} {command[1]} failed: {done.stderr.strip()[-1500:]}")
    return done.stdout


def objects_of(text):
    return [item for item in yaml.load_all(text, Loader=yaml.CSafeLoader) if item]


class Downloads:
    """The charts and the files of the other projects, each one downloaded once."""

    def __init__(self, directory, registry=None):
        self.directory = Path(directory)
        self.registry = registry or Registry()

    def get(self, source):
        """Where the content of an OCIRepository or of a GitRepository is: a chart, or a directory."""
        spec = source["spec"]
        if source["kind"] == "OCIRepository":
            return self.pull(spec["url"].removeprefix("oci://"), spec["ref"]["digest"])
        if source["kind"] == "GitRepository":
            return self.clone(spec["url"], spec["ref"]["commit"])
        raise NotUnderstood(f"a source of kind {source['kind']}")

    def pull(self, repository, digest):
        target = self.directory / digest.removeprefix("sha256:")
        chart = target.with_suffix(".tgz")
        if chart.exists() or target.exists():
            return chart if chart.exists() else target
        layers = self.registry.manifest(repository, digest)["layers"]
        wanted = [layer for layer in layers if layer.get("mediaType") == CHART] or layers[:1]
        content = self.registry.blob(repository, wanted[0]["digest"])
        if wanted[0].get("mediaType") == CHART:
            chart.write_bytes(content)
            return chart
        with tarfile.open(fileobj=BytesIO(content)) as archive:
            archive.extractall(target, filter="data")
        return target

    def clone(self, url, commit):
        target = self.directory / commit
        if not target.exists():
            git = ("git", "-c", "protocol.allow=never", "-c", "protocol.https.allow=always", "-C", str(target))
            target.mkdir()
            run("git", "init", "--quiet", str(target))
            run(*git, "fetch", "--quiet", "--depth=1", url, commit)
            run(*git, "checkout", "--quiet", "--detach", commit)
        return target


def kustomize(directory, patches):
    """What Kustomize makes of a directory, or of all its files when it does not say which."""
    if patches or not (directory / "kustomization.yaml").exists():
        names = ["."]
        if not (directory / "kustomization.yaml").exists():
            names = sorted(str(path.relative_to(directory)) for path in directory.rglob("*.yaml"))
        with tempfile.TemporaryDirectory(dir=directory.parent) as made:
            # Next to the files: Kustomize refuses the paths that are not relative.
            wanted = [os.path.relpath(directory / name, made) for name in names]
            for index, name in enumerate(wanted):
                if (Path(made) / name).is_file():
                    copy = Path(made) / f"{index}.yaml"
                    copy.write_bytes((Path(made) / name).read_bytes())
                    wanted[index] = copy.name
            content = {"resources": wanted, "patches": patches}
            (Path(made) / "kustomization.yaml").write_text(yaml.safe_dump(content))
            return objects_of(run("kubectl", "kustomize", made))
    return objects_of(run("kubectl", "kustomize", str(directory)))


def patched(objects, renderers):
    """What the postRenderers of a HelmRelease make of its objects."""
    for renderer in renderers:
        if set(renderer) != {"kustomize"} or set(renderer["kustomize"]) != {"patches"}:
            raise NotUnderstood("a postRenderer that is not a list of patches")
        with tempfile.TemporaryDirectory() as directory:
            files = Path(directory) / "objects"
            files.mkdir()
            (files / "all.yaml").write_text(yaml.dump_all(objects, Dumper=yaml.CSafeDumper))
            objects = kustomize(files, renderer["kustomize"]["patches"])
    return objects


class Cluster:
    """What the charts ask about the cluster that they are installed in."""

    def __init__(self, root):
        version = yaml.safe_load((root / "roles/k3s/defaults/main.yml").read_text())["k3s_version"]
        self.version = version.split("+")[0]
        # What the repository itself uses is there.
        self.apis = set()
        for path in sorted((root / "kubernetes" / "components").rglob("*.yaml")):
            text = path.read_text()
            groups = re.findall(r"^apiVersion: (\S+)$", text, re.MULTILINE)
            self.apis |= set(groups)
            self.apis |= {f"{api}/{kind}" for api, kind in re.findall(r"^apiVersion: (\S+)\nkind: (\S+)$", text, re.MULTILINE)}

    def template(self, release, chart, values):
        """The objects of a chart, with its definitions and its hooks."""
        spec = release["spec"]
        name = spec.get("releaseName", release["metadata"]["name"])
        apis = [option for api in sorted(self.apis) for option in ("--api-versions", api)]
        with tempfile.TemporaryDirectory() as home:
            file = Path(home) / "values.yaml"
            file.write_text(json.dumps(values))
            command = ["helm", "template", name, str(chart), "--include-crds", "--values", str(file), *apis]
            command += ["--namespace", spec["targetNamespace"], "--kube-version", self.version]
            environment = {f"HELM_{what}_HOME": home for what in ("CACHE", "CONFIG", "DATA")}
            text = run("env", *(f"{key}={value}" for key, value in environment.items()), *command)
        return patched(objects_of(text), spec.get("postRenderers", []))


def check(item):
    unknown = set(item["spec"]) - KNOWN[item["kind"]]
    if unknown:
        raise NotUnderstood(f"{item['kind']}/{item['metadata']['name']} has {', '.join(sorted(unknown))}")


def made_by_flux(objects, downloads, cluster):
    """The objects that Flux makes from the ones of the repository, by the name of what makes them."""
    sources = {
        (item["kind"], item["metadata"]["name"]): item
        for item in objects
        if item["kind"] in ("OCIRepository", "GitRepository")
    }
    found = {}
    for item in objects:
        name = item["metadata"]["name"]
        if item["kind"] not in KNOWN:
            continue
        check(item)
        reference = item["spec"].get("sourceRef") or item["spec"].get("chartRef")
        source = sources.get((reference["kind"], reference["name"]))
        if source is None:
            raise NotUnderstood(f"{item['kind']}/{name} uses {reference['name']}, which is not in its component")
        place = downloads.get(source)
        if item["kind"] == "HelmRelease":
            found[name] = cluster.template(item, place, item["spec"].get("values", {}))
        else:
            found[name] = kustomize(place / item["spec"].get("path", "."), item["spec"].get("patches", []))
    return found


def deployed(root, environment, downloads, components=None):
    """Every object of the components of an environment, by component."""
    cluster = Cluster(root)
    found = {}
    for title, content in script("kubernetes-render").render(root, environment):
        name = title.rsplit("/", 1)[-1]
        if not title.startswith("kubernetes/components/") or (components is not None and name not in components):
            continue
        objects = objects_of(content)
        found[name] = objects + [item for made in made_by_flux(objects, downloads, cluster).values() for item in made]
    return found


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    environment, *components = sys.argv[1:]
    with tempfile.TemporaryDirectory() as directory:
        for name, objects in deployed(ROOT, environment, Downloads(directory), components or None).items():
            print(f"# {name}\n{yaml.dump_all(objects, Dumper=yaml.CSafeDumper, explicit_start=True)}", end="")


if __name__ == "__main__":
    main()
