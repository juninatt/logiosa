# Decisions

Architecture and logic decisions, oldest first. Each entry states the
decision, why it was made and its consequences. A superseded decision is kept
and marked as such.

On 2026-12-04 the scope was cut back to keyword lists and log levels.
Decisions about features that are no longer in scope (the log format in
config field by field, strict validation, damaged log lines, the findings
model, profiles, the time model, the browser interface and others) were
removed; they can be read in the git history. Their ids are not reused.

## D-009 Streaming generator pipeline (2026-12-02)

**Decision:** read → identify the log level → match the keyword lists →
filter → output, as generators. No global state; nothing raises on
unexpected input.

**Consequences:** Memory use stays flat; each stage is testable in isolation.

**Changed (2026-12-04):** the stages were cut back with the scope.

## D-011 Platform support (2026-12-02)

**Decision:** v0.x officially supports Windows. Linux and macOS support starts
at v1.0.0. Code is written cross-platform from the start.

## D-012 Tooling (2026-12-02)

**Decision:** uv for development, hatchling as build backend (plain
`pip install .` works), Typer, Rich, PyYAML with pydantic.

**Changed (2026-12-05):** platformdirs was dropped; where the config lives is
not decided yet.

## D-014 Incomplete input is a critical finding, not a stop (2026-12-03)

**Decision:** When a file cannot be read to the end, for example a gzip file
that is damaged or was copied while it was still being written, every log line
that can be read is still analysed. The missing part is reported as a
*critical* finding, shown at the top of every output and never hidden.

**Why:** An incomplete log may be all there is to investigate, so the analysis
must not stop. Results from incomplete input can mislead, so the reader must
see at once that part of the input is missing.

## D-015 Critical findings are always shown (2026-12-03)

**Decision:** Critical findings are reported in every run, whatever the
config, the filters or the flags. They come in two parts:

- **the critical finding list:** every log line that a keyword in the list
  matches;
- **built-in critical findings,** which need no keyword: every log line
  without a log level, and incomplete input (D-014).

A log line whose log level is ERROR is not a critical finding by itself; it
is one only when the critical finding list matches it.

Nothing can hide a critical finding: not the config, the ignore list, a
filter or a flag typed on the command line. When a setting or a flag would
have hidden a critical finding, it is shown anyway, and the report states
that there is a conflict and which setting or flag caused it. The only way
to stop showing a critical finding is to remove it from critical findings
in the config.

**Why:** The tool exists to find what went wrong. A setting or flag written
for one purpose can hide something by mistake that nobody foresaw when it was
written. A report that silently leaves out something the user asked to
always see cannot be trusted, which makes the tool pointless.

**Consequences:**

- Every mechanism that selects or hides log lines is checked against this
  rule when it is built, and gets a case in
  `tests/test_critical_findings.py`, which runs in CI.

**Changed (2026-12-04):** the group was cut back with the scope. ERROR log
lines and the other suspicious events left the group; format errors, damaged
log lines and configured findings return when those features do.

**Changed (2026-12-05):** the always-show group was renamed critical
findings, with the critical finding list and the built-in critical findings
as its two parts.
