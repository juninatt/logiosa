# Logiosa – project guide

The name is a pun on a well-known levitation charm: the tool lifts the
important log lines above the noise. The command is `logiosa`, with the short
alias `lo`. Documentation uses `lo`.

Architecture and logic decisions are recorded in `DECISIONS.md`.

## 1. Purpose

A Python command-line tool that lifts the important log lines out of noisy
logs. Version 1 starts with:

1. **Log levels.** The log level of every log line is identified and can be
   filtered on.
2. **Filter lists.** Lists in `filtering_rules.yaml` decide which log lines
   are shown: `must_show`, `show`, `ignore`, `accepted_log_levels` and
   `show_log_levels`.

Nothing that is not required for version 1 is kept in the repository:
no code, requirements, docs or notes for later features.

Requirements and terms are local working documents in the untracked `docs/`
folder and are never committed. Architecture and logic decisions are in
`DECISIONS.md`.

## 2. Confidentiality (absolute rule)

The repository is public. Nothing derived from real logs is ever committed: no
excerpts (anonymized or not), no vendor, customer, product or model names, no
real process, class or logger names, versions, device ids, hostnames or
incident dates. This applies to files, commit messages, branch names, issues
and pull requests.

- Real logs live in `samples/real/` and real filter lists in `private/`.
  Both are outside version control.
- Private project notes live in the untracked `CLAUDE.local.md`.
- Committed fixtures are hand-written synthetic lines with invented vocabulary,
  that do not resemble any real log.
- The leak guard (`tools/leakguard.py`) runs as a pre-commit and a commit-msg
  hook. Generic patterns live in the script; private patterns live in the
  untracked `.leakguard.local` and always apply.

## 3. Language

Everything in the repository is English: code, identifiers, comments,
docstrings, all Markdown files, commit messages, CLI help and output.

## 4. Behaviour now

- **Input:** log files, plain or gzip, directories and wildcard patterns.
  Zip archives are read too, and byte-identical files are read once
  (`src/logiosa/io.py`). A file that cannot be read to the end is
  incomplete input, a static finding (D-014).
- **Log entries:** the `entry_start` rule in `log_format.yaml` is a
  regular expression matched at the start of a log line; a log line it
  matches begins a log entry and every other log line, such as a line of a
  stack trace, belongs to the log entry before it. Without it every log
  line is a log entry of its own, with a warning. Everything below decides
  whole log entries: log level and timestamp from the first log line,
  keywords and embedded log levels in every log line (`src/logiosa/entries.py`,
  D-023).
- **Log level:** the effective log level, the log line's own log level, stands
  in square brackets directly after the first `: ` on the log line. Only
  the values in the `accepted_log_levels` list, such as ERROR, WARN, INFO
  and DEBUG, are effective log levels. A log line without `: ` takes the
  first brackets with an accepted value. The rule that finds the effective
  log level lives in `log_format.yaml`, next to `filtering_rules.yaml`
  (D-019).
- **Timestamp:** the first word of the log line, in ISO 8601 with a date
  and a time of day, read in UTC (`src/logiosa/timestamps.py`). A
  timestamp without a time zone is read as UTC. Which word holds it is the
  `timestamp` rule in `log_format.yaml`.
- **Log level filtering:** the `show_log_levels` list selects which
  effective log levels are shown; an empty list selects none. It works
  independently of the keyword lists: a log line it selects is shown even
  when `ignore` matches it, and the conflict is stated.
- **Keyword lists**, matched anywhere on the log line except a found
  effective log level. Each list has a `case_sensitive` setting (missing:
  case-sensitive, with a warning) and a `match_part_of_words` setting
  (missing: off, so whole words only). `accepted_log_levels` and
  `show_log_levels` are always case-sensitive.
- **Every shown log line** states each list and static rule that matched
  it, with the value (`src/logiosa/filtering.py`).
  - `must_show`: the log line is a critical finding and is always shown;
  - `show`: the log line is a finding and is shown unless `ignore` matches
    it;
  - `ignore`: the log line is hidden, except a critical finding, a static
    finding or a log line that `show_log_levels` selects.
  - An all rule, `all: [part, part, ...]`, in any of the three lists acts
    as a keyword of its list that matches only when every part matches
    somewhere in the log entry; a part in square brackets is a group of
    forms of which any one counts (D-026).

- **Command:** `lo scan` takes the input and reads `filtering_rules.yaml`
  from the current folder or from `--rules`, and `log_format.yaml` from the
  same folder; a missing file stops the run.
  Output order: incomplete input, warnings, skipped files, then the groups
  critical findings, static findings, findings and "selected by
  show_log_levels", then a summary; each group and the summary state the
  flagged log entries and their matches (`src/logiosa/scan.py`,
  `src/logiosa/report.py`). `static_rules.yaml` is written next to
  `filtering_rules.yaml` on every run (`src/logiosa/static_rules.py`).
  Incomplete input has no `critical` flag: it is always written first.
- **HTML report:** `lo scan --html report.html` writes the same content as
  one self-contained HTML file, each log line under every heading of a list
  or static rule it matches, across the groups; the terminal then shows
  only incomplete input, warnings and the summary
  (`src/logiosa/html_report.py`, D-021); the page of `lo ui` shares its
  look (`src/logiosa/web_style.py`).
- **`lo ui`:** a local web server on 127.0.0.1, on a free port, that
  answers only requests with its random key and its own `Host`; it reads
  `filtering_rules.yaml` and `log_format.yaml` again on every analysis and
  page load. Dropped log files are kept in a temporary folder removed at
  stop and analysed together at every change; the fields From and To set
  the time period, and Save report downloads the report shown, never
  during an analysis. The buttons Top, Left, Right and Bottom move the
  Rules section, a handle moves the border of its column, and at the top
  or the bottom a click on its heading folds it; it starts at the top,
  40 % wide and expanded, and the choice holds until the server stops
  (`src/logiosa/ui.py`, `ui_workspace.py`, `ui_page.py`, D-022).
- **Dynamic mode:** the keyword lists, `show_log_levels`, the `critical`
  flags and `max_lines` are changed in fields on the page of `lo ui`. Save
  rules writes only the changed values to `filtering_rules.yaml` with
  ruamel.yaml, keeping its comments, after a copy of the file as it was is
  kept in `rules_history/`, and analyses again. It writes nothing when the
  file changed on disk since the page read it or a field holds a mistake,
  and a change that can make a log entry stop being a critical finding or
  a static finding is
  written only after confirmation (`src/logiosa/rules_form.py`, D-025).
- **Time period:** `lo scan --from 08:00 --to 09:30` reads only the log
  lines whose time of day in UTC lies inside it; both ends are included,
  and `--to` covers the whole of the last unit written
  (`src/logiosa/period.py`). The summary counts the critical findings,
  static findings and other log lines outside it (D-017).

## 5. Critical findings and static findings (D-015)

Critical findings and static findings are shown **always**.

- The **static rules** are built into the tool, which writes a summary of
  them to `static_rules.yaml`, next to `filtering_rules.yaml`, on every
  run. They find an invalid log level (an attempt at a log level where the
  effective log level belongs, such as `[NOTICE]`, `[error]`, `INFO` or
  `NOTICE` without brackets); a missing log level (no effective log level
  and nothing that looks like one, such as `quillon: ready`); a log line
  that contains
  a value from `accepted_log_levels` as a whole word, in any letter case,
  anywhere except in the brackets where the effective log level belongs; a
  log line whose timestamp is missing or cannot be read; an interrupted log
  line (a second timestamp of the same form later on the log line, broken
  bytes, or a last log line without a line ending, D-018); a log file
  that lacks its end, found on its last log line and shown whatever the
  time period (D-020); a log entry with more log lines than the
  `max_lines` limit of `long_log_entry`, 200 when it is missing (D-023);
  and incomplete input.
- Each static rule except incomplete input has a `critical` flag in
  `filtering_rules.yaml`. When it is missing, the rule is critical and the
  tool warns. Incomplete input is always written first.
- **Critical findings** are the log lines that the `must_show` list
  matches and the log lines found by a static rule with the flag set. A
  log line with log level ERROR is not a critical finding by itself.
- **Static findings** are the log lines found by a static rule without
  the flag.
- Nothing can hide them: no filter list and no flag typed on the command
  line. The only exception is the time period (`--from`, `--to`), which
  decides which log lines are read; the summary always counts the
  critical findings and static findings outside it (D-017). A log line
  without a readable timestamp is never outside it.
- When a filter list or a flag would have hidden one, it is shown anyway
  and the report states the conflict and which list or flag caused it.
  The same holds when `show_log_levels` shows a log line that `ignore`
  matches.
- Every mechanism that selects or hides log lines must be checked against
  this rule, and gets a case in `tests/test_always_shown.py`, which
  runs in CI.

## 6. Tech stack and layout

- Python 3.11+, `pyproject.toml`, `src/` layout, import package
  `logiosa`, console scripts `logiosa` and `lo`.
- uv for development (with `uv.lock`); installable with plain `pip install .`.
- Typer, Rich, PyYAML with pydantic.
- Google-style docstrings on all public code in `src/`, enforced by ruff.
- ruff (lint and format), mypy (strict on `src`, `tests` and `tools`),
  pytest with pytest-cov, pre-commit.
- GitHub Actions on Windows.
- Cross-platform code from the start: `pathlib`, explicit `encoding="utf-8"`,
  tolerate CRLF.
- No franchise logos, artwork or quotations anywhere in the repository.
- Pipeline of generators: read → identify the log level → match the keyword
  lists → filter → output. No global state. Compile each regex once.
  Target: 100k log lines in a few seconds.
- On the development machine Windows Application Control blocks
  `pytest.exe`; run tests with `uv run python -m pytest`.

## 7. Git workflow – mandatory

Nothing is committed, pushed, tagged, merged or rebased without the user's
explicit approval in the conversation. An approval covers only the action that
was shown.

For every commit:

1. Make one focused change.
2. Run `ruff check`, `ruff format --check`, `mypy` and `pytest`; all must pass.
3. Show `git status`, a diff summary (the full diff if short), the test results
   and the proposed commit message.
4. Wait for an explicit "ok" or "ja". Ask separately before every push.

Conventions:

- Conventional Commits **with a scope**, e.g.
  `feat(filtering): identify the effective log level`. Subject ≤ 72
  characters, imperative mood, no trailing period.
- The body is a bullet list using `-` that explains *why*.
- Each commit leaves the repository working with tests passing.
- Work happens on `feat/<short-name>` branches from `main`,
  merged after approval. `main` is never committed to directly.
- Never force-push, never amend or rebase pushed commits, never `--no-verify`.
- Update `CHANGELOG.md` (Keep a Changelog) under `[Unreleased]` for every
  `feat` and `fix`.
- Record architecture and logic decisions in `DECISIONS.md`.
- The user manages GitHub repositories and remotes.
