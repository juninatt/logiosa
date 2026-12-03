# Test fixtures

Hand-written synthetic log files in the invented example format described in
`src/logiosa/data/example_config.yaml`. Nothing here comes from a real log:
the format, the hosts, the processes, the loggers and the messages are all
made up.

The files use the `.txt` extension because the leak guard blocks `*.log`
files, so real logs can never be committed by mistake. Gzip and zip variants
are created by the tests at run time and are not stored here.

## Log files

| File | Covers | Requirement |
|---|---|---|
| `valid.txt` | Every field, process and level of the example format; log lines with and without the optional thread field | Parsing (CLAUDE.md §4) |
| `damaged.txt` | Log lines truncated inside the timestamp and before the message, two log lines merged into one, and a garbage log line | Damaged log lines are findings (§4) |
| `corrupt_nul.txt` | A NUL-only log line, as left by a power loss; kept apart so the other files stay readable in diffs | Corrupt log lines (§4) |
| `format_errors.txt` | One deviation per field (level, timestamp, host, pid) and a log line in another format | Strict validation, exit code 3 (§4) |
| `multiline.txt` | A stack trace with `Caused by` and `... 2 more`, and a block between start and end markers | Events that span several log lines (§4) |
| `embedded_levels.txt` | All four embedded levels, a log line from the same process without one, and a level value in free text with no rule | Embedded levels and log lines with more than one log level (§4) |
| `incident.txt` | The synthetic reference incident: every finding type and every kind of suspicious event | Findings model (§6) |

## Expectations

| File | Holds |
|---|---|
| `expected.yaml` | The expected classification of every log line that is not a plain valid log line, by file and line number |
| `incident_findings.yaml` | The findings and suspicious events the detectors must report for `incident.txt`, with the log lines that are their evidence and the assumed thresholds |

`tests/test_fixtures.py` checks the fixtures against these expectations with
an independent description of a valid log line, so a fixture cannot silently
stop testing what it claims to test.
