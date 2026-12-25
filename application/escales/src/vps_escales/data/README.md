# Upgrade rules

One TOML file for each application. The engine in `route.py` and `plan.py` knows nothing by
itself: everything that a route says comes from here, and each rule names the official page
that says it. `rules.py` is the reference of the format; a file that does not follow it is
refused when it is read, and by the tests.

A wrong rule can destroy somebody's data. When you are not sure, write nothing: the route then
ends with an honest "nobody read these notes yet".

## A rule

Every rule has:

- `id`: short, in kebab-case, unique in the file. It is part of the checklists that people
  keep: do not rename it.
- `source`: the page, on one of the `hosts` of the project. No blog of someone else.
- `quote`: the sentence of the page, word for word, without its marks.
- `verified_on`: the day when you read the page. After 180 days, the route shows the rule as
  old.
- `confidence`: `documented`, the default, or `interpreted` when the page does not say it but
  implies it. An interpreted rule has a `why`, that the route shows.

Texts are in English.

## A file

| Field | What it says |
| --- | --- |
| `images` | The official images, with their registry (`docker.io/library/postgres`). `pattern` reads tags that are unusual. |
| `line_size` | How many numbers name a line of releases: 1 for PostgreSQL 18, 2 for GitLab 18.2. |
| `documented_from`, `reviewed_to` | The oldest version whose upgrade was read, and the newest line whose notes were read. No route starts before the first or goes after the second. |
| `releases` | The newest version of each line, and when it was looked at. |
| `feed` | Where the worker looks for newer ones. |
| `backup` | What to save before every step. |
| `ends` | When the project stops to maintain a line. |

A file without `documented_from` describes a service that is only recognised, because other
applications need it.

## Kinds of rules

`constraints` say which upgrades are possible:

| `kind` | Meaning |
| --- | --- |
| `stops` | No upgrade jumps over the lines `at`. With a `condition`, only some installations need the stop: it is made anyway. |
| `sequence` | One `unit` (`major` or `line`) after the other, `since` and `until` some versions. With `finish`, from the newest patch of the current one. |
| `minimum` | `to` is only reached from `start` or later. |
| `only-from` | `to` is only reached from `lines`. |
| `finish` | `to` is only reached from the newest patch of the current line. |

`actions` are what to do by hand, `before` or `after` a step, or as its `upgrade` when a new tag
is not enough. An action belongs to the step that goes through `at`, or to `every` `step` or
`line`. `variables` are the settings with a new name (`old` and `new`), gone (`old`) or added
(`new`). `condition` says who needs it.

A `command` may hold `<version>` and `<line>`, which the page replaces by the ones of the step
(`8.2.4` and `8.2`), and `<service>` and `<container>`, by the names of the Compose file. The
reader replaces `<user>`, `<database>` and `<volume>`: the page does not know them.

`requires` are the versions of another service that work with this one, and `avoid` the
versions where a route never stops.

## Check the rules again

This fetches every page, politely, and says which quotes are no longer there:

```sh
cd application
mkdir -p /tmp/pages
uv run python -m vps_escales.verify list /tmp/pages | curl --config -
uv run python -m vps_escales.verify check /tmp/pages
```

A quote that is still there does not prove that the rule is right: read the page, then change
`verified_on`. To take a new line of releases, read all of its notes, add what they ask, then
raise `reviewed_to`.
