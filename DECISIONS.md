# Decisions

Architecture and logic decisions, oldest first. Each entry states the
decision, why it was made and its consequences. Changes to decisions about
architecture, design, logic and purpose are kept as dated "Changed" notes,
so they can be traced back. Details such as specific filtering rules are
described as they stand now, without history.

Only decisions that apply to version 1 are kept. Decisions about features
that were dropped or moved to a later version were removed; their ids are
not reused.

## D-009 Streaming generator pipeline (2026-12-02)

**Decision:** read → identify the log level → match the keyword lists →
filter → output, as generators. No global state; nothing raises on
unexpected input.

**Consequences:** Memory use stays flat; each stage is testable in isolation.

**Changed (2026-12-04):** the stages were cut back with the scope.

## D-011 Platform support (2026-12-02)

**Decision:** Windows is supported. Code is written cross-platform:
`pathlib`, explicit `encoding="utf-8"`, and Windows line endings are
tolerated.

## D-012 Tooling (2026-12-02)

**Decision:** uv for development, hatchling as build backend (plain
`pip install .` works), Typer, Rich, PyYAML with pydantic.

**Changed (2026-12-05):** platformdirs was dropped; where
`filtering_rules.yaml` is read from is not decided yet.

**Changed (2026-12-06):** `filtering_rules.yaml` is read from the folder the
command runs in, or from the file that `--rules` names.

## D-014 Incomplete input is a static finding, not a stop (2026-12-03)

**Decision:** When a file cannot be read to the end, for example a gzip file
that is damaged or was copied while it was still being written, every log line
that can be read is still analysed. The missing part is reported as a static
finding, shown in every output and never hidden.

**Why:** An incomplete log may be all there is to investigate, so the analysis
must not stop. Results from incomplete input can mislead, so the reader must
see at once that part of the input is missing.

**Changed (2026-12-05):** incomplete input was a critical finding; it is now
a static finding (D-015).

**Changed (2026-12-06):** incomplete input is written before everything else,
under its own heading, and has no `critical` flag.

## D-015 Critical findings and static findings are always shown (2026-12-03)

**Decision:** Critical findings and static findings are reported in every
run, whatever the filter lists or the flags.

- **Static rules** are built into the tool and need no keyword. On every
  run the tool writes a summary of them to `static_rules.yaml`, next to
  `filtering_rules.yaml`. They find a log line with a missing log level, a
  log line with an invalid log level, a log line with an embedded log
  level, a log line whose timestamp is missing or cannot be read (D-016),
  an interrupted log line (D-018), a log file that lacks its end (D-020),
  and incomplete input (D-014). Each except
  incomplete input has a `critical` flag in `filtering_rules.yaml`; without
  it the rule is critical and the tool warns. Incomplete input is always
  written first.
- **Critical findings:** the log lines that a keyword in the `must_show`
  list matches, and the log lines found by a static rule with the flag
  set. A log line whose log level is ERROR is not a critical finding by
  itself.
- **Static findings:** the log lines found by a static rule without the
  flag.

Nothing can hide them: not a filter list, the `ignore` list or a flag typed
on the command line. The only exception is the time period (D-017). When a filter list or a flag would have hidden one, it
is shown anyway, and the report states that there is a conflict and which
list or flag caused it. A log line stops being a critical finding only when
its keyword is removed from `must_show` or the `critical` flag of its static
rule is cleared; a static finding is still always shown.

**Why:** The tool exists to find what went wrong. A filter list or flag
written for one purpose can hide something by mistake that nobody foresaw
when it was written. A report that silently leaves out something the user
asked to always see cannot be trusted, which makes the tool pointless.

**Consequences:**

- Every mechanism that selects or hides log lines is checked against this
  rule when it is built, and gets a case in
  `tests/test_always_shown.py`, which runs in CI.

**Changed (2026-12-04):** the log lines that are always shown were cut back
with the scope. ERROR log lines are no longer always shown by themselves.

**Changed (2026-12-05):** "critical findings" covered everything that is
always shown. It now means only log lines that the `critical_findings` list
matches; what the tool finds without a keyword is a static finding.

**Changed (2026-12-06):** the lists were renamed so that their names say
what they do: `critical_findings` became `must_show` and `findings` became
`show`. "Finding" now names a result, not a list. The built-in list became
the static rules, which are code rather than keywords.

**Changed (2026-12-06):** critical findings were only log lines that
`must_show` matches. A `critical` flag per static rule now also puts that
rule's log lines among the critical findings, with critical as the default
when the flag is missing, so nothing new is presented as less serious by
mistake. The values that count as log levels moved into the
`accepted_log_levels` list, and `log_levels` became `show_log_levels`.

**Changed (2026-12-06):** a conflict is now also stated when
`show_log_levels` shows a log line that `ignore` matches, not only for
critical findings and static findings. The rule for log lines without a log
level was split into a missing and an invalid log level, each with its own
`critical` flag. Incomplete input lost its flag: it is always written before
everything else.

## D-016 The timestamp is read in UTC, and a broken one is a static finding (2026-12-06)

**Decision:** The timestamp of a log line is the word that the `timestamp`
rule in `log_format.yaml` (D-019) names, the first word in the log files at
hand, written in ISO 8601 with a date and a time of day. The time zone in
the timestamp is used; a timestamp without one is read as UTC. A log line
whose timestamp is missing or cannot be read is found by the static rule
`invalid_timestamp`, which has a `critical` flag like the other static
rules.

**Why:** The log files are written in UTC, so no time zone needs to be
guessed. A broken timestamp means the log format is broken, as with a
missing log level, so it must be seen.

**Consequences:**

- Every log line is checked for a timestamp on every run, with or without
  a time period.
- Test fixtures start with an invented timestamp, or they become static
  findings.

## D-017 The time period decides which log lines are read (2026-12-06)

**Decision:** `lo scan --from` and `--to` take clock times in UTC, such as
`08:00`, `08:00:30` or `08:00:30.250000`, compared with the time of day in
each log line's timestamp. Both ends are included, and `--to` covers the
whole of the last unit written: `--to 09:30` includes up to
09:30:59.999999. Either may be given alone; a `--from` later than `--to`
stops the run. A log line outside the time period is not shown, not even a
critical finding or a static finding, but the summary always counts the
critical findings, static findings and other log lines outside it. A log
line without a readable timestamp is never outside.

**Why:** Every log file covers a single day, so a date would only repeat
what the file states. A time period that still showed every critical
finding of the day could not narrow down the log lines one most often
needs to narrow down. The time period is treated like choosing which log
files to scan, and the counts keep anything from disappearing without
notice.

**Consequences:**

- The time period is the only exception to D-015.
- Log files from several days in one run are not handled yet: only the
  time of day is compared.

## D-018 Three signs of an interrupted log line (2026-12-06)

**Decision:** The static rule `interrupted_log_line` finds a log line with
any of three signs, each stated on the `matched:` line:

- `second timestamp`: a timestamp of the same form as the log line's own
  stands later on it, so the log line was cut off and the next one was
  written on after it;
- `broken bytes`: the log line holds bytes that are not valid UTF-8, or NUL
  bytes;
- `no line ending`: the last log line of a file has no line ending.

**Why:** Each sign is certain and needs no setting: none of them occurs in
a complete log file. The form is compared, not just any timestamp, so a
date written in a message, such as an expiry date, does not count. Broken
bytes used to be replaced without notice when the file was read.

**Consequences:**

- A file copied while it is still being written gets `no line ending` on
  its last log line.
- A log file that lacks its end, without any interrupted log line, is
  found by D-020.

## D-019 The log format is described in log_format.yaml (2026-12-06)

**Decision:** The rules that describe how the log files are written, the
`effective_level` rule and the `timestamp` rule, are kept in
`log_format.yaml`, in the same folder as `filtering_rules.yaml`, also when
that folder is given with `--rules`. A missing `log_format.yaml` stops the
run with its full path. The `critical` flags of the static rules stay in
`filtering_rules.yaml`.

**Why:** `filtering_rules.yaml` says what the user wants to see and changes
often. The log format changes only when the system that writes the logs
changes, and one log format can serve several sets of filter lists.

**Consequences:**

- A `filtering_rules.yaml` that still holds `effective_level` or
  `timestamp` stops the run; the two sections move to `log_format.yaml`.

## D-020 A log file that lacks its end is a static finding (2026-12-06)

**Decision:** A log file covers a single day and ends either with the log
request that fetched the logs, or at the end of the day. It ends with the
log request when a log line that the `end_of_file_keywords` list in
`log_format.yaml` matches has a timestamp at most 60 seconds before the last
timestamp of the file. It reaches the end of the day when its last
timestamp is 23:55:00 UTC or later. A log file that ends neither way is
found by the static rule `missing_end_of_file`, on its last log line, and
is shown whatever the time period. Each log file is checked on its own.

**Why:** A log file that stops early means that log lines are missing.
Something is written at least every 5 minutes, also at night. The words of
the log request belong to the system that writes the logs, so they stand in
`log_format.yaml`, never in the code. The finding belongs to the file, not
to a time of day, so a time period must not hide it.

**Consequences:**

- A log file without any readable timestamp is not checked; its log lines
  are found by `invalid_timestamp`.
- An empty `end_of_file_keywords` list means that the newest log file always gets
  the finding.
- Comparing several log files by their timestamps comes later.

## D-021 The HTML report groups log lines by what made them shown (2026-12-06)

**Decision:** `lo scan --html <file>` writes one self-contained HTML file
with the same content as the terminal output, in the same order, after a
header with the run, the log files, the rule files and any time period.
Each log line is one line. Within each group it stands under a heading for
each list or static rule and value that matched it, such as
`must_show: TimeOut (2)`, and each heading stands in the group of its list
or static rule: `must_show` in critical findings, a static rule by its
`critical` flag, `show` in findings and `show_log_levels` in its own group.
A log line therefore stands in every group and under every heading it
matches. What matched is coloured; an `ignore` keyword is struck through.
Warnings and incomplete input cannot be folded away, and the search only
marks log lines. With `--html` the
terminal shows incomplete input, warnings, the summary and the full path of
the report.

**Why:** The logs are confidential, so the report must never fetch anything
and must be possible to pass on as it is. Several lines per log line give
too much text; the heading says why a log line is shown and the colour says
exactly what matched. Nothing is missed by reading only one group or one
heading. A search or a folded group must never hide a critical finding.

**Consequences:**

- A `show` keyword that `ignore` cancels is not a finding and gets no
  heading; the log line stands under the headings that show it.
- The group counts in the report count the log lines in each group, so a
  log line may count in several; the summary counts each log line once, as
  in the terminal, and says so.
- The report holds every shown log line of the run in memory while it is
  written.

**Changed (2026-12-15):** Each of the four groups, critical findings and
static findings too, can be folded away with a click on its heading. Every
group is expanded when the report opens, its heading keeps its counts, and
the search expands a folded group to show a hit. Before, critical findings
and static findings could not be folded away. The user decided it: a long
group can be put away to reach the next one, and a group is folded only by
the user's own click in an open report, never in the file.

**Changed (2026-12-16):** Every group is folded when the report opens, in
`lo ui` and in the HTML file, so the report starts as an overview. A folded
group lists each of its headings with its log entries and matches, so every
critical finding and static finding is still seen as a count and a heading,
and one click shows its log lines. In `lo ui` the report frame tells the
page which groups are expanded, and the page gives them back at the next
analysis, until the page is reloaded. The user decided it ("B: All
folded"), knowing that no log line of a critical finding is seen before a
click.


## D-022 lo ui is a local web server behind a random key (2026-12-09)

**Decision:** `lo ui` starts a web server in the tool itself that answers
only on 127.0.0.1, on a free port it picks itself, and opens its page in
the default browser. Every address starts with a random key of 32 bytes,
and the server answers only requests that carry the key and name
`127.0.0.1:<port>` in their `Host` header; everything else gets 404. The
server analyses with the same code as `lo scan` and reads
`filtering_rules.yaml` and `log_format.yaml` again for every analysis and
page load. The page shows the rules but does not change them in version 1.
Ctrl+C stops the server.

**Why:** The logs are confidential and must never leave the computer. One
implementation of the rules means that critical findings and static
findings are always shown in the browser too. The key keeps other web
pages and other programs on the computer from using the server, and the
`Host` check keeps a web page that points its own name at 127.0.0.1 out.
A free port never collides with another program. Reading the rule files
again lets a change saved in a text editor apply without losing the log
files dropped onto the page.

**Consequences:**

- The address changes on every start, so it cannot be bookmarked.
- A mistake in a rule file is shown on the page and stops no server.
- The server is built on Python's own `http.server`; no web framework is
  needed.
- Dropped log files are copied into a temporary folder that is removed when
  the server stops; the report names them as they were dropped, never by
  the copy's path.
- The report is shown in a frame without access to the page, filled with
  the report's own HTML, so it works the same as the file `lo scan --html`
  writes.

## D-023 Log lines are joined into log entries by entry_start (2026-12-15)

**Decision:** A log entry is the first log line of a message and every
continuation line after it, such as the lines of a stack trace. The
`entry_start` rule in `log_format.yaml` holds a regular expression matched
at the start of each log line; a log line it matches begins a log entry,
and every other log line belongs to the log entry before it. Log lines
before the first match in a file form a log entry of their own. Every
mechanism that selects or hides decides whole log entries:

- the effective log level and the timestamp are read from the first log
  line, and only the first log line is checked by `missing_log_level`,
  `invalid_log_level` and `invalid_timestamp`;
- the keyword lists, the `end_of_file_keywords` list and `embedded_log_level`
  search every log line of the log entry;
- `interrupted_log_line` checks every log line, and a timestamp of the
  form of the first log line anywhere on a continuation line counts as a
  second timestamp;
- `show_log_levels` and the time period go by the first log line, so a log
  entry is read whole or not at all;
- `missing_end_of_file` is checked on the last log entry of a file.

A log entry is shown with all its log lines and its place as a range, such
as `a.log:8-11`; the terminal writes each continuation line after `    | `.
In the HTML report the user can collapse a log entry to its first log line
and the log lines with a match: a coloured match, broken bytes or a
missing line ending. Every log entry is expanded when the report opens.
The summary states the log lines and the log entries read. Each group and
the summary state the flagged log entries, the log entries with at least
one match, and their matches: each place a keyword, a static rule or
`show_log_levels` matches, so the same keyword three times in one log entry
is three matches. A log entry counts once, in the first group it belongs
to, with all its matches. Each shown log entry states its number of
matches.

**Why:** A stack trace is one message. Read line by line, every
continuation line lacks a timestamp and a log level and would be a static
finding, and a keyword in a "Caused by" line would lift only that line, out
of its context. Format changes are not detected as such: they are seen when
the report is read, and a log entry that grows far beyond a stack trace is
found by `long_log_entry`.

The static rule `long_log_entry` finds a log entry with more log lines
than its limit, `max_lines` under `long_log_entry` in
`filtering_rules.yaml`, 200 when it is missing; it has a `critical` flag
like the other static rules.

**Consequences:**

- A log format that changes so that `entry_start` no longer matches joins
  every following log line into one log entry, which `long_log_entry`
  finds; the run does not stop.
- Without `entry_start` every log line is a log entry of its own and a
  warning says so, so `log_format.yaml` files written for version 1.0.0
  keep working.
- A continuation line that holds a timestamp of the same form, such as a
  message quoting a time, is found as an interrupted log line.
- A whole stack trace is held in memory while it is decided.

**Changed (2026-12-15):** In the HTML report the number of matches beside
each log entry is replaced by the line number of each log line in the log
file, with the name of the log file where it changes under a heading, so a
log line can be found in the original file. The terminal still writes
`matches: N` per log entry.

## D-024 The list of the log request is named end_of_file_keywords (2026-12-15)

**Decision:** The keyword list in `log_format.yaml` that recognises the log
request, which ends the log file of the day the logs were fetched, is named
`end_of_file_keywords`. Its name in version 1.0.0, `log_request`, is still
read, with a warning that names the new one. A file with both names stops
the run.

**Why:** The list is used to tell whether a log file has its end, which
`missing_end_of_file` checks. "File" rather than "log" keeps the name from
being read as being about every log line or log entry.

**Consequences:**

- A `log_format.yaml` written for version 1.0.0 keeps working and gets one
  more warning until the list is renamed.

## D-025 lo ui saves the rules in filtering_rules.yaml (2026-12-15)

**Decision:** Saving the rules from the page of `lo ui` writes
filtering_rules.yaml itself, the file `lo scan` reads too. Only the changed
values are written, with ruamel.yaml, a library that keeps the comments and
layout of a YAML file. Before the file is replaced, the new content is
checked with the same rules as every run, and a copy of the file as it was
is kept in `rules_history/` next to it, one copy per save named by the time
in UTC. `accepted_log_levels` and log_format.yaml are never written from
the page.

Save writes nothing when the file has changed on disk since the page read
it, or when a field holds a mistake. A change that can make a log entry
stop being a critical finding is listed and written only when the user
confirms it: a keyword removed from `must_show`, `case_sensitive` of
`must_show` set to true or its `match_part_of_words` set to false, a
`critical` flag cleared, or a higher `max_lines`, whether `long_log_entry`
is critical or not, since a static finding is always shown too.

**Why:** One file holds the rules for both commands, so a change made in
the browser applies everywhere and is not lost if the user forgets to
download a file. The check means a save can never leave a file that stops
the next run, and the copies let any earlier version be restored. A change
made in a text editor is never overwritten unseen. Critical findings are
always shown, and the only way out is an explicit change by the user
(D-015); the confirmation keeps such a change from being made by mistake in
a field.

**Consequences:**

- ruamel.yaml is a dependency of the tool; PyYAML still reads the rules.
- `rules_history/` grows with every save until the user clears it.
- A group in the file stays a group; a keyword with a comma is written in
  double quotes.

## D-026 An all rule matches when every part stands in the log entry (2026-12-16)

**Decision:** An entry `all: [part, part, ...]` in `must_show`, `show` or
`ignore` matches a log entry when every part matches somewhere in it, on
any of its log lines and in any order. A part is a keyword or a group of
forms in square brackets, such as `[failed, FAILED]`, of which any one
counts. The list's `case_sensitive` and `match_part_of_words` apply to
every part, and a part never matches the found effective log level. Fewer
than two parts, an empty part and the same part twice are mistakes in
filtering_rules.yaml.

The rule acts as a keyword of its list: in `must_show` it makes a critical
finding, in `show` a finding, and in `ignore` it hides with the same
exceptions as a keyword. Its match is named as in the fields of `lo ui`,
such as `all: [failed, FAILED], slot 4`, and every place a part matches is
coloured and counted as a match. In the fields it is one line beginning
with `all:`; a list that holds an all rule is saved one entry per line.

**Why:** Two words that mean something only together, such as a failure and
the slot it happened in, often stand on different log lines of one log
entry, such as the first log line and a line of its stack trace. Matching
per log entry finds them there, and the place of each part shows why the
log entry matched.

**Consequences:**

- An all rule in `ignore` never hides a critical finding or a static
  finding; `tests/test_always_shown.py` has a case for it.
- Removing an all rule from `must_show` in `lo ui` is confirmed before it
  is saved, like removing a keyword.
