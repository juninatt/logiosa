"""Writing the result of a run as one self-contained HTML file.

The report holds all its style and code and fetches nothing, so it opens in
any browser without a connection and can be passed on as it is (D-021). It
holds the same content as the terminal output, in the same order, after a
short header: incomplete input, warnings, skipped files, the four groups
and the summary.

Within each group the log entries stand under a heading for each list or
static rule and value that made them shown, such as ``must_show: TimeOut``.
A heading stands in the group its list or static rule belongs to, so a log
entry stands in every group and under every heading it matches. A ``show``
keyword that ``ignore`` cancels is not a finding and gets no heading; the
log entry is shown for another reason, under that heading. A log entry is
shown with every log line of it, and its file and line numbers appear when
the pointer rests on it. What matched is coloured within the log entry; an
``ignore`` keyword is struck through.

Each group shows its log entries in a coloured badge and their matches
beside it; each heading counts its log entries and the matches of its list
or static rule and value. Each log line shows its line number in the log
file at its left edge, outside its text, so the search and copying skip
it; under each heading the name of the log file stands where the log
entries change from one log file to the next.

A log entry over several log lines can be collapsed with its button, so
that only its first log line and the log lines with a match stay shown,
with a note of how many log lines are hidden. Every log entry is expanded
when the report opens, and the search expands a log entry to show a hit.
A log entry whose continuation lines all hold a match gets no button.

The run stands on one line at the top: when the report was made, the log
files and the time period; a click shows the version, the rule files and
the colours.

Each group can be folded away with a click on its heading, which keeps
its counts and lists each of its headings with its counts. Every group is
folded when the report opens, so the report starts as an overview; the
headings of a folded group show every critical finding and static finding
it holds, and the search expands a folded group to show a hit. In lo ui
the page keeps the groups the user expanded across analyses. Warnings and
incomplete input cannot be folded away. The search only marks log
entries; it hides nothing.
"""

import html
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise
from pathlib import Path

from logiosa import __version__
from logiosa.entries import SEPARATOR
from logiosa.filtering import Decision, Match
from logiosa.report import summary
from logiosa.rules import CriticalFlags
from logiosa.scan import STATIC_RULE_SOURCES, Group, ScanResult, ShownLogEntry
from logiosa.web_style import BASE_STYLE

_SOURCE_ORDER = (
    "must_show",
    "show",
    "show_log_levels",
    "missing_log_level",
    "invalid_log_level",
    "embedded_log_level",
    "invalid_timestamp",
    "interrupted_log_line",
    "missing_end_of_file",
    "long_log_entry",
)

# The class that gives each group the colour of its matches.
_GROUP_CLASS = {
    Group.CRITICAL_FINDINGS: "critical",
    Group.STATIC_FINDINGS: "static",
    Group.FINDINGS: "findings",
    Group.SHOW_LOG_LEVELS: "show-log-levels",
}

_COUNTED_ONCE = (
    "The summary counts each log entry once, in the first group it belongs "
    "to; in the groups above a log entry stands under every heading it matches."
)


@dataclass(frozen=True, slots=True)
class ReportHeader:
    """What the run was, for the top of the report.

    Attributes:
        made: When the report was made, in UTC.
        rule_files: The rule files used, such as filtering_rules.yaml and
            log_format.yaml.
    """

    made: datetime
    rule_files: tuple[Path, ...]


def write_html_report(
    path: Path,
    result: ScanResult,
    warnings: Sequence[str],
    critical: CriticalFlags,
    header: ReportHeader,
) -> None:
    """Write the HTML report, replacing a file of the same name.

    Args:
        path: The file to write.
        result: What the run found.
        warnings: The warnings from reading filtering_rules.yaml.
        critical: The ``critical`` flag of each static rule, which decides
            the group of its heading.
        header: What the run was.

    Raises:
        OSError: If the file cannot be written.
    """
    text = render_html(result, warnings, critical, header)
    path.write_bytes(text.encode("utf-8"))


def render_html(
    result: ScanResult,
    warnings: Sequence[str],
    critical: CriticalFlags,
    header: ReportHeader,
) -> str:
    """Return the whole HTML report.

    Args:
        result: What the run found.
        warnings: The warnings from reading filtering_rules.yaml.
        critical: The ``critical`` flag of each static rule.
        header: What the run was.

    Returns:
        The report as one HTML document.
    """
    body = [
        *_header(result, header),
        *_incomplete(result),
        *_warnings(warnings),
        *_skipped(result),
        *_groups(result, critical),
        *_summary(result),
    ]
    return _PAGE.format(body="\n".join(body), style=_STYLE, script=_SCRIPT)


def heading_group(
    match: Match, decision: Decision, critical: CriticalFlags
) -> Group | None:
    """Return the group a heading for one match stands in.

    Args:
        match: One list or static rule that matched the log entry.
        decision: The decision the match belongs to.
        critical: The ``critical`` flag of each static rule.

    Returns:
        The group, or None for a ``show`` keyword that ``ignore`` cancels.
    """
    if match.source == "must_show":
        return Group.CRITICAL_FINDINGS
    if match.source in STATIC_RULE_SOURCES:
        if getattr(critical, match.source):
            return Group.CRITICAL_FINDINGS
        return Group.STATIC_FINDINGS
    if match.source == "show":
        return None if decision.ignored else Group.FINDINGS
    return Group.SHOW_LOG_LEVELS


_HeadingKey = tuple[str, str | None]


def _groups(result: ScanResult, critical: CriticalFlags) -> Iterator[str]:
    headings: dict[Group, dict[_HeadingKey, list[ShownLogEntry]]] = {
        group: {} for group in Group
    }
    entries_in_group: Counter[Group] = Counter()
    matches_in_group: Counter[Group] = Counter()
    for item in result.shown:
        groups = set()
        for match in item.decision.matches:
            group = heading_group(match, item.decision, critical)
            if group is None:
                continue
            groups.add(group)
            key = (match.source, match.value)
            in_heading = headings[group].setdefault(key, [])
            if not in_heading or in_heading[-1] is not item:
                in_heading.append(item)
        entries_in_group.update(groups)
        for group in groups:
            matches_in_group[group] += item.decision.match_count
    for group in Group:
        yield from _group(
            group, entries_in_group[group], matches_in_group[group], headings[group]
        )


def _heading(source: str, value: str | None, items: list[ShownLogEntry]) -> str:
    """Return a heading: the list or static rule, its value and its counts."""
    found = sum(
        match.count
        for item in items
        for match in item.decision.matches
        if (match.source, match.value) == (source, value)
    )
    entries = _plural(len(items), "log entry")
    label = html.escape(_label(source, value))
    return f"{label} ({entries}, {_plural(found, 'match')})"


def _group(
    group: Group,
    count: int,
    matches: int,
    headings: dict[_HeadingKey, list[ShownLogEntry]],
) -> Iterator[str]:
    title = (
        f'{html.escape(group.value)} <span class="count">{count}</span>'
        f'<span class="matches">{_plural(matches, "match")}</span>'
    )
    ordered = sorted(headings.items(), key=lambda entry: _rank(entry[0][0]))
    labels = [_heading(source, value, items) for (source, value), items in ordered]
    folded = "".join(f"<li>{label}</li>" for label in labels)
    # Every group is folded when the report opens (user, 2026-12-16); its
    # summary lists its headings with their counts, so nothing is unseen.
    yield f'<details class="group {_GROUP_CLASS[group]}">'
    yield (
        f"<summary><h2>{title}"
        '<span class="folded"> — hidden, click to show</span></h2>'
        + (f'<ul class="folded-headings">{folded}</ul>' if folded else "")
        + "</summary>"
    )
    if not headings:
        yield '<p class="none">none</p>'
    for ((_, _), items), label in zip(ordered, labels, strict=True):
        yield f"<h3>{label}</h3>"
        yield '<div class="lines">'
        log_file = None
        for item in items:
            if item.entry.source != log_file:
                log_file = item.entry.source
                yield f'<div class="file-name">{html.escape(log_file)}</div>'
            yield _log_entry(item)
        yield "</div>"
    yield "</details>"


def _log_entry(item: ShownLogEntry) -> str:
    """Return a log entry as HTML, every log line of it on a line of its own.

    A log line with a match stays shown when the log entry is collapsed:
    one with a coloured match, and one with broken bytes or without a line
    ending, which the static rule ``interrupted_log_line`` finds without
    colouring. No mark spans two log lines, so the marked text splits at
    the separator.
    """
    entry = item.entry
    where = html.escape(entry.place)
    first, *rest = _marked(entry.text, item.decision).split(SEPARATOR)
    lines = [f'<div class="line" data-line="{entry.line_no}">{first}</div>']
    hidden = 0
    for line, marked in zip(entry.lines[1:], rest, strict=True):
        number = f'data-line="{line.line_no}"'
        if "<mark" in marked or line.broken_bytes or not line.line_ending:
            lines.append(f'<div class="line" {number}>{marked}</div>')
        else:
            hidden += 1
            lines.append(f'<div class="line plain" {number}>{marked}</div>')
    if hidden:
        noun = "log line" if hidden == 1 else "log lines"
        lines.insert(
            1, f'<div class="hidden-note">{hidden} {noun} without a match hidden</div>'
        )
        button = (
            '<button type="button" class="fold" aria-expanded="true" '
            'title="Collapse to the log lines with a match">\u2212</button>'
        )
    else:
        button = '<span class="fold"></span>'
    return (
        f'<div class="entry" title="{where}">{button}'
        f'<div class="entry-lines">{"".join(lines)}</div></div>'
    )


def _plural(number: int, noun: str) -> str:
    """Write a number with its noun, such as ``1 match`` or ``3 matches``."""
    if number == 1:
        return f"{number} {noun}"
    if noun.endswith("entry"):
        return f"{number} {noun[:-1]}ies"
    return f"{number} {noun}es" if noun.endswith("ch") else f"{number} {noun}s"


def _marked(text: str, decision: Decision) -> str:
    """Return the text of a log entry as HTML, with every match coloured."""
    marks = [
        (start, min(end, len(text)), _css_class(match.source), match)
        for match in (*decision.matches, *decision.ignored)
        for start, end in match.spans
        if start < min(end, len(text))
    ]
    if not marks:
        return html.escape(text)
    edges = sorted({0, len(text), *(m[0] for m in marks), *(m[1] for m in marks)})
    pieces = []
    for start, end in pairwise(edges):
        piece = html.escape(text[start:end])
        covering = [m for m in marks if m[0] <= start and end <= m[1]]
        if not covering:
            pieces.append(piece)
            continue
        classes = " ".join(dict.fromkeys(m[2] for m in covering))
        labels = "; ".join(
            dict.fromkeys(_label(m[3].source, m[3].value) for m in covering)
        )
        pieces.append(
            f'<mark class="{classes}" title="{html.escape(labels)}">{piece}</mark>'
        )
    return "".join(pieces)


def _css_class(source: str) -> str:
    if source in STATIC_RULE_SOURCES:
        return "static"
    return source.replace("_", "-")


def _label(source: str, value: str | None) -> str:
    return source if value is None else f"{source}: {value}"


def _rank(source: str) -> int:
    return _SOURCE_ORDER.index(source)


def _header(result: ScanResult, header: ReportHeader) -> Iterator[str]:
    made = f"{header.made:%Y-%m-%d %H:%M:%S} UTC, logiosa {__version__}"
    files = ", ".join(path.name for path in result.files) or "none"
    rules = "<br>".join(html.escape(str(path)) for path in header.rule_files)
    period = "whole day" if result.outside is None else result.outside.period.text
    line = f"{header.made:%Y-%m-%d %H:%M} UTC · {files} · {period}"
    yield '<div class="bar"><h1>Logiosa report</h1></div>'
    # One line for the run; its details are folded until the user's click.
    yield "<header>"
    yield (
        f'<details id="run"><summary><span class="run-line" '
        f'title="{html.escape(line)}">{html.escape(line)}</span>'
        '<span class="run-more">Details</span></summary>'
    )
    yield "<dl>"
    yield f"<dt>Run</dt><dd>{html.escape(made)}</dd>"
    yield f"<dt>Log files</dt><dd>{html.escape(files)}</dd>"
    yield f"<dt>Rules</dt><dd>{rules}</dd>"
    if result.outside is not None:
        period = html.escape(result.outside.period.text)
        yield f"<dt>Time period</dt><dd>{period}</dd>"
    yield "</dl>"
    yield (
        '<p class="legend">Colours: <mark class="must-show">must_show</mark> '
        '<mark class="static">static rule</mark> <mark class="show">show</mark> '
        '<mark class="show-log-levels">show_log_levels</mark> '
        '<mark class="ignore">ignore</mark></p>'
    )
    yield "</details>"
    yield "</header>"
    yield (
        '<div id="search"><input type="search" placeholder="Search log lines" '
        'aria-label="Search log lines"> <button type="button" data-step="-1">'
        'Previous</button> <button type="button" data-step="1">Next</button> '
        '<span id="count"></span></div>'
    )


def _incomplete(result: ScanResult) -> Iterator[str]:
    if not result.incomplete:
        return
    yield '<section class="alert">'
    yield f"<h2>Incomplete input ({len(result.incomplete)})</h2>"
    yield "<ul>"
    for incomplete in result.incomplete:
        text = f"{incomplete.source}:{incomplete.line_no}  {incomplete.reason}"
        yield f"<li>{html.escape(text)}</li>"
    yield "</ul>"
    yield "</section>"


def _warnings(warnings: Sequence[str]) -> Iterator[str]:
    if not warnings:
        return
    yield '<section class="alert">'
    yield f"<h2>Warnings ({len(warnings)})</h2>"
    yield "<ul>"
    for warning in warnings:
        yield f"<li>{html.escape(warning)}</li>"
    yield "</ul>"
    yield "</section>"


def _skipped(result: ScanResult) -> Iterator[str]:
    if not result.skipped:
        return
    yield "<section>"
    yield f"<h2>Skipped files ({len(result.skipped)})</h2>"
    yield "<ul>"
    for skipped in result.skipped:
        text = f"{skipped.path} is the same as {skipped.same_as}"
        yield f"<li>{html.escape(text)}</li>"
    yield "</ul>"
    yield "</section>"


def _summary(result: ScanResult) -> Iterator[str]:
    yield '<section class="summary">'
    yield "<h2>Summary</h2>"
    for line in summary(result):
        yield f"<p>{html.escape(line)}</p>"
    yield f"<p>{html.escape(_COUNTED_ONCE)}</p>"
    yield "</section>"


_PAGE = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Logiosa report</title>
<style>{style}</style>
</head>
<body>
{body}
<script>{script}</script>
</body>
</html>
"""

_STYLE = (
    BASE_STYLE
    + """
h2 { display: inline-block; }
.legend mark { padding: 1px 6px; }
header { padding: 0.5rem 1rem; }
#run > summary { display: flex; align-items: baseline; gap: 0.75rem; }
.run-line {
  flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis;
  white-space: nowrap;
}
.run-more { font-size: 0.9rem; color: var(--accent); }
#run[open] > summary { margin-bottom: 0.5rem; }
#search {
  position: sticky; top: 0; z-index: 1; margin-top: 1rem; padding: 0.6rem 1rem;
  background: var(--card); border: 1px solid var(--line); border-radius: 10px;
  box-shadow: 0 2px 6px rgba(20, 24, 40, 0.08);
}
#search input { width: 20rem; max-width: 60%; }
#count { margin-left: 0.5rem; color: var(--muted); }
details.group { border-left-width: 6px; }
.group.critical { border-left-color: var(--critical); }
.group.static { border-left-color: var(--static); }
.group.findings { border-left-color: var(--findings); }
.group.show-log-levels { border-left-color: var(--show-log-levels); }
.count {
  display: inline-block; min-width: 1.6em; margin-left: 0.3rem; padding: 0 0.5em;
  border-radius: 999px; color: #fff; font-size: 0.85rem; text-align: center;
  vertical-align: 0.1em;
}
.matches {
  margin-left: 0.5rem; font-size: 0.95rem; font-weight: normal; color: var(--muted);
}
.file-name {
  padding: 3px 8px; font-size: 0.8rem; font-weight: 600; color: var(--muted);
  background: var(--accent-soft); border-bottom: 1px solid var(--line);
  overflow-wrap: anywhere;
}
.critical .count { background: var(--critical); }
.static .count { background: var(--static); }
.findings .count { background: var(--findings); }
.show-log-levels .count { background: var(--show-log-levels); }
summary { cursor: pointer; }
.folded { display: none; font-weight: normal; font-size: 0.95rem; color: var(--muted); }
details:not([open]) .folded { display: inline; }
.folded-headings { display: none; margin: 0.4rem 0 0 1.4rem; padding: 0;
  list-style: none; font-family: ui-monospace, "Cascadia Mono", monospace;
  font-size: 0.82rem; color: var(--muted); }
details:not([open]) .folded-headings { display: block; }
.lines {
  overflow-x: auto; border: 1px solid var(--line); border-radius: 6px;
}
.entry { display: flex; align-items: flex-start; }
.entry:nth-child(odd) { background: var(--stripe); }
.entry + .entry { border-top: 1px solid var(--line); }
.entry-lines { flex: 1; }
.fold {
  flex: none; width: 1.6rem; margin: 1px 0 0 4px; padding: 0; line-height: 1.2;
  font-size: 0.9rem;
}
.line {
  font-family: ui-monospace, "Cascadia Mono", monospace; font-size: 0.82rem;
  white-space: pre; padding: 2px 8px; min-height: 1.2em;
}
/* The line number is not text of the log line: search and copy skip it. */
.line::before {
  content: attr(data-line); display: inline-block; min-width: 7ch;
  margin-right: 2ch; text-align: left; color: var(--muted);
  user-select: none;
}
.hidden-note {
  display: none; padding: 0 8px; font-size: 0.8rem; font-style: italic;
  color: var(--muted);
}
.entry.collapsed .line.plain { display: none; }
.entry.collapsed .hidden-note { display: block; }
.line.hit { outline: 2px solid #f9a825; outline-offset: -2px; }
.line.current { background: #fff59d; }
.none { color: var(--muted); }
.summary p { margin: 0.25rem 0; }
"""
)

_SCRIPT = """
(() => {
  const input = document.querySelector("#search input");
  const count = document.getElementById("count");
  const lines = Array.from(document.querySelectorAll(".line"));
  const number = (n) => n.toLocaleString("en").replace(/,/g, " ");
  let hits = [];
  let current = -1;
  function fold(entry, collapsed) {
    const button = entry.querySelector("button.fold");
    if (!button) return;
    entry.classList.toggle("collapsed", collapsed);
    button.setAttribute("aria-expanded", String(!collapsed));
    button.textContent = collapsed ? "+" : "\u2212";
    button.title = collapsed
      ? "Expand to every log line" : "Collapse to the log lines with a match";
  }
  // In lo ui the page keeps the groups the user expanded across analyses.
  const groups = Array.from(document.querySelectorAll("details.group"));
  const openGroups = () =>
    groups.filter((group) => group.open).map((group) => group.classList[1]);
  if (window.parent !== window) {
    for (const group of groups) {
      group.addEventListener("toggle", () => {
        window.parent.postMessage({ logiosaOpenGroups: openGroups() }, "*");
      });
    }
    window.addEventListener("message", (event) => {
      if (event.source !== window.parent) return;
      const names = event.data && event.data.logiosaOpenGroups;
      if (!Array.isArray(names)) return;
      for (const group of groups) {
        if (names.includes(group.classList[1])) group.open = true;
      }
    });
  }
  for (const button of document.querySelectorAll("button.fold")) {
    const entry = button.closest(".entry");
    button.addEventListener("click", () => {
      fold(entry, !entry.classList.contains("collapsed"));
    });
  }
  function go(step) {
    if (hits.length === 0) return;
    if (current >= 0) hits[current].classList.remove("current");
    current = (current + step + hits.length) % hits.length;
    const line = hits[current];
    const folded = line.closest("details");
    if (folded && !folded.open) folded.open = true;
    const collapsed = line.closest(".entry.collapsed");
    if (collapsed) fold(collapsed, false);
    line.classList.add("current");
    line.scrollIntoView({ block: "center" });
  }
  function search() {
    const query = input.value.toLowerCase();
    if (current >= 0) hits[current].classList.remove("current");
    hits = [];
    current = -1;
    for (const line of lines) {
      const hit = query !== "" && line.textContent.toLowerCase().includes(query);
      line.classList.toggle("hit", hit);
      if (hit) hits.push(line);
    }
    count.textContent = query === ""
      ? "" : `${number(hits.length)} of ${number(lines.length)}`;
    go(1);
  }
  input.addEventListener("input", search);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") go(event.shiftKey ? -1 : 1);
  });
  for (const button of document.querySelectorAll("#search button")) {
    button.addEventListener("click", () => go(Number(button.dataset.step)));
  }
})();
"""
