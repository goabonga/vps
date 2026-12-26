# isms

The information security management system of the platform, after ISO/IEC 27001. Each document is a
PDF file made from `documents/` and `data/`.

**Nothing here is approved, and the platform is not certified.** The documents are proposals, in version
0.x. They say what is missing, and they are public by decision of the owner: see `ISMS-POL-10`.

| Where | What |
| --- | --- |
| `register.yaml` | the documents: version, date, state, classification |
| `documents/` | the text of each document |
| `data/` | the assets, risks, controls, nonconformities, indicators and measures |
| `lib/`, `toolchain.yaml` | the layout of the pages, and the program that makes them |
| `scripts/`, `tests/` | what builds, checks, measures and approves |

## Read

The files of each version are in its [GitHub release](https://github.com/goabonga/vps/releases?q=isms).
To make them from the sources, in `build/isms/`:

```sh
make -C isms build
```

Start with `ISMS-REG`, the list of the documents.

## Change

1. Change the text, then the version, the date and the history of the document in `register.yaml`.
2. Run `make -C isms check test`. It checks the registers, and that each proof of the statement of
   applicability exists in this repository, at the commit that `data/soa.yaml` names.
3. Read the whole change as a stranger would. What is pushed cannot be taken back: no secret, no
   private address, no name of a person, no way to use a weakness. The owner keeps those outside.

A fact has a path, a dated record, or a visible "TO COMPLETE". What only the owner can decide is marked
"TO VALIDATE". Everything is in English.

## Approve

Only the owner does it, in a terminal:

```sh
uv run --only-group isms isms/scripts/approval.py approve isms
# a pull request, then the release of 1.0.0 by the pipelines, then:
uv run --only-group isms isms/scripts/approval.py sign isms 1.0.0 --key <key>
```

The first command refuses while a "TO COMPLETE" or a "TO VALIDATE" is left. The second one refuses the
key of the pipelines, and keeps the signature in `signatures/`. Anyone can check it:

```sh
uv run --only-group isms isms/scripts/approval.py verify isms 1.0.0
```

The attestation of a release is something else: it proves that this repository built the files from a
commit, and says nothing about an approval.
