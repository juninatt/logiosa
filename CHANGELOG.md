# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Log entries: the `entry_start` rule in `log_format.yaml` marks where a log
  entry begins, and the log lines after it, such as a stack trace, belong
  to it. Each log entry is decided and shown as a whole, with its place as
  a range such as `a.log:8-11`.
- An all rule, `all: [part, part, ...]`, in `must_show`, `show` or
  `ignore` matches a log entry only when every part matches somewhere in
  it; a part in square brackets lists forms of which any one counts. The
  fields of `lo ui` show and save it as one line, `all: part, part`.
- The static rule `long_log_entry` finds a log entry with more log lines
  than its `max_lines` limit in `filtering_rules.yaml`, 200 when it is
  missing.
- The HTML report can collapse a log entry to its first log line and the
  log lines with a match; every log entry is expanded when the report
  opens, and the search expands a log entry to show a hit.
- `lo ui` has fields for the keyword lists, `show_log_levels`, the
  `critical` flags and `max_lines`, with Save rules and Undo changes.
- `lo ui` moves the Rules section to the top, a column on the left or
  right, or the bottom with the buttons in its heading; it starts at the
  top.
- `lo ui` has a handle that moves the border between the Rules column and
  the report.
- The Rules section of `lo ui` can be folded at the top or the bottom of
  the page.
- `lo ui` can save the rules to `filtering_rules.yaml`: only the changed
  values are written, its comments and groups are kept, and a copy of the
  file as it was is kept in `rules_history/` next to it. Nothing is saved
  when the file has changed on disk, and a change that can make a log entry
  stop being a critical finding or a static finding is saved only after
  confirmation.

### Changed

- Every group of the HTML report, critical findings and static findings
  too, can be folded away with a click on its heading; every group is
  folded when the report opens, and in `lo ui` a group the user expanded
  stays expanded at the next analysis.
- The run details at the top of the HTML report stand on one line: when
  it was made, the log files and the time period; the rule files and the
  colours show after a click.
- A folded group in the HTML report lists each of its headings with its
  log entries and matches.
- Each log line in the HTML report shows its line number in the log file,
  and the name of the log file stands where the log file changes under a
  heading.
- The summary states the log lines and the log entries read, and the count
  outside the time period counts log entries.
- Each group and the summary state the flagged log entries, the log entries
  with at least one match, and their matches; in the terminal each shown
  log entry states its number of matches, and each value matched more than
  once its count.
- The list `log_request` in `log_format.yaml` is renamed
  `end_of_file_keywords`. The old name is still read, with a warning.

## [1.0.0] - 2026-12-14

### Added

- Project skeleton with the `logiosa` command, its short alias `lo`, and a
  `--version` option.
- Leak guard pre-commit hooks that block secrets, log files and private
  patterns in files and commit messages.
- Continuous integration on Windows with ruff, mypy and pytest.
- Streamed reading of log files, directories and wildcard patterns, tolerant of
  Windows line endings and invalid UTF-8.
- Gzip-compressed log files are read directly, recognised by their content.
  A damaged or incomplete gzip file is read as far as possible and reported.
- Zip archives are read file by file without unpacking them to disk; damaged,
  incomplete or encrypted files inside are reported and the rest is read.
- Files with byte-identical content are read once; the copies are reported.
- `filtering_rules.yaml` is read and checked: the `must_show`, `show` and
  `ignore` keyword lists, each with its own `case_sensitive` setting and with
  groups of keywords in square brackets; the `accepted_log_levels` and
  `show_log_levels` lists; and a `critical` flag for each static rule. Each
  keyword list can also match keywords as part of other words with
  `match_part_of_words`. Every mistake in the file is named and stops the
  run; a missing `case_sensitive` setting or `critical`
  flag gives a warning, and a static rule without the flag is critical.
- `log_format.yaml`, next to `filtering_rules.yaml`, describes the log
  format: the rule that finds the effective log level and the rule that says
  where the timestamp stands.
- The effective log level of every log line is found. Static rules find log
  lines with a missing log level, with an invalid log level, and with an
  embedded log level as a whole word in any letter case, outside the
  brackets where the effective log level belongs.
- The timestamp of every log line is read in UTC from the word that the
  `timestamp` rule in `log_format.yaml` names. The static rule
  `invalid_timestamp` finds log lines whose timestamp is missing or cannot
  be read.
- The static rule `interrupted_log_line` finds a log line with a second
  timestamp of the same form later on it, with bytes that are not valid
  UTF-8 or NUL bytes, or that is the last of its file without a line ending.
- The static rule `missing_end_of_file` finds a log file that neither ends
  with the log request, recognised by the `log_request` list in
  `log_format.yaml`, nor reaches 23:55 UTC. It is shown on the last log line
  of the file, whatever the time period.
- `lo scan --html report.html` writes the report as one self-contained HTML
  file that fetches nothing. Within each group the log lines stand under a
  heading per list or static rule and value, what matched is coloured, an
  `ignore` keyword is struck through, and a search marks log lines without
  hiding any. Each group stands on a card with a border and a count in the
  colour of its matches, under an indigo title bar, and the search stays
  at the top while scrolling. The terminal then shows only incomplete
  input, warnings, the summary and where the report was written.
- A value in `show_log_levels` that is not in `accepted_log_levels`, such as
  `WARNING` when the accepted value is `WARN`, gives a warning, because it
  selects no log line.
- `lo ui` opens a page in the browser, served only to this computer: on
  127.0.0.1, on a free port, behind a random key in the address. Log files
  and folders dropped onto the page, or chosen in a file dialog, are
  analysed at once with the same code as `lo scan`, and the report is
  shown on the page. Warnings, incomplete input and files that could not
  be added stand at the top; the files not added stay there until the
  next files are dropped or chosen. The rule files are read again at
  every analysis. The page has the same look as the HTML report, and the
  values in the rules table have the colours of their matches in the
  report. The fields From and To set a
  time period, and Save report downloads the report shown, named after the
  time of the analysis. Ctrl+C stops it and removes the copies of the
  dropped files.
- `lo scan --from` and `--to` read only the log lines of a time period, given
  as clock times in UTC. The summary counts the critical findings, static
  findings and other log lines outside it.
- Each log line is decided shown or hidden by the filter lists and the
  static rules, with every match and every conflict with `ignore` stated.
  Critical findings and static findings are always shown.
- `lo scan` reads log files with the filter lists in `filtering_rules.yaml`
  (from the current folder or `--rules`) and writes incomplete input, the
  warnings, skipped files and the shown log lines in four groups, each log
  line with what matched it. Every run writes `static_rules.yaml` next to
  `filtering_rules.yaml`.

### Changed

- Renamed the project from `wingardium-logiosa` to `logiosa`: the package,
  the import package and the repository. The `wingardium-logiosa` command is
  gone; use `logiosa` or `lo`.

### Fixed

- Raise the minimum versions of `typer` (0.13) and `pyyaml` (6.0.1): the
  previous minimums failed with current `click` and on Python 3.12.

[Unreleased]: https://github.com/juninatt/logiosa/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/juninatt/logiosa/releases/tag/v1.0.0
