# Exercises

A plan that nobody ran is a hope. **No exercise has been done yet.**

## What to rehearse

The rhythm is a proposal. The development VM is made from the same image as the server, so most of it risks nothing.

| | Exercise | Where | How often | What it proves |
| --- | --- | --- | --- | --- |
| `EX-1` | **Open every copy of the keys**, and read the private sheet as if you knew nothing | at home | each year. **Do it first** | that the PRA can start |
| `EX-2` | Restart the server, and measure | production, announced | twice a year, with an update of the kernel | [the 10 minutes](business-continuity.md#what-is-accepted) |
| `EX-3` | Rebuild from nothing: `scripts/dev-vm.sh destroy`, `up`, the playbook, the two scripts of the keys, then the checks | the VM | each year | the order and the times of [`PRA-1`](disaster-recovery.md#1-the-server-is-lost) |
| `EX-4` | Go back to the previous version of the page | production, announced | each year | [the runbook](../runbooks/go-back.md) |
| `EX-5` | Restart a pod while the registries and GitHub cannot be reached | the VM | once, then after a change of k3s | [the degraded modes](business-continuity.md#when-a-provider-does-not-answer) |
| `EX-6` | Start in rescue mode, read a file, and come back | production, announced: it stops everything | once | [the rescue mode](../runbooks/ssh-lost.md#rescue-mode) |
| `EX-7` | At the table, without a computer: "GitHub writes that your token was used elsewhere". Say each step aloud | anywhere | each year | [the compromise](../runbooks/compromised-github.md) |
| `EX-8` | Restore the database elsewhere, and read a row that you know | the VM | each three months, **once a backup exists** | the 20 minutes |

For `EX-3`, the VM does not start everything by itself: its settings `step_ca_root` and `step_ca_key_id` are empty, see
[Development](../start/development.md#the-cluster-of-the-vm). Without them, the exercise covers the system, k3s, Cilium
and Flux, and stops at step 5 of the plan. To go further, make a branch for the exercise with both values, and give it to
the playbook with `-e flux_branch=<branch>`. The branch must be on GitHub, and its last commit signed by the key that Flux
trusts. Never put a key of production in the VM.

## Before, during, after

1. Announce it, and say who can stop it, and when: a real incident stops an exercise.
2. Follow the written page, not your memory. Note each time where it was wrong or not clear.
3. The same week, correct the page in a pull request, with the date and the measured time in "Last verified".

## The sheet

One for each exercise, and for each real incident. Once filled in and dated, it is the evidence that the plan was tested:
**a sheet is never corrected afterwards**, a new line at its end says what changed. Keep it outside of this public
repository when it holds an address, a name or a weakness that is still open.

```text
EVIDENCE OF AN EXERCISE OR OF AN INCIDENT

Reference:            <year>-<number>
Kind:                 exercise EX-_   /   real incident
Scenario or runbook:  PRA-_  /  RB-____
Procedure used:       path of the page, and its commit (git log -1 --format=%H -- <path>)
Environment:          development VM  /  production
Date, start and end:  (with the time zone)
Who ran it:
Who was a witness:    (nobody: write it)

Expected result, written before the start:

TIME    STEP      WHAT WAS DONE, WHAT WAS SEEN                      AS WRITTEN? (yes/no)
        start     when the service stopped, when it was noticed
        decision
        ...
        back      first service that answers
        checked   every check of the end passed

RESULT                       MEASURED      TARGET        MET? (yes/no)
Interruption                               10 minutes
Data lost                                  20 minutes
  How it was measured (last row, clock of which computer):
Checks of the end that failed:

GAPS (an access, a key, a tool, a sentence that was missing or wrong)
  1.

ACTIONS                      WHO           BEFORE        ISSUE OR PULL REQUEST
  1.

Conclusion:           passed  /  passed with gaps  /  failed
Attached:             runs of the pipelines (links), outputs without any secret, their SHA-256
Next exercise:
Date and signature:   (gpg --clearsign <this file>)
```
