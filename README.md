# Logiosa

> It's Log-i-**O**-sa, not Log-i-o-**SA**.

A command-line tool that lifts the important lines out of noisy logs.

> **Status:** version 1.0.0. `lo scan` works in the terminal and as an
> HTML report, and `lo ui` in the browser. The changes are in
> [CHANGELOG.md](CHANGELOG.md) and the design decisions in
> [DECISIONS.md](DECISIONS.md).

![The report in lo ui with critical findings, static findings and the
colours of the matches](images/lo-ui-report.jpg)

## Features

- **Log levels.** Every log line's own log level is recognised: a value
  from the `accepted_log_levels` list, such as ERROR, WARN, INFO or DEBUG,
  in square brackets after the first `: `. The `show_log_levels` list picks
  which of them to show.
- **Keyword lists** in `filtering_rules.yaml`. Each matches whole words
  with the same letter case, unless you turn that off for the list:
  - `must_show`: matching log lines are always shown;
  - `show`: matching log lines are shown unless `ignore` also matches
    them;
  - `ignore`: matching log lines are hidden, but never a critical finding
    or a static finding.

  An entry `all: [timeout, "slot 4"]` in any of them matches a log entry
  only when every part stands somewhere in it, on any of its log lines and
  in any order. A part in square brackets, such as `[failed, FAILED]`,
  lists forms of which any one counts.
- **Nothing important is hidden.** Static rules built into the tool are
  always applied, and every run writes a summary of them to
  `static_rules.yaml`. They find log lines with a missing or an invalid log
  level, log lines with an embedded log level, log lines without a readable
  timestamp, interrupted log lines, log files that lack their end, log
  entries longer than a limit, such as a stack trace that never ends
  because `entry_start` no longer matches, and input that could not be
  read to the end, which is always written first.
  For the others, a `critical` flag per rule decides whether they are
  presented as critical findings or static findings; both are always
  shown. If a filter list or flag would have hidden a critical finding or a
  static finding, the report says which. Every shown log line says which
  lists and rules matched it.

## Installation

Requires Python 3.11 or later. Windows is supported.

With [uv](https://docs.astral.sh/uv/):

```
uv tool install git+https://github.com/juninatt/logiosa
```

With pip:

```
pip install git+https://github.com/juninatt/logiosa
```

Both install the command `logiosa` and its short alias `lo`.

## Usage

Put a `filtering_rules.yaml` with your filter lists in the folder you run
the command in, or name it with `--rules`. Next to it, `log_format.yaml`
describes how your log files are written: where the log level and the
timestamp stand, how the first log line of a log entry begins, and which
words recognise the log request that ends the log file of the day the logs
were fetched. Log lines that do not match `entry_start`, such as the lines
of a stack trace, belong to the log entry before them, and the log entry is
decided and shown as a whole.

```
effective_level:
  after: ": "
  brackets: "[]"
timestamp:
  word: 1
entry_start:
  pattern: '\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d'
end_of_file_keywords:
  case_sensitive: true
  keywords: [logs-fetched]
```

Then scan:

```
lo scan logs\*.log.gz
lo scan logs\ --rules C:\rules\filtering_rules.yaml
```

To read only the log lines of a time period, give clock times in UTC with
`--from` and `--to`, or one of them. Both ends are included, and
`--to 09:30` includes all of 09:30:

```
lo scan logs\*.log.gz --from 08:00 --to 09:30
```

To read the result in a browser, write it as an HTML report:

```
lo scan logs\*.log.gz --html report.html
```

The report is one file that fetches nothing, so it opens without a
connection and can be passed on as it is. Within each group the log lines
stand under a heading for each list or rule that matched them, and what
matched is coloured. Each log line shows its line number in the log file,
and under each heading the name of the log file stands where it changes.
The run stands on one line at the top, with when the report was made, the
log files and the time period; a click shows the rule files and the
colours. Each group can be folded away with a click on its heading, which keeps
its counts and lists each of its headings with its counts. Every group is
folded when the report opens, as an overview; in `lo ui` a group you
expanded stays expanded at the next analysis. The search expands a folded
group to show a hit. The search marks the log lines it matches and hides nothing.
With `--html` the terminal shows only incomplete input, the warnings, the
summary and where the report was written.

The output starts with any input that could not be read to the end, the
warnings about `filtering_rules.yaml` and any skipped duplicate files. Then
come the shown log entries in four groups: critical findings, static
findings, findings, and log entries selected only by `show_log_levels`.
Each log entry shows its file and line numbers, what matched it, its
number of matches and any conflict with `ignore`. Each group and the
summary state the flagged log entries, the log entries with a match, and
their matches: the same keyword three times in a stack trace is one
flagged log entry with three matches. Every run also writes
`static_rules.yaml` next to `filtering_rules.yaml`. With a time period,
the summary also counts the critical findings, static findings and other
log entries outside it.

To use the browser instead, start:

```
lo ui
```

It reads the same rule files as `lo scan`, also with `--rules`, and opens a
page in your browser. Drop log files or folders onto the page, or choose
them in a file dialog: they are analysed at once and the report is shown
on the page, the same report as `lo scan --html` writes. Every change of
the files starts a new analysis. Warnings and incomplete input stand at
the top of the page. The fields From and To set a time period, as `--from`
and `--to` do, and Save report downloads the report shown as a file. The
page is served only to your own computer, behind a random key in its
address, and the copies of the dropped files are removed when you stop it
with Ctrl+C.

The keyword lists, `show_log_levels`, the `critical` flags and
`max_lines` can be changed in the fields under Rules. Save rules writes
them to `filtering_rules.yaml`, keeps its comments, and analyses the log
files again; a copy of the file as it was is kept in `rules_history/` next
to it. A change that can make a log entry stop being a critical finding
or a static finding, such as a keyword removed from `must_show` or a higher
`max_lines`, is listed and saved only when
you confirm it, and nothing is saved when the file has changed on disk
since the page read it. `accepted_log_levels` and `log_format.yaml` are
changed in a text editor; they are read again at every analysis.

The buttons Top, Left, Right and Bottom in the heading of Rules move it
above the log files, into a column along either side, or below the
report. It starts at the top, and the choice holds until `lo ui` stops.
In a column, drag the handle between it and the report, or use the arrow
keys on it, to move the border. At the top or the bottom, a click on the
heading Rules folds the section away and shows it again; folded, it still
shows when changes are not saved.

## Development

```
git clone https://github.com/juninatt/logiosa
cd logiosa
uv sync
uv run pre-commit install
```

Checks (the same as CI):

```
uv run ruff check
uv run ruff format --check
uv run mypy
uv run python -m pytest --cov
```

The pre-commit hooks run a leak guard on every commit. To add patterns of
your own that must never be committed, put one regular expression per line in
an untracked `.leakguard.local` file at the repository root.

Keep real logs and real filter lists outside version control: `samples/real/`
and `private/` are ignored for that purpose.

## Licence

[MIT](LICENSE)
