# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Writes what a check would change, as JSON that two runs can compare.

One entry for each task (and item of a loop) that would change a host, that the
check mode had to skip, or that failed: the host, the task, the item, the
status, and the SHA-256 of its diff and arguments. The diffs may hold secrets:
only that hash leaves them.

Used by scripts/ansible-check.sh, which names the file in CHANGES_FILE.
"""

import hashlib
import json
import os
import re

from ansible.plugins.callback import CallbackBase

DOCUMENTATION = """
name: changes
type: aggregate
short_description: writes what a check would change
description:
  - Writes the changes of a check to the file named by CHANGES_FILE.
requirements:
  - enabled in the configuration
"""

# Temporary files of Ansible, on either side: their names are random.
TEMPORARY = re.compile(r"ansible-(tmp|local)-")


def stable(value):
    """Drops what differs from one run to the next without being a change."""
    if isinstance(value, dict):
        return {
            str(key): stable(item)
            for key, item in value.items()
            if key not in ("before_header", "after_header")
            and not (isinstance(item, str) and len(item) < 4096 and TEMPORARY.search(item))
        }
    if isinstance(value, (list, tuple)):
        return [stable(item) for item in value]
    return value


class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "aggregate"
    CALLBACK_NAME = "changes"
    CALLBACK_NEEDS_ENABLED = True

    def __init__(self):
        super().__init__()
        self.path = os.environ.get("CHANGES_FILE")
        self.disabled = not self.path
        self.changes = []

    def _record(self, result, item=False):
        task = result.task
        # The items of a loop have their own events, before the one of the task.
        if not item and (task.loop is not None or task.loop_with):
            return
        data = result.result
        if result.is_failed():
            status = "failed"
        elif result.is_changed():
            status = "changed"
        elif self._not_checked(result):
            status = "not checked"
        else:
            return
        change = {"host": result.host.get_name(), "task": task.get_name(), "status": status}
        if item:
            label = data.get("_ansible_item_label", data.get(data.get("ansible_loop_var", "item")))
            # no_log hides the item too.
            if label is not None:
                change["item"] = label if isinstance(label, str) else json.dumps(label, sort_keys=True, default=str)
        content = {
            "diff": stable(data.get("diff")),
            "arguments": stable((data.get("invocation") or {}).get("module_args")),
        }
        text = json.dumps(content, sort_keys=True, default=str)
        change["sha256"] = hashlib.sha256(text.encode()).hexdigest()
        self.changes.append(change)

    @staticmethod
    def _not_checked(result):
        # A module that cannot tell what it would do is skipped with a message
        # about it. `changed_when: false` says that the task changes nothing.
        return (
            result.is_skipped()
            and "check mode" in str(result.result.get("msg", ""))
            and result.task.changed_when != [False]
        )

    def v2_runner_on_ok(self, result):
        self._record(result)

    def v2_runner_on_skipped(self, result):
        self._record(result)

    def v2_runner_on_failed(self, result, ignore_errors=False):
        self._record(result)

    def v2_runner_item_on_ok(self, result):
        self._record(result, item=True)

    def v2_runner_item_on_skipped(self, result):
        self._record(result, item=True)

    def v2_runner_item_on_failed(self, result):
        self._record(result, item=True)

    def v2_playbook_on_stats(self, stats):
        # The hosts answer in any order, the tasks of a host do not.
        self.changes.sort(key=lambda change: change["host"])
        with open(self.path, "w", encoding="utf-8") as file:
            json.dump(self.changes, file, indent=2, sort_keys=True)
            file.write("\n")
