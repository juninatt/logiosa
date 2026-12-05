# Logiosa – project guide

The name is a pun on a well-known levitation charm: the tool lifts the
important log lines above the noise. The command is `logiosa`, with the short
alias `wl`. Documentation uses `wl`.

Architecture and logic decisions are recorded in `DECISIONS.md`.

## 1. Purpose

A Python command-line tool that lifts the important log lines out of noisy
logs. The scope was cut back on 2026-12-04 to what comes first:

1. **Log levels.** The log level of every log line is identified and can be
   filtered on.
2. **Keyword lists.** Three lists of keywords in config decide which log
   lines are shown: critical finding, finding and ignore.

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

- Real logs live in `samples/real/` and real config in `private/` or the user
  config directory. Both are outside version control.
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
  incomplete input, a critical finding (D-014).
- **Log level:** the config lists the allowed log level values exactly and
  case-sensitively. The log line's own log level, the effective_level, is
  identified on every log line; any other log level value on the same log
  line is an embedded_level. A log line with more than one log level can be
  identified and extracted. A log line without a log level is always an
  error.
- **Log level filtering:** a setting of its own, independent of the keyword
  lists: no filtering, or one or more log levels chosen from the allowed
  log level values. A log line whose log level the filter selects is shown
  whatever the keyword lists match.
- **Keyword lists**, matched anywhere on the log line except the
  effective_level, regardless of letter case:
  - critical finding: the log line is always shown;
  - finding: the log line is shown unless the ignore list matches it;
  - ignore: the log line is hidden, except when the critical finding list
    matches it or the log level filter selects it.

## 5. Critical findings (D-015)

Critical findings are shown **always**. They come in two parts: the
critical finding list (log lines that a keyword in it matches) and the
built-in critical findings (log lines without a log level, and incomplete
input). A log line with log level ERROR is a critical finding only when the
critical finding list matches it.

- Nothing can hide a critical finding: no config, no ignore list, no filter
  and no flag typed on the command line.
- When a setting or a flag would have hidden a critical finding, it is shown
  anyway and the report states the conflict and which setting or flag
  caused it.
- Every mechanism that selects or hides log lines must be checked against
  this rule, and gets a case in `tests/test_critical_findings.py`, which
  runs in CI.

## 6. Tech stack and layout

- Python 3.11+, `pyproject.toml`, `src/` layout, import package
  `logiosa`, console scripts `logiosa` and `wl`.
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
  `feat(parsing): extract embedded levels`. Subject ≤ 72 characters,
  imperative mood, no trailing period.
- The body is a bullet list using `-` that explains *why*.
- Each commit leaves the repository working with tests passing.
- Work happens on `feat/<short-name>` branches from `main`,
  merged after approval. `main` is never committed to directly.
- Never force-push, never amend or rebase pushed commits, never `--no-verify`.
- Update `CHANGELOG.md` (Keep a Changelog) under `[Unreleased]` for every
  `feat` and `fix`.
- Record architecture and logic decisions in `DECISIONS.md`.
- The user manages GitHub repositories and remotes.
