#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-POL-03")

= Rules

+ No change goes to production without the repository, the checks and a plan that was read.
+ A change does one thing, is described in one sentence and can be undone alone.
+ What is applied is exactly what was read.
+ *An approval is the act of a person* who has read the plan. Automation may prepare, not approve.
+ An urgent change follows the same path. If it is made by hand, it is recorded and carried over the same day.
+ A new feature says which data it processes, who has access to them and what happens if it is attacked.
+ The tests never use production data.

= What is done

== The path of a change

#table(
  columns: (0.8cm, 3.6cm, 1fr, 5cm),
  table.header[][Step][Check][Where to see it],
  [1], [Pull request], [13 required checks, including the tests, the audit and the signatures (read on GitHub on 24 December 2026)], path(".github/rulesets/main.json"),
  [2], [Main branch], [Signatures verified, everything is tested again], path(".github/workflows/main.yml"),
  [3], [Version], [Number, changelog, images and signed origin], path(".github/workflows/release.yml"),
  [4], [Plan], [What would change in production, in a pull request of its own], path("docs/operations/deploy.md"),
  [5], [Approval], [The owner's account approves the run], path(".github/environments/kubernetes-production-apply.json"),
  [6], [Apply], [Comparison with what was read; if the production or the code changed meanwhile, nothing is applied], path("docs/decisions/reviewed-plans.md"),
  [7], [Record], [Version of the environment and changelog], path("kubernetes/environments/production/CHANGELOG.md"),
)

== The security checks

- detection of secrets in the history (gitleaks);
- vulnerabilities of the Python and npm packages, and of our images (pip-audit, npm audit, Trivy);
- rights and settings of what is deployed (Trivy): #path("scripts/check-manifests.sh")\;
- known coding mistakes (ruff, with the rules of bandit) and workflows (actionlint, zizmor);
- attack of the application in the CI, never in production (OWASP ZAP): #path("application/Makefile")\;
- test of each role and of each component on a real machine.

== The environments

Development is a virtual machine, with its own authority and its own names. The protections against locking oneself out,
for SSH and the firewall, undo a wrong setting after two minutes.

== Going back

A failed update of Cilium, the api, the page or the worker returns alone to the previous version. The rest is corrected
by a new change. The migrations of the database only go forward.

= What is not done

#gap(title: false)[
  - An approval does not prove that a person read the plan, since automation works with the same account (NC-04).
  - The settings of GitHub are applied by hand, and nothing compares them with the code afterwards (NC-24).
  - No review by a second person is possible, and none is required before a merge.
  - The security requirements of a feature are not written before it is coded.
  - A change that is deployed but wrong takes about 30 minutes to undo, according to the proposed business continuity plan.
]

= Procedures

== Before approving a deployment

+ Read the pull request: the commits, then what changes. For Ansible and Terragrunt, the complete plan is in the private
  storage, for 7 days.
+ Ask three questions: did I expect all of this? what stops? how do I go back?
+ Write in the approval what was read, and by whom.
+ Stay available until the end, and look at the site afterwards.

== Before a new feature

Answer in writing, in the pull request: which data, for how long; who can call it and how often; what happens with
hostile input; which new third party. Update the risk register if an answer changes the picture.
