# Decisions

Architecture and logic decisions, oldest first. Each entry states the
decision, why it was made and its consequences. A superseded decision is kept
and marked as such.

## D-001 Log format defined in config, field by field (2026-12-02)

**Decision:** The log format is a single spec in config, not code: an ordered
list of named fields (pattern or allowed values, literals between, optional
fields, `message` last). All input files are assumed to share it.

**Why:** Formats drift and differ between systems; adapting must not require
code changes. Field-by-field matching can say exactly where a line deviates,
which a single regex cannot.

**Consequences:** The parser is generic. Config validation must give precise
errors. A different format means a different config file.

## D-002 Strict validation before analysis (2026-12-02)

**Decision:** Every run first validates all input against the format. Any
deviation stops the run with exit code 3 and a report grouped by problem type
(field, expected, found, example with a marker, config key to fix).

**Why:** A deviation means the config is wrong or outdated. Analysing anyway
would give results that look valid but are not.

**Consequences:** Input is read twice; stdin is buffered to a temporary file.
There is no lenient mode and no partially parsed event.

## D-003 Damaged lines are findings, not format errors (2026-12-02)

**Decision:** Lines that match the format from the start but end early, lines
where a new timestamp starts mid-line, and garbage lines are reported as
findings. Only other deviations are format errors.

**Why:** Damaged lines typically come from crashes and power loss, which is
exactly what the tool is used to investigate.

**Consequences:** Validation must distinguish a premature end from a mismatch,
field by field.

## D-004 Config-driven domain knowledge (2026-12-02)

**Decision:** Modules, attribution patterns, version extraction and detector
patterns live in config. Detector code is generic.

**Why:** New systems and changed log content are supported by editing config.

**Consequences:** Modules are strings from config, not a hard-coded enum.

## D-005 Layered configuration (2026-12-02)

**Decision:** Built-in defaults < user config < CLI options. The built-in
config contains only invented examples.

**Why:** Real-world patterns never need to live in the repository, and the
tool still works out of the box on the example format.

## D-006 Findings model (2026-12-02)

**Decision:** Structure is described as correct; content is described as wrong
(known fault patterns) plus rules of the form "if X then Y must hold". Output
has three levels: built-in findings, configured findings, and suspicious
events.

**Why:** Correct content varies endlessly and cannot be enumerated; correct
structure can.

## D-007 Every run is a specific search, with a safety net (2026-12-02)

**Decision:** `filter` is the default command and each run applies a specific
filter on top of the config. Suspicious events hidden by that filter are
always listed in a separate section unless `--no-suspicious` is given.

**Why:** Narrow searches are the normal way to work, but must not hide
something important.

## D-008 Short CLI by default (2026-12-02)

**Decision:** Common options have one-letter flags, `filter` needs no
subcommand, and config can supply the log directory and default profiles.

**Why:** The tool is used interactively in a terminal and must be quick to
type.

**Consequences:** One-letter flags are reserved with care; spell aliases are
optional extras.

## D-009 Streaming generator pipeline (2026-12-02)

**Decision:** read → validate → parse → group → attribute → filter → collapse
→ output, as generators; detectors consume the same stream. No global state;
the parser never raises on unexpected input.

**Consequences:** Memory use stays flat; each stage is testable in isolation.

## D-010 Time model (2026-12-02)

**Decision:** Timestamps are tz-aware UTC internally. A single zone setting
controls input and display, using `zoneinfo` with `tzdata`. At most 24 hours
of logs per run, so times of day need no date.

**Consequences:** DST handling is in one place; a configurable zone is a small
later change.

## D-011 Platform support (2026-12-02)

**Decision:** v0.x officially supports Windows. Linux and macOS support starts
at v1.0.0. Code is written cross-platform from the start.

## D-012 Tooling (2026-12-02)

**Decision:** uv for development, hatchling as build backend (plain
`pip install .` works), Typer, Rich, PyYAML with pydantic, platformdirs.

## D-013 Local browser interface on top of the CLI engine (2026-12-03)

**Decision:** Besides the terminal, results can be viewed in a browser in two
steps, both rendered by the same Python engine and one shared page template:

1. An interactive, self-contained HTML report (`-o report.html`) with findings,
   the suspicious section, coloured lines, expandable repetitions and
   clickable filters (v0.1.0).
2. `wl ui`: a local web page with drag and drop for log, gzip and zip files
   (after v0.1.0).

Zip archives are also accepted as input on the command line.

**Why:** Browsing findings and expanding repetitions is easier in a browser,
and dropping files is quicker than typing paths. Analysing in Python keeps a
single implementation of the logic; a JavaScript reimplementation would drift.

**Consequences:** The server binds to `127.0.0.1` only, uses the standard
library, and nothing leaves the machine: no uploads, no external scripts,
fonts or network calls. Reports contain log content, so they are treated like
real logs and are never committed.

## D-014 Incomplete input is a critical finding, not a stop (2026-12-03)

**Decision:** When a file cannot be read to the end, for example a gzip file
that is damaged or was copied while it was still being written, every log line
that can be read is still analysed. The missing part is reported as a
*critical* finding. Critical findings are shown at the top of every output
(terminal, saved files and the HTML report) and are never hidden by filters,
profiles or `--no-suspicious`.

**Why:** An incomplete log may be all there is to investigate, so the analysis
must not stop. Results from incomplete input can mislead, so the reader must
see at once that part of the input is missing.
