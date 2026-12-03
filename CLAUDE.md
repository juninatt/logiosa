# Logiosa – project guide

The name is a pun on a well-known levitation charm: the tool lifts the
important log lines above the noise. The command is `logiosa`, with the short
alias `wl`. Documentation uses `wl`.

Architecture and logic decisions are recorded in `DECISIONS.md`.

## 1. Purpose

A Python command-line tool for analysing logs from systems composed of several
cooperating components. Components ("modules") are defined entirely in config.
The tool:

1. **Filters** noise, controlled by short CLI options and named YAML profiles.
2. **Detects** known fault patterns, attributes each one to a module and
   reports them as *findings*, for example a system that reports a healthy
   state while a required component is down.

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
  in an invented example format that does not resemble any real log.
- The leak guard (`tools/leakguard.py`) runs as a pre-commit and a commit-msg
  hook. Generic patterns live in the script; private patterns live in the
  untracked `.leakguard.local` and always apply.

## 3. Language

Everything in the repository is English: code, identifiers, comments,
docstrings, all Markdown files, commit messages, CLI help and output.

## 4. Log format

- The format is **not hard-coded**. A single `format:` spec in config describes
  it as an ordered list of fields: each field has a name and a pattern or a set
  of allowed values, with literals between fields. Fields may be optional;
  `timestamp` and `message` are required and `message` comes last. The spec
  also holds the level mapping, known processes, multi-line rules and
  embedded-level rules.
- All input files are assumed to use the configured format.
- **Strict validation in two passes.** Pass 1 validates every file. If any line
  deviates, nothing is analysed and the tool exits with code 3. The report is
  grouped by problem type and shows, for each: the field, what was expected,
  what was found, an example with file and line number and a caret marker
  under the deviation, and the config key to fix. stdin is buffered to a
  temporary file so it can be read twice.
- **Damaged lines are findings, not format errors:**
  - a line that matches the fields from the start but ends early (even inside
    the timestamp) is a *truncated line*;
  - a line in which a new timestamp starts mid-line is split into a truncated
    fragment and a normal line;
  - garbage or NUL-only lines are *corrupt lines*.
  Any other deviation is a format error.
- **Incomplete input is a critical finding**: a file that cannot be read to the
  end (e.g. a damaged or cut-off gzip file) does not stop the run. Every
  readable log line is analysed, and a critical finding is shown at the top of
  every output; filters and profiles never hide it.
- Unknown level values are format errors. Unknown process names only give a
  warning; their events go to module `unknown`.
- **Multi-line events** (for example Java stack traces or blocks with start and
  end markers) are grouped into one event by config rules.
- **Embedded levels**: some sources log everything at one level and embed the
  real level in the message. Config rules extract it as `effective_level`, and
  level filtering uses `effective_level`.
- **Lines with more than one log level** are classified during validation:
  - covered by an embedded-level rule: expected, the embedded level becomes
    `effective_level`;
  - a new timestamp starts mid-line: a merged line, reported as a finding;
  - anything else (e.g. `INFO` in the level field and `ERROR` in free text):
    listed in `summary` as "lines with more than one log level", with a count
    and examples, so the user can add an embedded-level rule if needed.
- The header always shows the recorded level, i.e. the lowest level present
  ("Recorded: INFO and above"). `-r <level>` states an expectation and the tool
  warns if the log does not match it.

## 5. Modules

Modules, their process names, content patterns that point to them and
per-start version-extraction patterns are all defined in config. Attribution
uses the process name and content patterns, because one component may report
on another. The built-in example config uses invented module names: `core`,
`peripheral`, `frontend`, `agent`, `system`, and `infra` (noise by default).

## 6. Functional requirements

### Findings model

Structure is described as *correct* (the format). Content is described as
*wrong* (known fault patterns) plus rules of the form "if X then Y must hold".

| Level | Source | Examples |
|---|---|---|
| Finding, built in | No config needed | Truncated, split or corrupt lines; incomplete input (critical) |
| Finding, configured | Patterns and rules in config | Transition into an error state (with start, end and duration; transitions only), N starts within a window, a component missing for longer than T seconds, an operational state reported while a required component is down, update errors or unexpected per-start versions |
| Suspicious | Built in and config | ERROR-level events, unknown processes, keywords marked suspicious |

### MVP

1. **Input**: files, directories, globs, zip archives and stdin; gzip handled
   transparently; byte-identical files skipped via a hash; reading is
   streamed. At most 24 hours of logs per run; the tool warns if the input
   spans more.
2. **Event** fields: `timestamp` (tz-aware UTC), `host`, `process`, `pid`,
   `level`, `effective_level`, `thread`, `logger`, `message`, `module`,
   `raw_lines`, `source_file`, `line_no`.
3. **Time**: UTC by default. `--local` / `--utc` win over config `local_time`;
   both together is a usage error (exit 2). Until v1.0.0 local time means
   `Europe/Stockholm`; after v1.0.0 `timezone:` and `--tz` make it
   configurable. One internal zone setting. `zoneinfo` + `tzdata`. The header
   states the zone in use. The repeated autumn hour and the missing spring hour
   give clear errors, never a silent shift. Times without a date (e.g.
   `11:50`) are resolved within the input's time span.
4. **Every run is a specific search.** `filter` is the default command.
   Short flags: `-t` time range, `-m` module, `-g` grep (regex, repeatable),
   `-x` exclude (regex, repeatable), `-l` minimum level, `-r` recorded level,
   `-p` profile (repeatable), `-a` include noise, `-o` output file. Also
   `--levels`, `--process`, `--logger`, `--host`, `--context N`.
   Config defaults: `log_dir` (used when no files are given) and
   `default_profiles` (e.g. `[noise]`). PowerShell tab completion.
5. **Suspicious outside your filter**: after the filtered output, a short
   section always lists suspicious events that the filter hid
   (`--no-suspicious` hides it).
6. **YAML profiles**: named rule sets that can also store whole searches;
   combinable. A built-in default config is layered under the user config
   (`--config`, or the platform user-config directory via `platformdirs`),
   and CLI options are layered on top.
7. **Collapse repetitions**: normalized messages (numbers, UUIDs, IPs, ports,
   timestamps masked) shown once with a count and time range:
   `(×3981, 00:00:07–23:59:51)`.
8. **Output**: colours throughout (dim timestamps, level colours, one fixed
   colour per module, highlighted grep matches, severity colours; configurable
   under `colors:`). `-o file.txt` saves plain text (`--color always` keeps
   ANSI codes). `--plain`, `--json`, `--jsonl`, `--csv`. `NO_COLOR` is
   respected.
   `-o file.html` writes an **interactive, self-contained HTML report**:
   findings first, the suspicious section, coloured lines, expandable
   repetitions and clickable filters. Everything is inlined; the page makes no
   network requests. Reports contain log content and are never committed.
9. **`summary`**: counts per module, process and level; top normalized
   messages; time span; starts and versions per start; validation statistics;
   share of lines removed by each profile.
10. **`findings`**: runs the detectors and prints findings with severity,
    module, time range and evidence events. Thresholds come from config.
11. **Spell aliases** (optional, at most about five, plain aliases listed next
    to their standard command in `--help` and in one README table).

### After v0.1.0

- **`wl ui`**: a local web page for drag and drop of log, gzip and zip files.
  It starts a standard-library server bound to `127.0.0.1`, opens the browser,
  analyses the files with the same engine and shows the same page as the HTML
  report, including the format-validation report. Nothing leaves the machine:
  no uploads, no external scripts or fonts, no network calls.

### After v1.0.0

- Self-learning baseline: template mining, `wl learn` from known-good logs,
  `--novel` for new, rare or unusually frequent templates, `wl mute` /
  `wl flag` feedback stored in the user config. Explainable statistics only,
  no heavy ML dependencies, no network calls, baseline files contain no raw
  log text, and every flag explains why.
- Later: state timeline with durations, metrics export, comparison across
  devices or days, a TUI.

## 7. Tech stack and layout

- Python 3.11+, `pyproject.toml`, `src/` layout, import package
  `logiosa`, console scripts `logiosa` and `wl`.
- uv for development (with `uv.lock`); installable with plain `pip install .`.
- Typer, Rich, PyYAML with pydantic, platformdirs, tzdata.
- Google-style docstrings on all public code in `src/`, enforced by ruff.
- ruff (lint and format), mypy (strict on `src`, `tests` and `tools`),
  pytest with pytest-cov, pre-commit.
- GitHub Actions on Windows until v1.0.0, then Windows, macOS and Linux.
- Cross-platform code from the start: `pathlib`, explicit `encoding="utf-8"`,
  tolerate CRLF.
- No franchise logos, artwork or quotations anywhere in the repository.
- Pipeline of generators: read → validate → parse → group → attribute →
  filter → collapse → output; detectors consume the same stream. No global
  state. Compile each regex once. Target: 100k lines in a few seconds.
- On the development machine Windows Application Control blocks
  `pytest.exe`; run tests with `uv run python -m pytest`.

## 8. Git workflow – mandatory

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
- After milestone 0, work happens on `feat/<short-name>` branches from `main`,
  merged after approval. `main` is never committed to directly.
- Never force-push, never amend or rebase pushed commits, never `--no-verify`.
- Update `CHANGELOG.md` (Keep a Changelog) under `[Unreleased]` for every
  `feat` and `fix`.
- Record architecture and logic decisions in `DECISIONS.md`.
- The user manages GitHub repositories and remotes.

## 9. Milestones

| # | Milestone | Done when |
|---|---|---|
| 0 | Skeleton, tooling, leak guard, CI, docs | CI passes on a trivial test |
| 1 | Example config and synthetic fixtures | A fixture exists for every case in §4 and §6 |
| 2 | `io` (incl. gzip and zip), `model`, field-based format spec and parser, embedded levels | All example-format fixture lines parse correctly, also from a zip |
| 3 | Strict validation report, damaged-line detection, detection of lines with several log levels | A deviating fixture produces the grouped report and exit 3; lines with several log levels are classified as in §4 |
| 4 | Multi-line grouping from config rules | Each multi-line fixture becomes one event |
| 5 | Module attribution from config | Every fixture event gets the expected module |
| 6 | Time handling (incl. local time and DST tests), filters, default `filter` command, profiles, `noise` profile, suspicious section | `wl -p noise` removes the bulk noise |
| 7 | Normalization and collapsing | Repetitions show counts and time ranges |
| 8 | Colours, output formats incl. interactive HTML report, and `summary` | The summary matches §6; the HTML report works offline |
| 9 | Detectors and `findings` | The synthetic reference incident produces every finding type |
| 10 | Documentation, examples, `v0.1.0` | README complete, CHANGELOG updated, tag after approval |
| 11 | `wl ui`: local drag-and-drop web page | Dropped log, gzip and zip files show the same report as the CLI |
| 12 | Spell aliases and hardening from real use | Aliases appear in `--help` and are tested |
| 13 | `v1.0.0`: stable CLI and config; CI on three platforms | All three platforms pass; tag after approval |
| 14 | Configurable time zone | Any IANA zone works; DST tests pass for two zones |
| 15+ | Self-learning baseline | `wl learn` and `--novel` work on the fixtures |
