# Scripts

What each script says of itself. The ones of `scripts/` are run from the root of the repository,
the ones of `infra/scripts/` from `infra/`.

<!-- BEGIN scripts -->

### accounts-email.py

[`scripts/accounts-email.py`](https://github.com/goabonga/vps/blob/main/scripts/accounts-email.py)

```text
Gives the accounts the settings of the emails that they send: the links and the warnings.

Nothing that is given is ever printed, nor kept on this computer: it goes to OpenBao. Until then
the accounts run without emails: an invitation is a link that a command prints.

  set    asks for the mail server, its port, the sender, the user and the password, and shows
         none of them while they are typed. Without a terminal, reads them as JSON on the
         standard input: host, port, from, username, password. Then restarts the accounts, which
         do not answer for less than a minute. Call it again to change them: all are asked.

Usage: scripts/accounts-email.py set
  KUBECTL  how to reach the cluster, "kubectl" by default, for instance
           "ssh <host> sudo k3s kubectl"
```

### alert-email.py

[`scripts/alert-email.py`](https://github.com/goabonga/vps/blob/main/scripts/alert-email.py)

```text
Gives the cluster the settings of the emails that its alerts send, and tries them.

Nothing that is given is ever printed, nor kept on this computer: it goes to OpenBao.

  set    asks for the mail server, its port, the sender, the user, the password and the
         recipient, and shows none of them while they are typed. Without a terminal, reads them
         as JSON on the standard input: host, port, from, username, password, to. Then restarts
         Alertmanager, which uses them. Call it again to change them: all of them are asked.
  test   has Alertmanager send an email that says that it is a test, then another one that says
         that it is over, and tells whether the mail server took the first one.

Usage: scripts/alert-email.py set|test
  KUBECTL  how to reach the cluster, "kubectl" by default, for instance
           "ssh <host> sudo k3s kubectl"
```

### ansible-check.sh

[`scripts/ansible-check.sh`](https://github.com/goabonga/vps/blob/main/scripts/ansible-check.sh)

```text
Runs the site playbook of the installed collection in check mode, and writes
what it would change to a file that two runs can compare (see
scripts/callbacks/changes.py). The plan and the apply both use it, so that
their checks are made the same way.

The output holds diffs of the host: keep it out of the public logs.

Usage: scripts/ansible-check.sh <env> <deployment version> <changes file>
```

### apply-environments.sh

[`scripts/apply-environments.sh`](https://github.com/goabonga/vps/blob/main/scripts/apply-environments.sh)

```text
Creates or updates (by name) the GitHub environments defined in
.github/environments/*.json: the branches allowed to use them and the users
who must approve their jobs. Idempotent: an environment that already matches is
left alone, and one without a file is never touched. The secrets are not
managed here. Required reviewers need a public repository, or a plan that
supports them on private ones.

Usage: scripts/apply-environments.sh [--check] [owner/repo]
  --check  only show the differences; exits with 1 when there are some
```

### apply-rulesets.sh

[`scripts/apply-rulesets.sh`](https://github.com/goabonga/vps/blob/main/scripts/apply-rulesets.sh)

```text
Creates or updates (by name) the repository rulesets defined in
.github/rulesets/*.json, and the policies of GitHub Actions defined in
.github/policies/*.json: who and what may start a workflow. Idempotent.
Needs a plan that supports rulesets on private repositories, or a public
repository.

Usage: scripts/apply-rulesets.sh [owner/repo]
```

### backup.py

[`scripts/backup.py`](https://github.com/goabonga/vps/blob/main/scripts/backup.py)

```text
Gives the backups of an environment what they need, and restores them.

It never asks a question, and prints neither a secret nor what a copy holds. It ends with 0
when all is done, 1 when something failed, 2 when a parameter is wrong. The names are the
times of the copies, in UTC, such as 2026-12-24T101502Z.

  init     reads the output "backup" of the bootstrap on its standard input. It makes the key
           of the copies of PostgreSQL if there is none, checks that the accesses of the server
           cannot read nor remove a copy, writes them in OpenBao, and lets the role of the copies
           into the databases. It keeps in the directory:
           - postgresql.key, the only thing that reads these copies: keep it out of the server;
           - storage.json, an access that only reads the buckets.
           Call it again after a change of the accesses.
  open     only lets the role of the copies into the databases: after a database that is new.
  list     lists the copies that can be restored.
  restore  postgresql: into another database, vps_restored, next to the live one, which is not
           touched. With --replace, does "swap" afterwards.
           accounts: the same for the database of the accounts, auth, into auth_restored.
           openbao: replaces everything that OpenBao holds, so it asks for --replace. OpenBao
           must run with the same seal.key.
           The last copy, or the one of --name, or the last one --before a time. With
           --dry-run, gets the copy and checks it, and changes nothing in the cluster.
  swap     gives the name of the live database, vps or auth, to a restored one. The old one stays
           under the name <database>_replaced_<time>, where nobody can connect.

Usage: scripts/backup.py init <env> < backup.json
       scripts/backup.py open <env>
       scripts/backup.py list <env> postgresql|accounts|openbao
       scripts/backup.py restore <env> postgresql|accounts|openbao [--name <name> | --before <name>]
                         [--database <database>] [--replace] [--dry-run]
       scripts/backup.py swap <env> [postgresql|accounts] [--database <database>]
  --directory    where the keys are, ~/.local/share/goabonga-vps/backup/<env> by default
  --show-errors  prints what a command says when it fails. It may show data
  KUBECTL        how to reach the cluster, "kubectl" by default, for instance
                 "ssh <host> sudo k3s kubectl"

It needs curl, openssl and kubectl.
```

### changes.py

[`scripts/callbacks/changes.py`](https://github.com/goabonga/vps/blob/main/scripts/callbacks/changes.py)

```text
Writes what a check would change, as JSON that two runs can compare.

One entry for each task (and item of a loop) that would change a host, that the
check mode had to skip, or that failed: the host, the task, the item, the
status, and the SHA-256 of its diff and arguments. The diffs may hold secrets:
only that hash leaves them.

Used by scripts/ansible-check.sh, which names the file in CHANGES_FILE.
```

### changed-tests.py

[`scripts/changed-tests.py`](https://github.com/goabonga/vps/blob/main/scripts/changed-tests.py)

```text
Prints what the ci must test, from the test components that `multicz changed` names.

Everything that is tested is a component of multicz.tests.toml. It is named when its files, or the
ones of what it depends on, are not as they last passed on main: the ref refs/multicz/verified
records these, whatever the commits in between. Without the record, everything is named.

- roles, components: the directories of tests/ that need a host each, named after a role or after a
  component of kubernetes/;
- kubernetes: whether to run tests/kubernetes/;
- services, charts, infra: the parts of application/ and of infra/;
- parts: the services to check, for themselves or for their chart;
- images: the services whose image is built and tested, web being in the one of the ssr;
- integration: whether one of these images runs with the others, in application/tests/compose.yaml.

--all names everything, whatever the record.

Usage: uv run --only-group release scripts/changed-tests.py [--all]
  After git fetch origin '+refs/multicz/verified:refs/multicz/verified'
```

### check-manifests.sh

[`scripts/check-manifests.sh`](https://github.com/goabonga/vps/blob/main/scripts/check-manifests.sh)

```text
Checks what runs in the clusters against the rules of Trivy: rights of the containers,
secrets in clear, limits... It looks at the objects that Flux applies in each environment,
with the settings of the environment, at what the charts of application/ render, at the
Dockerfiles, and at the modules of infra/.

A finding of severity MEDIUM or more fails, unless .trivyignore.yaml says why it stays.
Trivy uses the rules that it was built with (--skip-check-update): only a change of its
version brings new ones.

Usage: scripts/check-manifests.sh
  Needs trivy, kubectl, helm, and python with PyYAML.
```

### copy-database.py

[`scripts/copy-database.py`](https://github.com/goabonga/vps/blob/main/scripts/copy-database.py)

```text
Copies the databases now, with the job of the backup, and keeps this copy as long as the daily ones.

It ends with 0 once the copy is in the storage, and prints its name, that scripts/backup.py takes.
Otherwise it ends with 1, and nothing that needs this copy may go on.

With an environment and a commit, it is the gate of a deployment: it only makes the copy when the
commit changes what migrates a database since the last deployment that was recorded. An
environment whose backup_suspended is "true" has no copies: it says so, and lets the migration run.

Usage: scripts/copy-database.py [<env> <commit>]
  KUBECTL            how to reach the cluster, "kubectl" by default
  GITHUB_STEP_SUMMARY  where to write the name of the copy too, if it is set
```

### database-back.py

[`scripts/database-back.py`](https://github.com/goabonga/vps/blob/main/scripts/database-back.py)

```text
Writes in kubernetes/ that the tables of a database go back to the ones of an earlier release.

scripts/go-back.sh calls it for vps-bdd and vps-auth-tables. It says which migrations are undone, and which data go away
with them: LOSE_DATA must then be "true". It refuses a migration that cannot be undone, and a service
that still runs with the newer tables: the services go back first, since they work with both.

Only the image of the last migrations knows how to undo them. Flux cannot migrate forward again,
since Git names the revision to stay at.

  bdd   its last image stays, and the value goBack of its chart tells it. The next version of the
        chart ignores it.
  auth  its image is already the earlier one: its pod first runs the last one, once more at each
        start. The next version must remove these lines: they refuse to be applied to it.

Usage: scripts/database-back.py bdd|auth <env> <release>, from an up-to-date main with its tags
  DRY_RUN    "true" only shows what would change
  LOSE_DATA  "true" accepts the loss of the data that it lists
```

### deployed_objects.py

[`scripts/deployed_objects.py`](https://github.com/goabonga/vps/blob/main/scripts/deployed_objects.py)

```text
Prints the objects that the cluster of an environment gets, without a cluster.

scripts/kubernetes-render.py stops at what the repository holds: the name and the digest of a
chart. This goes on, as Flux does: it downloads the charts and the files of the other projects,
checks them against their digest, and makes their objects with the settings of the repository.

What it downloads is not run, but Helm and Kustomize read it: use it in a job without secrets.
It needs git, helm and kubectl, and no cluster. What it does not know how to make is an error.

Usage: scripts/deployed_objects.py <env> [component...]
```

### deployment-request.sh

[`scripts/deployment-request.sh`](https://github.com/goabonga/vps/blob/main/scripts/deployment-request.sh)

```text
The tracking issue and the pull request of a pending deployment. <deployment> is the branch
that says what is deployed: ansible/<env>, kubernetes/<env> or terragrunt/<env>.

Usage: scripts/deployment-request.sh open <deployment> <commit> <title> <summary> <details>
         Opens or updates both. The files <summary> and <details> are in markdown: the issue
         holds the first one, the pull request holds both, after the number of the issue.
       scripts/deployment-request.sh close <deployment> <comment> [--merged]
         Closes both: nothing is pending anymore. With --merged, an issue without an open pull
         request stays: it is about a merged deployment, whose apply closes it.
       scripts/deployment-request.sh deployed <deployment> <comment>
         Closes the issue.
  GH_TOKEN                          a token that may write the contents, the issues and the
                                    pull requests
  GPG_PRIVATE_KEY, GPG_PASSPHRASE   for open: see scripts/plan-branch.sh
  ASSIGNEE                          for open: who both are assigned to, the owner of the
                                    token by default
  REVIEWER                          for open: who must review, the assignee by default
```

### dev-vm.sh

[`scripts/dev-vm.sh`](https://github.com/goabonga/vps/blob/main/scripts/dev-vm.sh)

```text
Creates and drives the VM of the development environment on local KVM
(libvirt, system connection): the same Ubuntu cloud image as the VPS, alone on
a network of its own, at the fixed address of inventories/development/hosts.yml.
The network is the /24 of this address: change it there if something else uses it.

Everything generated lives in .dev/ (not committed): the SSH key pair used by
Ansible, created once, and the downloaded image, so neither is recreated
when the VM is. The disks are volumes of the libvirt storage pool below.

Usage: scripts/dev-vm.sh up|down|destroy|status|ssh [command...]
       scripts/dev-vm.sh deploy [--branch <name>] [--build <service>,...]
       scripts/dev-vm.sh reset
       scripts/dev-vm.sh pages [--password]
  up       create the VM and its network if needed, start them with 8 GB of memory
           and wait for SSH
  down     shut the VM down (its disk is kept)
  destroy  delete the VM, its disks and its network (the key and the image are kept)
  status   state of the VM
  ssh      open a shell (or run a command) on the VM
  deploy   run the whole stack in the VM from the working tree, or from a branch, and
           build the images of application/ from this code: see scripts/dev_deploy.py
  reset    follow main on GitHub again, and remove what deploy made
  pages    open the pages of the VPN, such as Grafana, from this computer until Ctrl+C
```

### dev_deploy.py

[`scripts/dev_deploy.py`](https://github.com/goabonga/vps/blob/main/scripts/dev_deploy.py)

```text
Runs the whole stack in the development VM from the code of this computer.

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
```

### docs-reference.py

[`scripts/docs-reference.py`](https://github.com/goabonga/vps/blob/main/scripts/docs-reference.py)

```text
Writes in the pages of docs/ what the sources already say.

A page asks for a block with two comments, "BEGIN" with the name of the block and "END", and
this script writes what is between them:

  role <name>       the variables of a role, from its argument_specs
  component <name>  the versions, the settings and the files of a component
  components        the table of the components, with the first words of their page
  environments      the GitHub environments
  workflows         what starts each workflow
  actions           the local actions, and the workflows that use them
  versions          the components of multicz: when each is released, and what it publishes
  scripts           the header of each script

Usage: scripts/docs-reference.py [--check]
  --check  only say which pages are not up to date; exits with 1 when there are some
```

### email_settings.py

[`scripts/email_settings.py`](https://github.com/goabonga/vps/blob/main/scripts/email_settings.py)

```text
Asks for the settings of a mail server, and gives them to a program of the cluster.

What the scripts that give a mail server share. Nothing that is given is ever
printed, nor kept on this computer: it goes to OpenBao, and External Secrets copies it from there.
```

### emails.py

[`scripts/emails.py`](https://github.com/goabonga/vps/blob/main/scripts/emails.py)

```text
Compiles the emails of the cluster, from MJML to the HTML that their component reads.

kubernetes/components/<component>/emails/<name>.mjml becomes config/<name>.html.tmpl of the same
component. The result is committed, so that nothing on the server needs a compiler. It is still a
template of Go, named vps.<name>.html: Alertmanager puts the values in when an email leaves, and
escapes them.

Usage: uv run scripts/emails.py [--check]
  --check  writes nothing, and fails when a file is not the one of its source
```

### format-changelog.sh

[`scripts/format-changelog.sh`](https://github.com/goabonga/vps/blob/main/scripts/format-changelog.sh)

```text
Cleans the changelogs written by multicz: the upstream-notes plugin prefixes
the commit subjects of an upstream component with a bullet that the
changelog already renders, which gave "- - feat: ...". Idempotent.

Usage: scripts/format-changelog.sh <changelog.md>...
```

### go-back.sh

[`scripts/go-back.sh`](https://github.com/goabonga/vps/blob/main/scripts/go-back.sh)

```text
Opens the pull request that puts a component of the cluster back as an earlier release of
kubernetes/ had it. Its settings in kubernetes/environments/ stay: it says so when they changed.
The commit is signed by the key that git is set to use.

vps-bdd and vps-auth-tables, the tables of the accounts, do not get earlier files: the last image is
the one that undoes the migrations, see scripts/database-back.py.

Usage: scripts/go-back.sh <component> <release>, from an up-to-date main with its tags
  DRY_RUN      "true" only shows the files that would change
  ENVIRONMENT  for the tables, where the services run
  LOSE_DATA    for the tables, "true" accepts the loss of the data that it lists
  GH_TOKEN     a token that may push and open pull requests
```

### image-updates.py

[`scripts/image-updates.py`](https://github.com/goabonga/vps/blob/main/scripts/image-updates.py)

```text
Finds the updates of the images that application/ pins, and proposes them.

The images are read in the files that name them: the Dockerfiles, the compose files, the values
of the charts. A new service is found by itself. An image that is not pinned by a tag and a
digest, or a digest that nothing explains, is an error. An image that a chart deploys is also
changed where kubernetes/ pins it. The other images of kubernetes/ have their own pipeline:
PostgreSQL and Redis only follow here the version that the cluster runs.

What is proposed:

  version    a newer stable version with the same suffix, 7 days after its release. After 2 days,
             when it corrects serious vulnerabilities of what the cluster runs. An image that only
             builds or tests waits until its current version is 30 days old.
  rebuild    the same tag, made again. At once when it corrects serious vulnerabilities of what
             the cluster runs. Otherwise when it changes something and the pin is 30 days old.
             Never when only another platform than linux/amd64 changed.
  major      a version that may break, apart from the others.
  decision   a version that needs another change first: an issue, without a pull request.

Usage: scripts/image-updates.py pins
         Prints each pin: its file and its line, what it is for, the image.
       scripts/image-updates.py find <file.json> [--limit N] [--again]
         Writes what to propose, N pull requests at most, 3 by default. It reads the registries and
         GitHub, with trivy, cosign and gh, and runs nothing of the images. What is already open is
         left out, unless --again.
       scripts/image-updates.py apply <file.json> <id>
         Changes the files of the working tree, to test an update.
       scripts/image-updates.py publish <file.json> <results> [--dry-run] [--author <login>]
         Writes the issues and the pull requests, from the files of main and the results of the
         tests, <results>/result-<name>.json. See scripts/updates.py.
  GH_TOKEN                 for find, a token that reads the issues; for publish, one that writes
  RUN_URL                  for publish, the address of this run
  GITHUB_REPOSITORY_OWNER  for find without --again: who the issues of the pipeline come from
```

### install-collection.sh

[`scripts/install-collection.sh`](https://github.com/goabonga/vps/blob/main/scripts/install-collection.sh)

```text
Installs the goabonga.vps collection in ./collections, where ansible.cfg
looks for collections:
  - `local` (default): the collection of the working tree;
  - `<env>`: the release pinned in inventories/<env>/requirements.yml. With
    GH_TOKEN set, git authenticates with it for this command only (nothing is
    written to any git config); a public repository does not need it.
What it needs is installed first, from requirements.yml. Ansible Galaxy is never called.

Usage: scripts/install-collection.sh [local|<env>]
```

### kubernetes-render.py

[`scripts/kubernetes-render.py`](https://github.com/goabonga/vps/blob/main/scripts/kubernetes-render.py)

```text
Prints the objects that Flux applies in an environment, as a commit describes them.

These are the files of kubernetes/environments/<env>/, then the ones of each component
they name, with the settings of the environment. Two commits with the same output deploy
the same thing. It needs kubectl, but no cluster.

Usage: scripts/kubernetes-render.py <commit> <env>
```

### kubernetes-updates.py

[`scripts/kubernetes-updates.py`](https://github.com/goabonga/vps/blob/main/scripts/kubernetes-updates.py)

```text
Looks for the updates of what kubernetes/ runs, tests them and proposes them.

.github/kubernetes-updates.yaml holds what the files of the components do not say. The workflow
kubernetes-updates runs these steps, each one in its own job:

  find <plan> [name...]     writes the updates in <plan>/plan.json: for each one, the new tags
                            with their digest, and what must be tested. Tells what it did not
                            understand, and exits with 1 after that when there is something.
                            With names, only looks at these ones, all in the same run.
  rehearse <plan> <name=version...>
                            first changes the files to older versions, that find then updates:
                            the way to try the pipeline when nothing is new. It is only good for
                            publish with --dry-run.
  prepare <plan> [name]     commits the files of the rehearsal, if any, then the ones of the
                            update, with the tables of docs/ about them. Only in a clone that is
                            thrown away: HEAD~1 is then what runs, and HEAD the update.
  compare <plan> <name> <results>
                            compares these two commits, their objects and their images: they are
                            downloaded and read, never run
  tested <test> <status> <output> <results>
                            keeps the result of a test that this script does not run
  publish <plan> <results> [--dry-run]
                            opens the issues and the pull requests. The files are made again
                            from main: of what the other jobs give, only tags and digests are
                            taken, and the registries are asked whether they belong together.

It needs helm and kubectl for find and compare, and trivy for compare, never a cluster.
  UPDATE_DAYS for find: how many days a version must be public, instead of the setting
  GH_TOKEN    read by find to know what is already proposed, and by publish
  GITHUB_REPOSITORY_OWNER   for find: who opens the issues of the updates
  ASSIGNEE    for publish: who they are assigned to, the owner of the token by default
  RUN_URL     for publish: the address of the run
```

### kubernetes-wait.py

[`scripts/kubernetes-wait.py`](https://github.com/goabonga/vps/blob/main/scripts/kubernetes-wait.py)

```text
Waits until Flux runs in a cluster exactly what a commit describes.

Flux is asked to read its repository at once, which is the only thing written in the
cluster. Being ready is not enough, it may be about the previous commit: each object must
also have applied the revision that its source gives now.

Usage: scripts/kubernetes-wait.py <commit> [seconds]
  KUBECTL  how to reach the cluster, "kubectl" by default. Its arguments hold nothing that
           a shell changes, so that they can go through ssh.
```

### kubernetes_compare.py

[`scripts/kubernetes_compare.py`](https://github.com/goabonga/vps/blob/main/scripts/kubernetes_compare.py)

```text
Compares what a cluster gets before and after an update, for scripts/kubernetes-updates.py.

It gives three texts: what to look at first, the objects that change, and the known
vulnerabilities of the images. The charts and the images are downloaded and read, never run.
The texts hold words of other projects: who shows them must take them as such.
```

### kubernetes_pins.py

[`scripts/kubernetes_pins.py`](https://github.com/goabonga/vps/blob/main/scripts/kubernetes_pins.py)

```text
Finds the versions that kubernetes/ pins, and replaces them without touching anything else.

It reads every file, so a new component needs nothing here. It understands:

- an OCIRepository with a tag and a digest, a GitRepository with a tag and a commit;
- an image written name:tag@sha256:..., wherever it is, also in the text of a patch;
- in the values of a HelmRelease, a tag with a digest next to it, or tag@sha256:... The chart
  gives the name of the image.

Anything else that looks like a version is a problem, which is told and never ignored.

Usage: scripts/kubernetes_pins.py
  Prints what it finds, and exits with 1 when there is a problem.
```

### local-secrets.py

[`scripts/local-secrets.py`](https://github.com/goabonga/vps/blob/main/scripts/local-secrets.py)

```text
Copies the secrets that this project keeps on your computer, and puts them back.

It takes what its inventory names, and nothing else: "list" shows it. It never prints a
secret, and never writes one in clear anywhere but in its place. gpg and pass ask for the
passphrases themselves.

  list    says what a copy would hold and what is missing. It reads no secret.
  export  to a directory, such as a USB stick: one new file, goabonga-vps-<time>.tar.gpg,
          always encrypted with a passphrase. The passphrase is asked once more at the end,
          to open the file that was written and compare it.
          to pass: one entry for each file, under goabonga-vps/.
  check   opens a copy, compares it with this computer, and changes nothing.
  import  puts back what is missing. When a file is already there with another content, it
          writes nothing at all and says which one.

Usage: scripts/local-secrets.py list
       scripts/local-secrets.py export <directory>|pass [--vpn] [--replace] [--allow-remote]
       scripts/local-secrets.py check <file>|pass
       scripts/local-secrets.py import <file>|pass [--replace]
  --without <name>  leaves an item out, or all the ones of a directory of the inventory such
                    as "development". Can be repeated
  --vpn             also takes the authority and the devices of the VPN, that only the server
                    has, through SSH. They are never written in clear on this computer
  --replace         import: replaces the files that differ, and keeps the previous ones in
                    ~/.local/share/goabonga-vps/replaced/<time>/
                    export to pass: replaces the entries that differ, and keeps the previous
                    ones under goabonga-vps/replaced/<time>/
  --allow-remote    writes in a store of pass that has a Git remote
  VPS_HOST          the name or the address of the server, for its line of known_hosts and for
                    --vpn

It ends with 0 when all is done, 1 when something failed, 2 when a parameter is wrong, and 3
when it is done but something required is missing or differs. It needs gpg and ssh-keygen,
and pass or ssh when they are asked for.
```

### main-state.sh

[`scripts/main-state.sh`](https://github.com/goabonga/vps/blob/main/scripts/main-state.sh)

```text
Says what the pipeline of main has to do with the commit that started it:

  superseded  main moved on: the run of the newer push does the work
  unsigned    commits since the last release of the collection have no signature, as after
              "Rebase and merge": they must be signed first
  ready       nothing else is needed before the tests and the release

The records of the deployments (`chore(release)` commits, which start no pipeline) do not
supersede a commit.

With --sign, the unsigned commits are signed with the key that git is set to use, and main is
moved with a lease. That push starts the pipeline again.

Usage: scripts/main-state.sh <commit> [--sign]
  GH_TOKEN           for gh, may push to main with --sign
  GITHUB_REPOSITORY  owner/name
Prints the state. The commits it read go to scan.txt.
```

### next-ansible-version.sh

[`scripts/next-ansible-version.sh`](https://github.com/goabonga/vps/blob/main/scripts/next-ansible-version.sh)

```text
Prints the version the next deployment of an environment will get: the
bump multicz plans for the ansible-<env> component, or a patch bump of its
current version when none is pending (an apply is always recorded). The
pipelines pass it to Ansible as `-e deployment_version=...` before the apply;
multicz writes the same value back after a successful apply.

Usage: scripts/next-ansible-version.sh <env>
```

### openbao.py

[`scripts/openbao.py`](https://github.com/goabonga/vps/blob/main/scripts/openbao.py)

```text
Makes the keys of the OpenBao of an environment, and writes secrets in it.

No secret is ever printed. What this computer keeps is not encrypted: move a copy of the
directory to a safe place, out of the server. Without seal.key, nobody can read the data of
OpenBao, nor its backups.

  init   makes what is missing, and changes nothing that exists:
         - seal.key, which unlocks OpenBao when it starts, and its Secret in the cluster;
         - recovery.key, once OpenBao runs: it gives a root token to who has lost access.
  put    writes a secret of an application: kv/<namespace>/<service>/<name>, in the field
         "value". It is asked for, or read from the standard input. The application must be
         in kubernetes/components/openbao/config/applications to read it.
  make   writes 32 random bytes in base64 as such a secret, unless it exists: a key that is
         replaced loses what it encrypted. Nobody sees them.
  share  writes one new random secret for two applications, that prove themselves to each other
         with it. Nobody sees it. Call it again to replace it, then restart both.

Usage: scripts/openbao.py init <env> [--directory <path>]
       scripts/openbao.py put <namespace>/<service> <name>
       scripts/openbao.py make <namespace>/<service> <name>
       scripts/openbao.py share <namespace>/<service> <namespace>/<service> <name>
  KUBECTL  how to reach the cluster, "kubectl" by default, for instance
           "ssh <host> sudo k3s kubectl"
```

### pending-plans.sh

[`scripts/pending-plans.sh`](https://github.com/goabonga/vps/blob/main/scripts/pending-plans.sh)

```text
Prints the plan workflows that have something to look at, one per line: ansible-plan,
kubernetes-plan, terragrunt-plan.

A component ansible-<env>, kubernetes-<env> or terragrunt-<env> is what an environment runs,
and the branch of the same name, with a slash, is what was last deployed there. Its workflow
plans when `multicz changed` names it since that branch: something it ships changed, as its
depends_on says. It keeps planning after each push until the deployment is done, so its pull
request always shows the last state of main.

Usage: scripts/pending-plans.sh
  In a clone with the whole history, on the commit to plan.
```

### plan-branch.sh

[`scripts/plan-branch.sh`](https://github.com/goabonga/vps/blob/main/scripts/plan-branch.sh)

```text
Makes the head of a deployment pull request: a branch with one commit on top of what is
deployed, which holds the files of the commit to deploy.

GitHub does not rebase a pull request of more than 100 commits, and main moves on by more
between two deployments. One commit is enough: the merge is only the go signal, the apply
then takes the signed commits of main. This one is signed as well, since the branches of
the deployments refuse the others.

Usage: scripts/plan-branch.sh <deployed branch> <branch> <commit> <message>
  GH_TOKEN         a token that may push to the repository, for gh
  GPG_PRIVATE_KEY  the key that signs, and GPG_PASSPHRASE. Without them, the key that git
                   is set to use, if any.
```

### provider-updates.py

[`scripts/provider-updates.py`](https://github.com/goabonga/vps/blob/main/scripts/provider-updates.py)

```text
Looks for new versions of the providers of infra/, tests them, and proposes them.

A unit is a directory with a .terraform.lock.hcl. The modules that it uses say which versions
they accept. Both are read in the files: a new module, unit or provider needs no change here.

An update takes the units of a provider to one version. A version that may break (a new major
one) is an update of its own, next to the one that may not.

Usage: scripts/provider-updates.py find <days>
         Prints, in JSON, the updates to the versions that are at least <days> days old, and the
         ones that wait. Exits with 1 when a provider could not be read: "problems" says why.
           GH_TOKEN   optional, a token for the releases of the providers on GitHub
       scripts/provider-updates.py test <update>
         Writes the update in the files, runs the checks of infra/ with the new provider,
         compares its schema with the old one, and prints a report in JSON. It changes the
         directory, and runs a program made by others: only in a copy, without any secret.
       scripts/provider-updates.py publish <found> <directory> [--dry-run] [--author <login>]
         Opens or updates the issue and the pull request of each update that find printed. The
         directory holds the reports, in <name of the update>.json. They only say what
         happened: the files are made again from the registry, and must be the tested ones.
           GH_TOKEN   a token that may write the contents, the issues and the pull requests
           ASSIGNEE   who both are assigned to, the owner of the token by default
           RUN_URL    the address of the run
```

### registry.py

[`scripts/registry.py`](https://github.com/goabonga/vps/blob/main/scripts/registry.py)

```text
Reads what the registries of images and GitHub publish, for the pipelines of the updates.

It only reads, and nothing that it downloads is run. The content of an image or of a chart is
checked against its digest. An account is never needed: a registry gives a token to anyone.

  Registry    the tags, the digests and the files of an image or of a chart
  GitHub      the releases of a project, and the commit of a tag
  Tag         a tag cut in a version and what surrounds it
  newer       the tags that follow another one
  compare     what two reports of Trivy do not share

Usage: scripts/registry.py <repository> <tag>
  Prints the digest of a tag, such as docker.io/library/redis 8.12.2-alpine, and the newer tags.
```

### role-updates.py

[`scripts/role-updates.py`](https://github.com/goabonga/vps/blob/main/scripts/role-updates.py)

```text
Proposes the new releases of the programs that the roles download.

Nothing is listed here: a role says where its program comes from, in a comment right before the
two variables that pin it, <name>_version or <name>_url, then <name>_checksum:

  # Updates:
  #   releases: k3s-io/k3s           the project on GitHub that publishes it
  #   series: minor                  what is proposed apart, one step at a time: minor or major
  #   checksums: sha256sum.txt       the file of the publisher that holds the SHA-256: its address,
  #                                  or its name when it is next to the program
  #   signature: none                the address of the signature of this file, or none
  #   keys: https://...              with a signature: the public keys of the publisher
  #   signer: 0123...                with a signature: the fingerprint of a key that may sign, once
  #                                  for each key
  #   channel: https://...#stable    when the publisher has one: nothing newer is proposed

{file} is the name of the program, {version} its version. The command check fails when a role
pins a download without this comment.

What a new release publishes is only data here: nothing that is downloaded is run.

Usage:
  scripts/role-updates.py check
    Names what the roles download.
  scripts/role-updates.py find [--days 7] [--owner NAME]
    Prints in JSON the updates to propose, once their programs are downloaded and compared: the
    releases of some days and more. With who opens the issues, it leaves out the refused ones.
  scripts/role-updates.py apply
    Writes the update of $UPDATE in the files.
  scripts/role-updates.py publish [--dry-run] [--owner NAME]
    Writes the issues and the pull requests of $UPDATES, with the results of the jobs of this
    run, or only prints them.
```

### runbook.py

[`scripts/runbook.py`](https://github.com/goabonga/vps/blob/main/scripts/runbook.py)

```text
Runs a runbook of scripts/runbooks/ from the workflow `runbook`.

Everything that somebody typed comes from the environment, and must be one of the values that the
files allow. No command does: they are all in the files, and docs/runbooks/ shows the same ones.
What is printed is public.

  check  says whether this person may run this runbook, and what it needs. It needs no secret.
  run    checks again, since GitHub can start one job again without the others, then runs it.
         With DRY_RUN, it only reads, and prints what it would change.

A file of scripts/runbooks/ holds the `page` of docs/runbooks/ that it automates, the values
allowed for `component` with what they replace in the commands, `release: true` when it needs one,
and either `steps` or a `script` that changes the repository. A step is a command to `read`, to
`change`, or to `wait` for what was changed.

Usage: scripts/runbook.py check|run
  RUNBOOK, ENVIRONMENT, COMPONENT, RELEASE, DRY_RUN  what was asked for
  RUNBOOK_OPERATORS  who may ask, besides the owner: logins, separated by commas
  RUNBOOK_SSH        how to reach the server, such as "ssh ubuntu@<server>"
  KUBECTL            instead of RUNBOOK_SSH: how to reach a cluster from here
```

### step-ca.py

[`scripts/step-ca.py`](https://github.com/goabonga/vps/blob/main/scripts/step-ca.py)

```text
Makes the internal authority of an environment, that step-ca serves in its cluster.

The key of the root stays on this computer, encrypted by a password that is asked for: back
up its directory, and keep it out of the cluster. The cluster gets an intermediate, signed
by the root, and the key that step-issuer proves itself with, each with a password made
here that is never shown.

  init   makes what is missing, and changes nothing that exists. It prints the settings of
         kubernetes/environments/<env>/, which are public. When the environment reads them
         in its cluster, as development does, it also puts them there.
  renew  signs a new intermediate with the same root, and restarts step-ca. What the
         previous one signed stays valid.

Usage: scripts/step-ca.py init|renew <env> [--directory <path>] [--root-password-file <path>]
  KUBECTL  how to reach the cluster, "kubectl" by default, for instance
           "ssh <host> sudo k3s kubectl"
  STEP     the command of Smallstep, "step-cli" or "step" by default
```

### summary.sh

[`scripts/summary.sh`](https://github.com/goabonga/vps/blob/main/scripts/summary.sh)

```text
Appends a formatted job summary to $GITHUB_STEP_SUMMARY: a title, an alert
matching the job status, an optional note and the tail of an output file in
a collapsible block (open when the job failed).

Usage: summary.sh <title> <status> [--note TEXT] [--file PATH] [--tail N]
```

### test-components.py

[`scripts/test-components.py`](https://github.com/goabonga/vps/blob/main/scripts/test-components.py)

```text
Writes multicz.tests.toml: a component of multicz for each thing that the ci tests.

They have no version. `multicz changed` names the ones whose files, or the files of what they depend
on, are not the ones that last passed on main.

A test uses more than the directory that has its name, and this is read in the tests, so there is
no list to keep:

- a directory of tests/ named after a role or a component of kubernetes/: the roles it calls with
  run_role(), the components it calls with run_components() and what they wait for in the
  development environment, the modules it imports, and the scripts it names;
- tests/kubernetes/: the same, and the whole of kubernetes/;
- a service of application/: its files, and the services that it imports or copies in its image;
- a chart of application/, a module of infra/: its files.

What several of them share is a component too, on which they depend. What the jobs that always run
look at is `test-checks`. Documentation belongs to none.

After a change of a test, or a new role, component, service, chart or module, run it again. A test
of tests/ci runs --check, which prints the lines that are missing, and the files that no test
component holds.

Usage: uv run --only-group release scripts/test-components.py [--check]
```

### updates.py

[`scripts/updates.py`](https://github.com/goabonga/vps/blob/main/scripts/updates.py)

```text
What the pipelines that propose updates share: which version to take, the release notes, and
the issue and the pull request of each update. It knows nothing of what is updated.

The scripts of the pipelines import it. Only the standard library: Publisher runs next to the
GH_PAT token and the GPG key.

An update has an id that never changes, <kind>/<name>. It gives the branch, update/<id>, and
finds the issue and the pull request again: the first line of their bodies says which update
they are about, to which version, and the commits that the pipeline pushed.

- An issue closed as not planned, or a pull request closed without a merge, refuses this version:
  only another one is proposed again.
- A branch that holds something else than what the pipeline pushed is left alone.
```

### verified-tests.py

[`scripts/verified-tests.py`](https://github.com/goabonga/vps/blob/main/scripts/verified-tests.py)

```text
Records on GitHub which test components passed on main, for the next `multicz changed`.

  record           reads the result of each job of this run, and records the components that every
                   job testing them passed. A job that failed, was skipped or cancelled, or did not
                   run proves nothing: what was recorded before stays, for the files of that time.
  follow <commit>  after a release, gives the commit that is checked out what passed at the one
                   that was tested: only the versions changed. Does nothing when something else did.

What only others share has no job: it is recorded when nothing that depends on it is left to test.

The record is the ref refs/multicz/verified, which no branch nor tag shows. Two runs may write it at
the same time: the second one reads it again, and starts again.

Usage: uv run --only-group release scripts/verified-tests.py record | follow <commit>
  GH_TOKEN           for gh, may write contents and read actions
  GITHUB_REPOSITORY  owner/name
  GITHUB_RUN_ID      the run whose jobs are read
```

### bootstrap.sh

[`infra/scripts/bootstrap.sh`](https://github.com/goabonga/vps/blob/main/infra/scripts/bootstrap.sh)

```text
Creates the state storage (and the OAuth2 service account for the other
units) with Terraform, then moves its own state into the bucket.

  1. apply bootstrap/ (project, user, S3 credentials, policy, bucket,
     OAuth2 client and its IAM policies)
  2. write the new credentials into .env: AWS_ACCESS_KEY_ID,
     AWS_SECRET_ACCESS_KEY and, if an OAuth2 client is configured,
     OVH_CLIENT_ID, OVH_CLIENT_SECRET
  3. migrate the local state into the bucket it just created
  4. remove the local state files

Needs ONE admin credential, in the environment or in .env (see README):
OVH_ACCESS_TOKEN, or OVH_CLIENT_ID + OVH_CLIENT_SECRET, or
OVH_APPLICATION_KEY + OVH_APPLICATION_SECRET + OVH_CONSUMER_KEY.

Usage: scripts/bootstrap.sh [--yes] [--remote] [--migrate-only] [--write-env]
  --yes           do not ask for confirmation before applying
  --remote        the state is already in the bucket (bootstrap done once):
                  apply against it, no migration. Needs the AWS_* variables.
  --migrate-only  skip steps 1-2 (resume after an interrupted migration)
  --write-env     only rewrite the credentials in .env from the bootstrap
                  outputs, then exit. Reads the remote state when S3
                  credentials are already available, the local one otherwise.
```

### env.sh

[`infra/scripts/env.sh`](https://github.com/goabonga/vps/blob/main/infra/scripts/env.sh)

```text
To be sourced (bash/zsh): `source scripts/env.sh`
Loads infra/.env and checks that the credentials are set:
the S3 keys, and one OVHcloud method (OAuth2 client, access token or API
keys).
```

### plan-digest.sh

[`infra/scripts/plan-digest.sh`](https://github.com/goabonga/vps/blob/main/infra/scripts/plan-digest.sh)

```text
Prints what a plan would change, as JSON that two runs can compare: for each
unit with changes, the address and the actions of each one, and the SHA-256
of their content. The JSON plans hold the sensitive values in clear: only that
hash leaves them.

DIR is the --json-out-dir of `terragrunt run --all -- plan`.

Usage: scripts/plan-digest.sh DIR
```

### push-secrets.sh

[`infra/scripts/push-secrets.sh`](https://github.com/goabonga/vps/blob/main/infra/scripts/push-secrets.sh)

```text
Copies the credentials that the bootstrap created for the pipelines
(bootstrap.ci_access in configs/<env>/config.yaml) into the secrets of the
GitHub environments of the same name, in the repository that the access names
or else in owner/repo (default: this one). The values are read from the remote
state and sent to gh on its standard input: they are never displayed.

Needs gh, jq and the AWS_* variables of .env (the credential of the bootstrap,
which must not be used by the pipelines). ENV selects the configuration
(default: production). The GitHub environments must exist already
(scripts/apply-environments.sh at the root of the repository, for this one).

Usage: scripts/push-secrets.sh [--check] [owner/repo]
  --check  only list the secrets that would be written
```

<!-- END -->
