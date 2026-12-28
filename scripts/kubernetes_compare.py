# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Compares what a cluster gets before and after an update, for scripts/kubernetes-updates.py.

It gives three texts: what to look at first, the objects that change, and the known
vulnerabilities of the images. The charts and the images are downloaded and read, never run.
The texts hold words of other projects: who shows them must take them as such.
"""

import difflib
import json
import re
import subprocess
import tempfile
from pathlib import Path

import deployed_objects
import registry as registries
import yaml
from registry import Tag

IMAGE = re.compile(
    r"(?<![\w./-])(?P<name>(?:[a-z0-9-]+\.)+[a-z]+(?::\d+)?/[a-z0-9._/-]+)"
    r"(?::(?P<tag>[\w][\w.-]*))?(?:@(?P<digest>sha256:[0-9a-f]{64}))?(?![\w/])"
)
QUOTED = re.compile(r'"([^"\s]+)"')
RIGHTS = ("Role", "ClusterRole", "RoleBinding", "ClusterRoleBinding")
WEBHOOKS = ("MutatingWebhookConfiguration", "ValidatingWebhookConfiguration", "MutatingAdmissionPolicy")
# A chart writes its version on everything: it says nothing of what changes.
NOISE = re.compile(r"helm\.sh/chart|app\.kubernetes\.io/version|app\.kubernetes\.io/managed-by|^checksum/")
SHOWN = 40


def strings(item):
    if isinstance(item, dict):
        for value in item.values():
            yield from strings(value)
    elif isinstance(item, list):
        for value in item:
            yield from strings(value)
    elif isinstance(item, str):
        yield item


def containers(item):
    """The containers of an object, whatever creates its pod."""
    if isinstance(item, dict):
        for key in ("containers", "initContainers", "ephemeralContainers"):
            yield from (one for one in item.get(key) or [] if isinstance(one, dict) and "image" in one)
        for value in item.values():
            yield from containers(value)
    elif isinstance(item, list):
        for value in item:
            yield from containers(value)


def images(objects):
    """The images: (name, tag, digest). Also the ones that a program receives as an argument."""
    found = set()
    for item in objects:
        if item["kind"] == "CustomResourceDefinition":
            continue
        for container in containers(item):
            match = IMAGE.fullmatch(container["image"])
            found.add((match["name"], match["tag"], match["digest"]) if match else (container["image"], None, None))
            for text in [*(container.get("args") or []), *(one.get("value") or "" for one in container.get("env") or [])]:
                for match in IMAGE.finditer(str(text)):
                    if match["digest"] or Tag.parse(match["tag"] or ""):
                        found.add((match["name"], match["tag"], match["digest"]))
        # The image of a database, which its operator starts.
        for text in strings(item.get("spec")) if item["kind"] == "Cluster" else ():
            match = IMAGE.fullmatch(text)
            if match and match["digest"]:
                found.add((match["name"], match["tag"], match["digest"]))
        # The images that a program starts by itself, in its configuration.
        for text in (item.get("data") or {}).values() if item["kind"] == "ConfigMap" else ():
            for quoted in QUOTED.findall(text):
                match = IMAGE.fullmatch(quoted)
                if match and (match["digest"] or Tag.parse(match["tag"] or "")):
                    found.add((match["name"], match["tag"], match["digest"]))
    return found


def key(item):
    group = item["apiVersion"].rpartition("/")[0]
    metadata = item["metadata"]
    kind = f"{item['kind']}.{group}" if group else item["kind"]
    return "/".join(filter(None, (kind, metadata.get("namespace"), metadata["name"])))


def by_key(objects):
    return {key(item): item for item in objects}


def quiet(item):
    """An object without what changes at each version of its chart."""
    if isinstance(item, dict):
        return {name: quiet(value) for name, value in item.items() if not NOISE.search(str(name))}
    if isinstance(item, list):
        return [quiet(value) for value in item]
    return item


def rules(item):
    """What an object allows: (verb, group, resource, the only name or nothing)."""
    if "Binding" in item["kind"]:
        subjects = item.get("subjects") or []
        role = item["roleRef"]["name"]
        return {("has the role", one["kind"], f"{one.get('namespace', '')}/{one['name']}", role) for one in subjects}
    found = set()
    for rule in item.get("rules") or []:
        where = [(group or "core", one) for group in rule.get("apiGroups") or [] for one in rule.get("resources") or []]
        where += [("address", one) for one in rule.get("nonResourceURLs") or []]
        names = rule.get("resourceNames") or [""]
        found |= {(verb, *one, name) for verb in rule["verbs"] for one in where for name in names}
    return found


def said(found):
    """Rights in a few lines: the resources with the same verbs together."""
    verbs = {}
    for verb, *where in found:
        verbs.setdefault(tuple(where), set()).add(verb)
    together = {}
    for (group, resource, only), allowed in verbs.items():
        together.setdefault((group, ", ".join(sorted(allowed)), only), []).append(resource)
    for (group, allowed, only), resources in sorted(together.items()):
        yield f"{allowed}: {group}/{{{', '.join(sorted(resources))}}}{f' only {only}' if only else ''}"


def powers(item):
    """What the pods of an object may do that a pod usually may not."""
    found = set()

    def look(value, pod=None):
        if isinstance(value, list):
            for one in value:
                look(one, pod)
        if not isinstance(value, dict):
            return
        if "containers" in value:
            pod = value.get("securityContext") or {}
            found.update(name for name in ("hostNetwork", "hostPID", "hostIPC") if value.get(name))
            for volume in value.get("volumes") or []:
                if "hostPath" in volume:
                    found.add(f"reads {volume['hostPath']['path']} of the server")
            for container in containers(value):
                own = container.get("securityContext") or {}
                name = container["name"]
                if own.get("privileged"):
                    found.add(f"{name}: privileged")
                if own.get("allowPrivilegeEscalation") is not False:
                    found.add(f"{name}: may get more privileges")
                if not own.get("runAsNonRoot", pod.get("runAsNonRoot")):
                    found.add(f"{name}: may run as root")
                if own.get("runAsUser", pod.get("runAsUser")) == 0:
                    found.add(f"{name}: runs as root")
                if not own.get("readOnlyRootFilesystem"):
                    found.add(f"{name}: writes in its image")
                added = (own.get("capabilities") or {}).get("add") or []
                found.update(f"{name}: capability {one}" for one in added)
                ports = container.get("ports") or []
                found.update(f"{name}: port {one['hostPort']} of the server" for one in ports if one.get("hostPort"))
            return
        for one in value.values():
            look(one, pod)

    if item["kind"] != "CustomResourceDefinition":
        look(item)
    return found


def served(item):
    return {one["name"] for one in item["spec"]["versions"] if one.get("served")}


def stored(item):
    return next(one["name"] for one in item["spec"]["versions"] if one.get("storage"))


def missing_values(ours, old, new, path=""):
    """The values that we set, which the old chart knew and the new one does not."""
    found = []
    for name, value in ours.items() if isinstance(ours, dict) else ():
        if not isinstance(old, dict) or name not in old:
            continue
        where = f"{path}.{name}".lstrip(".")
        if not isinstance(new, dict) or name not in new:
            found.append(where)
        elif isinstance(old[name], dict) and old[name]:
            found += missing_values(value, old[name], new[name], where)
    return found


def attention(before, after):
    """What to look at first: [(title, lines)]."""
    old, new = by_key(before), by_key(after)
    found = {}

    def say(title, line):
        found.setdefault(title, []).append(line)

    empty = {"kind": "", "spec": {}}
    for name in sorted(old.keys() | new.keys()):
        was, is_ = old.get(name, empty), new.get(name, empty)
        kind = was["kind"] or is_["kind"]
        if kind in RIGHTS:
            gone, came = (rules(one) if one["kind"] else set() for one in (was, is_))
            for line in said(came - gone):
                say("New rights", f"{name}: {line}")
            for line in said(gone - came):
                say("Rights that go away", f"{name}: {line}")
        elif kind == "CustomResourceDefinition":
            if not is_["kind"]:
                say("Definitions that go away, with their objects", name)
            elif was["kind"]:
                for version in sorted(served(was) - served(is_)):
                    say("Versions of a definition that are not served anymore", f"{name}: {version}")
                if stored(was) != stored(is_):
                    say("Going back may be impossible", f"{name} is stored as {stored(is_)}, no more as {stored(was)}")
            else:
                say("New definitions", name)
        elif kind in WEBHOOKS and was != is_:
            if quiet(was) != quiet(is_):
                say("What checks or changes the other objects", f"{name} {verb(was, is_)}")
        elif "NetworkPolicy" in kind and quiet(was) != quiet(is_):
            say("Network policies", f"{name} {verb(was, is_)}")
        for line in sorted(powers(is_) - powers(was)):
            say("New powers of the containers", f"{name}: {line}")
        if kind == "PersistentVolumeClaim" or (kind == "StatefulSet" and was["kind"] and is_["kind"]):
            fixed = [json.dumps(one["spec"].get("volumeClaimTemplates") or one["spec"], sort_keys=True) for one in (was, is_)]
            if kind == "StatefulSet" and fixed[0] != fixed[1] and "volumeClaimTemplates" in was["spec"]:
                say("Refused by a cluster that has the old one", f"{name} changes its volumes")
    places = [{image[0] for image in images(one)} for one in (before, after)]
    for image in sorted(places[1] - places[0]):
        say("New images", image)
    # What goes away matters less than what comes, unless objects go with it.
    return sorted(found.items(), key=lambda one: one[0] == "Rights that go away")


def verb(was, is_):
    return "is new" if not was["kind"] else "goes away" if not is_["kind"] else "changes"


def unserved(before, after, used):
    """The objects of the repository written in a version that a definition no longer serves."""
    old = {(one["spec"]["group"], one["spec"]["names"]["kind"]): served(one) for one in definitions(before)}
    new = {(one["spec"]["group"], one["spec"]["names"]["kind"]): served(one) for one in definitions(after)}
    found = []
    for item in used:
        group, _, version = item["apiVersion"].rpartition("/")
        name = (group, item["kind"])
        if version in old.get(name, ()) and version not in new.get(name, ()):
            found.append(f"{key(item)} is written in {item['apiVersion']}")
    return found


def definitions(objects):
    return [one for one in objects if one["kind"] == "CustomResourceDefinition"]


def difference(before, after):
    """The names of the objects that change, then how."""
    old, new = by_key(before), by_key(after)
    came, gone = sorted(new.keys() - old.keys()), sorted(old.keys() - new.keys())
    changed, silent = [], 0
    for name in sorted(old.keys() & new.keys()):
        if old[name] != new[name]:
            if quiet(old[name]) == quiet(new[name]):
                silent += 1
            else:
                changed.append(name)
    lines = [f"{len(came)} new, {len(gone)} removed, {len(changed)} changed, {silent} with only another label"]
    lines += [f"+ {name}" for name in came] + [f"- {name}" for name in gone] + [f"~ {name}" for name in changed]
    # A definition is long, and mostly documentation: last.
    for name in sorted(changed, key=lambda one: one.startswith("CustomResourceDefinition")):
        texts = [yaml.dump(quiet(one[name]), Dumper=yaml.CSafeDumper, width=200).splitlines() for one in (old, new)]
        diff = list(difflib.unified_diff(*texts, lineterm="", n=1))[2:]
        lines += ["", f"=== {name}", *diff[:120], *([f"... {len(diff) - 120} more lines"] if len(diff) > 120 else [])]
    return "\n".join(lines)


def scan(image):
    """The report of Trivy on an image, that it downloads and does not run."""
    name, tag, digest = image
    command = ["trivy", "image", "--quiet", "--scanners=vuln", "--severity=HIGH,CRITICAL", "--format=json"]
    # The digest when it is known: a tag may move.
    reference = f"{name}@{digest}" if digest else f"{name}:{tag}"
    done = subprocess.run([*command, "--platform=linux/amd64", reference], check=False, capture_output=True, text=True)
    if done.returncode:
        raise deployed_objects.NotUnderstood(f"trivy failed on {reference}: {done.stderr.strip()[-500:]}")
    return json.loads(done.stdout)


def vulnerabilities(before, after, scan=scan):
    """What the new images correct and add, one image after the other."""
    old, new = images(before), images(after)
    lines = []
    for image in sorted(new - old, key=str):
        previous = [one for one in old - new if one[0] == image[0]]
        found = registries.compare(scan(previous[0]) if previous else {}, scan(image))
        lines.append(f"{image[0]} {previous[0][1] if previous else 'new'} -> {image[1]}")
        for title, items in (("corrected", found["corrected"]), ("added", found["added"]), ("left", found["left"])):
            # One line for the packages that share a vulnerability: they often have one source.
            together = {}
            for item in items:
                together.setdefault((item["severity"], item["id"], item["version"], item["fixed"]), []).append(item["package"])
            lines.append(f"  {len({item['id'] for item in items})} {title}")
            for (severity, name, version, fixed), packages in list(together.items())[:SHOWN]:
                fixed = f", corrected in {fixed}" if fixed else ""
                lines.append(f"    {severity:<8} {name} {', '.join(packages)} {version}{fixed}")
            if len(together) > SHOWN:
                lines.append(f"    and {len(together) - SHOWN} more")
    return "\n".join(lines) or "No image changes."


def lost_values(old_root, new_root, downloads, environment):
    """The values of our releases that the new charts do not know anymore."""
    found = []
    trees = []
    for root in (old_root, new_root):
        objects = [
            item
            for _, content in deployed_objects.script("kubernetes-render").render(root, environment)
            for item in deployed_objects.objects_of(content)
        ]
        trees.append({(item["kind"], item["metadata"]["name"]): item for item in objects})
    for (kind, name), release in trees[1].items():
        if kind != "HelmRelease":
            continue
        source = ("OCIRepository", release["spec"]["chartRef"]["name"])
        if trees[0].get(source) == trees[1][source] or source not in trees[0]:
            continue
        defaults = []
        for tree in trees:
            chart = str(downloads.get(tree[source]))
            defaults.append(yaml.safe_load(deployed_objects.run("helm", "show", "values", chart)) or {})
        found += [f"{name}: {one}" for one in missing_values(release["spec"].get("values", {}), *defaults)]
    return found


def extract(root, commit, directory):
    """The files of a commit, without its history."""
    Path(directory).mkdir()
    wanted = ["git", "-C", str(root), "archive", commit, "kubernetes", "roles/k3s"]
    archive = subprocess.run(wanted, stdout=subprocess.PIPE, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(directory)], input=archive, check=True)
    return Path(directory)


def compare(root, old, new, environment, components, registry):
    """The tests that a comparison of two commits gives: (name, passed, text)."""
    with tempfile.TemporaryDirectory() as directory:
        roots = [extract(root, commit, Path(directory) / name) for commit, name in ((old, "old"), (new, "new"))]
        (Path(directory) / "downloads").mkdir()
        downloads = deployed_objects.Downloads(Path(directory) / "downloads", registry)
        try:
            trees = [deployed_objects.deployed(one, environment, downloads, components) for one in roots]
            before, after = ([item for items in tree.values() for item in items] for tree in trees)
            used = [
                item
                for _, content in deployed_objects.script("kubernetes-render").render(roots[1], environment)
                for item in deployed_objects.objects_of(content)
            ]
            lost = lost_values(*roots, downloads, environment)
        except (deployed_objects.NotUnderstood, registries.Unreachable) as error:
            yield "objects", False, f"The new objects cannot be made: {error}"
            yield "attention", False, "Not known."
            yield "vulnerabilities", False, "Not known."
            return
        yield "objects", True, difference(before, after)
        refused = unserved(before, after, used)
        sections = [
            ("Not accepted anymore by the new definitions", refused),
            ("Values of ours that the new chart does not know", lost),
            *attention(before, after),
        ]
        lines = []
        for title, items in sections:
            if items:
                lines += [title, *(f"  {item}" for item in items[:SHOWN])]
                lines += [f"  and {len(items) - SHOWN} more"] if len(items) > SHOWN else []
        yield "attention", not refused, "\n".join(lines) or "Nothing: no new right, power, image, nor definition."
        try:
            yield "vulnerabilities", True, vulnerabilities(before, after)
        except deployed_objects.NotUnderstood as error:
            yield "vulnerabilities", False, str(error)
