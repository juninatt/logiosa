"""The page of ``lo ui``: log files, warnings, the report and the rules.

Log files are dropped anywhere on the page, or chosen in a file dialog. A
dropped folder is read with every file in it, as ``lo scan`` reads a
folder. After each change of the files the page asks the server to
analyse them all and shows its progress; the report is the same HTML that
``lo scan --html`` writes, shown in a frame that cannot reach the page.

The fields From and To set the time period, read as ``--from`` and ``--to``
of ``lo scan``; a change analyses again, and a clock time that cannot be
used is marked at its field. Save report downloads the report shown, as the
file ``lo scan --html`` writes; it cannot be used while an analysis runs.

The rules that can be changed stand in fields under Rules, filled from
``GET rules``. A change marks the fields as not saved; Save rules sends
them, shows each mistake at its field, lists the changes that can make a
log entry stop being a critical finding or a static finding for the user
to confirm, and says
when the file has changed on disk. Undo changes sets the fields back to
the rules last read.

The buttons Top, Left, Right and Bottom in the heading of Rules move it
above the log files, into a column along that side, or below the report.
The server holds the choice until it stops, and the page carries it as a
class on its body, so a reload shows it at once. On a narrow screen a side
column stands at the top. A handle between a side column and the report
moves the border, dragged or with the arrow keys, from 20 to 70 % of the
width; the server holds the width too. At the top or the bottom a click
on the heading Rules folds the section to its heading, its buttons, the
note of changes not saved and any message of Save rules.

Warnings, incomplete input, a mistake in a rule file and the files that
could not be added stand in a red box at the top that cannot be closed or
folded away; the files not added stay there until the next files are
dropped or chosen. Every text from the server is set as text, never as
HTML.
"""

import html
from collections.abc import Iterator, Sequence
from pathlib import Path

from logiosa.rules import (
    KEYWORD_LISTS,
    LOG_FORMAT_FILE,
    STATIC_RULES,
    FilteringRules,
    KeywordList,
)
from logiosa.rules_form import HISTORY_FOLDER
from logiosa.ui_workspace import RULES_POSITIONS, RULES_WIDTH, RULES_WIDTH_LIMITS
from logiosa.web_style import BASE_STYLE


def render_page(
    rules_path: Path,
    rules: FilteringRules | None,
    warnings: Sequence[str],
    error: str | None,
    rules_position: str = RULES_POSITIONS[0],
    rules_width: int = RULES_WIDTH,
    rules_folded: bool = False,
) -> str:
    """Return the page of ``lo ui``.

    Args:
        rules_path: The filtering_rules.yaml used.
        rules: The rules read, or None when a rule file has a mistake.
        warnings: The warnings from reading the rule files.
        error: The message about the mistake, or None.
        rules_position: Where the Rules section stands: ``top``, ``left``,
            ``right`` or ``bottom``.
        rules_width: The width of the Rules column along a side, in per
            cent of the page.
        rules_folded: True when the Rules section is folded, which only
            takes effect at the top or the bottom.

    Returns:
        The page as one HTML document.
    """
    body = [
        '<div class="bar"><h1>Logiosa</h1></div>',
        '<div id="alerts">',
        *alerts(warnings, [], error),
        "</div>",
        '<div id="layout">',
        '<div id="results">',
        _FILES,
        _REPORT,
        "</div>",
        _handle(rules_width),
        *_rules(rules_path, rules, rules_position, rules_folded),
        "</div>",
    ]
    return _PAGE.format(
        body="\n".join(body),
        style=_STYLE,
        script=_SCRIPT,
        position=html.escape(rules_position)
        + (" rules-folded" if rules_folded else ""),
        width=rules_width,
    )


def alerts(
    warnings: Sequence[str], incomplete: Sequence[str], error: str | None
) -> Iterator[str]:
    """Yield the red boxes for a mistake, incomplete input and warnings.

    Args:
        warnings: The warnings from reading the rule files.
        incomplete: Each file that could not be read to the end.
        error: The message about a mistake in a rule file, or None.

    Yields:
        One piece of HTML at a time.
    """
    if error is not None:
        yield '<section class="alert">'
        yield "<h2>The rules cannot be used</h2>"
        yield f"<p>{html.escape(error)}</p>"
        yield "<p>Nothing is analysed until the file is corrected.</p>"
        yield "</section>"
    for title, items in (("Incomplete input", incomplete), ("Warnings", warnings)):
        if not items:
            continue
        yield '<section class="alert">'
        yield f"<h2>{title} ({len(items)})</h2>"
        yield "<ul>"
        for item in items:
            yield f"<li>{html.escape(item)}</li>"
        yield "</ul>"
        yield "</section>"


def _handle(width: int) -> str:
    """Return the handle that moves the border of a Rules column."""
    low, high = RULES_WIDTH_LIMITS
    return (
        '<div id="rules-handle" role="separator" aria-orientation="vertical" '
        f'aria-valuemin="{low}" aria-valuemax="{high}" aria-valuenow="{width}" '
        'aria-label="Width of the rules" tabindex="0" '
        'title="Drag, or use the arrow keys, to move the border"></div>'
    )


def _rules(
    rules_path: Path, rules: FilteringRules | None, position: str, folded: bool
) -> Iterator[str]:
    yield '<section id="rules">'
    buttons = " ".join(
        f'<button type="button" id="rules-at-{place}" '
        f'aria-pressed="{str(place == position).lower()}" '
        f'data-position="{place}">{place.capitalize()}</button>'
        for place in RULES_POSITIONS
    )
    yield (
        '<h2><button type="button" id="rules-fold" '
        f'aria-expanded="{str(not folded).lower()}" aria-controls="rules" '
        'title="Fold or expand the rules at the top or the bottom">Rules</button>'
        f' <span class="positions" role="group" '
        f'aria-label="Where the rules stand">{buttons}</span>'
        '<span id="rules-folded-note">Changes not saved</span></h2>'
    )
    yield "<dl>"
    yield f"<dt>Filter lists</dt><dd>{html.escape(str(rules_path))}</dd>"
    log_format = rules_path.parent / LOG_FORMAT_FILE
    yield f"<dt>Log format</dt><dd>{html.escape(str(log_format))}</dd>"
    yield "</dl>"
    if rules is not None:
        yield from _rule_fields(rules)
        rule = rules.effective_level
        level = f"{rule.opening}…{rule.closing} after {rule.after!r}"
        yield "<h3>Log format</h3>"
        yield "<table>"
        yield (
            "<tr><th>List</th><th>case_sensitive</th><th>match_part_of_words</th>"
            "<th>Values</th></tr>"
        )
        yield _keyword_row(rules.end_of_file_keywords)
        yield "</table>"
        yield "<ul>"
        yield f"<li>Effective log level: <code>{html.escape(level)}</code></li>"
        yield f"<li>Timestamp: word {rules.timestamp.word}</li>"
        if rules.entry_start is None:
            yield "<li>Log entry start: none; every log line is a log entry</li>"
        else:
            pattern = html.escape(rules.entry_start.pattern)
            yield f"<li>Log entry start: <code>{pattern}</code></li>"
        yield "</ul>"
    yield (
        "<p>Save rules writes the fields to the filter lists file and keeps a "
        f"copy of the file as it was in <code>{HISTORY_FOLDER}/</code> next to "
        "it. accepted_log_levels and the log format are changed in a text "
        "editor; they are read again at the next analysis and when this page "
        "is reloaded.</p>"
    )
    yield "</section>"


def _rule_fields(rules: FilteringRules) -> Iterator[str]:
    """Yield the fields of the rules that can be changed on the page."""
    yield "<h3>Filter lists</h3>"
    yield (
        '<p class="hint">One entry per line. The keywords of a group are '
        "separated by commas; a keyword with a comma is written in double "
        'quotes, such as <code>"retry, giving up"</code>. A line '
        "<code>all: [failed, FAILED], slot 4</code> matches a log entry only "
        "when every part stands in it; any form in square brackets counts.</p>"
    )
    yield '<table class="rule-fields">'
    yield (
        "<tr><th>List</th><th>case_sensitive</th><th>match_part_of_words</th>"
        "<th>Keywords</th></tr>"
    )
    for name in KEYWORD_LISTS:
        yield (
            f'<tr><td><mark class="badge {_BADGE[name]}"><code>{name}</code>'
            "</mark></td>"
            f'<td><input type="checkbox" id="{name}-case-sensitive" '
            f'aria-label="{name} case_sensitive"></td>'
            f'<td><input type="checkbox" id="{name}-match-part-of-words" '
            f'aria-label="{name} match_part_of_words"></td>'
            f'<td><textarea id="{name}-keywords" rows="4" spellcheck="false" '
            f'aria-label="{name} keywords"></textarea>'
            f'<p id="{name}-error" class="field-error" hidden></p></td></tr>'
        )
    yield _row(
        "accepted_log_levels", "always", "never", rules.accepted_log_levels, None
    )
    boxes = " ".join(
        f'<label><input type="checkbox" id="show-log-level-{html.escape(level)}" '
        f'data-level="{html.escape(level)}"> <code>{html.escape(level)}</code>'
        "</label>"
        for level in rules.accepted_log_levels
    )
    yield (
        '<tr><td><mark class="badge show-log-levels"><code>show_log_levels'
        "</code></mark></td><td>always</td><td>never</td>"
        f'<td id="show-log-levels">{boxes}'
        '<p id="show_log_levels-error" class="field-error" hidden></p></td></tr>'
    )
    yield "</table>"
    yield "<h3>Static rules</h3>"
    yield '<p class="hint">A static rule with critical set presents its log lines '
    yield "as critical findings, otherwise as static findings. Both are always "
    yield "shown.</p>"
    yield '<ul class="static-rules">'
    for rule in STATIC_RULES:
        limit = (
            ' <label>max_lines <input type="number" id="max-lines" min="1" '
            'step="1" size="6"></label>'
            '<span id="max_lines-error" class="field-error" hidden></span>'
            if rule == "long_log_entry"
            else ""
        )
        yield (
            f'<li><label><input type="checkbox" id="critical-{rule}"> '
            f"<code>{rule}</code> critical</label>{limit}</li>"
        )
    yield "</ul>"
    yield (
        '<p class="rule-buttons">'
        '<button type="button" id="save-rules" disabled>Save rules</button> '
        '<button type="button" id="undo-rules" disabled>Undo changes</button> '
        '<span id="rules-status"></span></p>'
    )
    yield '<div id="rules-message" class="alert" hidden><p></p>'
    yield '<button type="button" id="reload-rules">Load the rules again</button>'
    yield "</div>"
    yield '<div id="confirm" class="alert" hidden>'
    yield (
        "<h3>These changes can make log entries stop being critical findings "
        "or static findings</h3>"
    )
    yield '<ul id="confirm-list"></ul>'
    yield '<button type="button" id="confirm-save">Save anyway</button> '
    yield '<button type="button" id="confirm-cancel">Cancel</button>'
    yield "</div>"


def _keyword_row(keyword_list: KeywordList) -> str:
    return _row(
        keyword_list.name,
        str(keyword_list.case_sensitive).lower(),
        str(keyword_list.match_part_of_words).lower(),
        keyword_list.keywords,
        _BADGE.get(keyword_list.name),
    )


# The mark each list's values get: the colour of their matches in the report.
_BADGE = {
    "must_show": "must-show",
    "show": "show",
    "ignore": "ignore",
    "show_log_levels": "show-log-levels",
}


def _row(
    name: str, case: str, words: str, values: Sequence[str], colour: str | None
) -> str:
    tag, css = ("mark", f"badge {colour}") if colour else ("span", "badge")
    shown = " ".join(
        f'<{tag} class="{css}"><code>{html.escape(value)}</code></{tag}>'
        for value in values
    )
    return (
        f"<tr><td><code>{name}</code></td><td>{case}</td><td>{words}</td>"
        f"<td>{shown or '<em>empty</em>'}</td></tr>"
    )


_FILES = """\
<section>
<h2>Log files</h2>
<div id="drop">Drop log files or folders anywhere on this page, or
<button type="button" id="choose">choose files</button>.
<input type="file" id="picker" multiple hidden></div>
<ul id="files"></ul>
<p id="status">No log files yet.</p>
</section>
<section>
<h2>Time period, UTC</h2>
<p><label>From <input id="from" size="15" placeholder="08:00"
autocomplete="off"></label>
<label>To <input id="to" size="15" placeholder="09:30" autocomplete="off"></label>
Empty fields read the whole day; 09:30 includes all of 09:30.</p>
<p id="period-error" class="field-error" hidden></p>
</section>"""

_REPORT = """\
<section>
<h2>Report</h2>
<p><button type="button" id="save" disabled>Save report</button></p>
<iframe id="report" title="Report" sandbox="allow-scripts" hidden></iframe>
</section>"""

_PAGE = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Logiosa</title>
<style>{style}</style>
</head>
<body class="rules-{position}" style="--rules-width: {width}%">
{body}
<script>{script}</script>
</body>
</html>
"""

_STYLE = (
    BASE_STYLE
    + """
h3 { font-family: inherit; font-size: 1rem; color: var(--text); }
#drop {
  border: 2px dashed var(--accent); border-radius: 10px; padding: 1.5rem;
  text-align: center; background: var(--accent-soft); color: var(--muted);
}
body.dragging #drop { background: #dfe3fd; border-style: solid; }
#files { list-style: none; padding: 0; margin: 0.75rem 0 0; }
#files li { padding: 4px 0; border-bottom: 1px solid var(--line); }
#files button { margin-left: 0.5rem; padding: 0.1rem 0.6rem; font-size: 0.9rem; }
#status { color: var(--muted); }
#report {
  display: block; width: 100%; height: 80vh;
  border: 1px solid var(--line); border-radius: 8px; background: var(--page);
}
#report[hidden] { display: none; }
label { margin-right: 1rem; }
input.invalid { border: 2px solid var(--alert); }
.field-error { color: var(--alert); font-weight: 600; }
table { border-collapse: collapse; width: 100%; margin-top: 0.5rem; }
th, td {
  text-align: left; padding: 6px 12px 6px 0; vertical-align: top;
  border-bottom: 1px solid var(--line);
}
th { color: var(--muted); font-weight: 600; font-size: 0.9rem; }
.badge {
  display: inline-block; margin: 1px 4px 1px 0; padding: 0 6px;
  border-radius: 4px; background: var(--stripe); border: 1px solid var(--line);
}
mark.badge { border-color: transparent; }
.group-badge {
  display: inline-block; padding: 0 8px; border-radius: 999px;
  color: #fff; font-size: 0.85rem;
}
.group-badge.critical { background: var(--critical); }
.group-badge.static { background: var(--static); }
textarea {
  width: 100%; box-sizing: border-box; font-family: var(--mono, monospace);
  font-size: 0.9rem; padding: 4px 6px; border: 1px solid var(--line);
  border-radius: 4px;
}
textarea.invalid { border: 2px solid var(--alert); }
.hint { color: var(--muted); font-size: 0.9rem; }
.static-rules { list-style: none; padding: 0; }
.static-rules li { padding: 3px 0; }
#rules-status { color: var(--muted); margin-left: 0.5rem; }
#rules-status.unsaved { color: var(--alert); font-weight: 600; }
#rules .alert h3 { margin-top: 0; }
#layout { display: flex; flex-direction: column; }
#results { min-width: 0; }
#rules h2 { display: flex; flex-wrap: wrap; align-items: center; gap: 0.75rem; }
#rules-fold {
  border: none; background: none; padding: 0; font: inherit; color: inherit;
  cursor: pointer;
}
body:is(.rules-top, .rules-bottom) #rules-fold::before {
  content: "▾"; display: inline-block; width: 1.1em; color: var(--muted);
}
body.rules-folded:is(.rules-top, .rules-bottom) #rules-fold::before {
  content: "▸";
}
body:is(.rules-left, .rules-right) #rules-fold { cursor: default; }
#rules-folded-note { display: none; color: var(--alert); font-size: 0.95rem; }
/* Folded at the top or the bottom: the heading, its buttons, the note of
   changes not saved, and a message or confirmation of Save rules stay. */
body.rules-folded:is(.rules-top, .rules-bottom)
  #rules > :not(h2, #rules-message, #confirm) { display: none; }
body.rules-folded:is(.rules-top, .rules-bottom) #rules.unsaved #rules-folded-note {
  display: inline;
}
.positions { display: inline-flex; gap: 0.25rem; font-weight: normal; }
.positions button { padding: 0.1rem 0.6rem; font-size: 0.85rem; }
.positions button[aria-pressed="true"] { background: var(--accent); color: #fff; }
body.rules-top #rules { order: -1; }
body.rules-bottom #rules { order: 1; }
body.rules-left #rules { order: -2; }
body.rules-left #rules-handle { order: -1; }
body.rules-right #rules-handle { order: 1; }
body.rules-right #rules { order: 2; }
#rules-handle { display: none; }
body.rules-left #rules-handle, body.rules-right #rules-handle {
  display: block; flex: none; align-self: stretch; width: 8px; margin-top: 1rem;
  border-radius: 4px; cursor: col-resize; touch-action: none;
  background: var(--line);
}
#rules-handle:hover, #rules-handle:focus-visible, #rules-handle.dragging {
  background: var(--accent);
}
body.rules-left #layout, body.rules-right #layout {
  flex-direction: row; align-items: flex-start; gap: 0.5rem;
}
body.rules-left #results, body.rules-right #results { flex: 1; }
body.rules-left #rules, body.rules-right #rules {
  flex: 0 0 var(--rules-width); min-width: 0; position: sticky; top: 0;
  max-height: 100vh; overflow: auto;
}
body.rules-left .rule-fields tr, body.rules-right .rule-fields tr {
  display: flex; flex-wrap: wrap;
}
body.rules-left .rule-fields :is(th, td),
body.rules-right .rule-fields :is(th, td) {
  flex: 1 1 0; min-width: 0; overflow-wrap: anywhere; border-bottom: none;
}
body.rules-left .rule-fields :is(th, td):nth-child(4),
body.rules-right .rule-fields :is(th, td):nth-child(4) {
  flex-basis: 100%; border-bottom: 1px solid var(--line);
}
@media (max-width: 900px) {
  body.rules-left #layout, body.rules-right #layout { flex-direction: column; }
  body.rules-left #rules-handle, body.rules-right #rules-handle { display: none; }
  body.rules-left #rules, body.rules-right #rules {
    order: -1; flex: none; width: 100%; position: static; max-height: none;
  }
}
"""
)

_SCRIPT = """
(() => {
  const alerts = document.getElementById("alerts");
  const list = document.getElementById("files");
  const status = document.getElementById("status");
  const frame = document.getElementById("report");
  const picker = document.getElementById("picker");
  const start = document.getElementById("from");
  const end = document.getElementById("to");
  const periodError = document.getElementById("period-error");
  const save = document.getElementById("save");
  const number = (n) => n.toLocaleString("en").replace(/,/g, " ");
  let shownReport = 0;
  let notAdded = [];
  let polling = false;

  function size(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1048576) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / 1048576).toFixed(1)} MB`;
  }

  function box(title, items) {
    const section = document.createElement("section");
    section.className = "alert";
    const heading = document.createElement("h2");
    heading.textContent = title;
    section.append(heading);
    const ul = document.createElement("ul");
    for (const item of items) {
      const li = document.createElement("li");
      li.textContent = item;
      ul.append(li);
    }
    section.append(ul);
    return section;
  }

  function show(state) {
    alerts.replaceChildren();
    if (notAdded.length) alerts.append(box("Files not added", notAdded));
    if (state.error !== null) {
      alerts.append(box("The rules cannot be used",
        [state.error, "Nothing is analysed until the file is corrected."]));
    }
    if (state.incomplete.length) {
      alerts.append(box(`Incomplete input (${state.incomplete.length})`,
        state.incomplete));
    }
    if (state.warnings.length) {
      alerts.append(box(`Warnings (${state.warnings.length})`, state.warnings));
    }
    list.replaceChildren();
    for (const file of state.files) {
      const li = document.createElement("li");
      li.textContent = `${file.name} (${size(file.size)})`;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "Remove";
      remove.addEventListener("click", () => removeFile(file.id));
      li.append(remove);
      list.append(li);
    }
    if (state.running) {
      status.textContent = `Analysing… ${number(state.lines_read)} log lines read`;
    } else if (!state.files.length) {
      status.textContent = "No log files yet.";
    } else {
      status.textContent = state.summary.join(" ");
    }
    showPeriod(state.period);
    save.disabled = state.running || state.report === 0;
    if (state.report !== shownReport) {
      shownReport = state.report;
      showReport(shownReport);
    }
  }

  function showPeriod(period) {
    const typing = [start, end].includes(document.activeElement);
    if (!typing) {
      start.value = period.from;
      end.value = period.to;
    }
    const message = period.error;
    periodError.hidden = message === null;
    periodError.textContent = message === null ? "" : message;
    const both = message !== null && message.includes(" is later than ");
    start.classList.toggle("invalid",
      message !== null && (both || message.startsWith("--from")));
    end.classList.toggle("invalid",
      message !== null && (both || message.startsWith("--to")));
  }

  let periodTimer = null;
  async function sendPeriod() {
    clearTimeout(periodTimer);
    const query = `from=${encodeURIComponent(start.value)}` +
      `&to=${encodeURIComponent(end.value)}`;
    show(await call("POST", `period?${query}`));
    await poll();
  }

  // The groups of the report the user expanded, kept across analyses until
  // the page is reloaded; the report frame tells them and gets them back.
  let openGroups = [];
  window.addEventListener("message", (event) => {
    if (event.source !== frame.contentWindow) return;
    if (!Array.isArray(event.data && event.data.logiosaOpenGroups)) return;
    openGroups = event.data.logiosaOpenGroups;
  });
  frame.addEventListener("load", () => {
    frame.contentWindow.postMessage({ logiosaOpenGroups: openGroups }, "*");
  });

  async function showReport(number) {
    if (number === 0) {
      frame.hidden = true;
      frame.srcdoc = "";
      return;
    }
    const response = await fetch(`report?r=${number}`);
    if (!response.ok || number !== shownReport) return;
    frame.srcdoc = await response.text();
    frame.hidden = false;
  }

  async function call(method, path, body) {
    const response = await fetch(path, { method, body });
    const state = await response.json();
    if (!response.ok) throw new Error(state.message);
    return state;
  }

  async function poll() {
    if (polling) return;
    polling = true;
    try {
      for (;;) {
        const state = await call("GET", "state");
        show(state);
        if (!state.running) break;
        await new Promise((done) => setTimeout(done, 300));
      }
    } finally {
      polling = false;
    }
  }

  async function analyse() {
    show(await call("POST", "analyse"));
    await poll();
  }

  async function removeFile(id) {
    await call("DELETE", `files/${id}`);
    await analyse();
  }

  async function upload(files) {
    const problems = [];
    notAdded = problems;
    for (const [name, file] of files) {
      try {
        await call("POST", `files?name=${encodeURIComponent(name)}`, file);
      } catch (error) {
        problems.push(`${name}: ${error.message}`);
      }
    }
    await analyse();
  }

  function readFolder(entry) {
    return new Promise((resolve) => {
      const reader = entry.createReader();
      const entries = [];
      const next = () => reader.readEntries((batch) => {
        if (!batch.length) { resolve(entries); return; }
        entries.push(...batch);
        next();
      }, () => resolve(entries));
      next();
    });
  }

  async function collect(entry, found) {
    if (entry.name.startsWith(".")) return;
    if (entry.isFile) {
      const file = await new Promise((ok, fail) => entry.file(ok, fail));
      found.push([entry.fullPath.replace(/^\\//, ""), file]);
    } else if (entry.isDirectory) {
      const children = await readFolder(entry);
      children.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
      for (const child of children) await collect(child, found);
    }
  }

  document.addEventListener("dragover", (event) => {
    event.preventDefault();
    document.body.classList.add("dragging");
  });
  document.addEventListener("dragleave", (event) => {
    if (event.relatedTarget === null) document.body.classList.remove("dragging");
  });
  document.addEventListener("drop", async (event) => {
    event.preventDefault();
    document.body.classList.remove("dragging");
    const found = [];
    for (const item of Array.from(event.dataTransfer.items)) {
      if (item.kind !== "file") continue;
      const entry = item.webkitGetAsEntry ? item.webkitGetAsEntry() : null;
      if (entry) {
        await collect(entry, found);
      } else {
        const file = item.getAsFile();
        if (file) found.push([file.name, file]);
      }
    }
    if (found.length) await upload(found);
  });
  for (const field of [start, end]) {
    field.addEventListener("input", () => {
      clearTimeout(periodTimer);
      periodTimer = setTimeout(sendPeriod, 800);
    });
    field.addEventListener("change", sendPeriod);
  }
  save.addEventListener("click", () => {
    const link = document.createElement("a");
    link.href = "report/download";
    link.download = "";
    document.body.append(link);
    link.click();
    link.remove();
  });
  document.getElementById("choose").addEventListener("click", () => picker.click());
  picker.addEventListener("change", async () => {
    const files = Array.from(picker.files).map((file) => [file.name, file]);
    picker.value = "";
    if (files.length) await upload(files);
  });
  const rules = document.getElementById("rules");
  const lists = ["must_show", "show", "ignore"];
  const saveRules = document.getElementById("save-rules");
  const undoRules = document.getElementById("undo-rules");
  const rulesStatus = document.getElementById("rules-status");
  const rulesMessage = document.getElementById("rules-message");
  const confirmBox = document.getElementById("confirm");
  const confirmList = document.getElementById("confirm-list");
  const maxLines = document.getElementById("max-lines");
  const fieldOf = (id) => document.getElementById(id);
  let savedRules = null;

  function readFields() {
    const form = { critical: {} };
    for (const name of lists) {
      form[name] = {
        case_sensitive: fieldOf(`${name}-case-sensitive`).checked,
        match_part_of_words: fieldOf(`${name}-match-part-of-words`).checked,
        keywords: fieldOf(`${name}-keywords`).value,
      };
    }
    form.show_log_levels = Array.from(
      document.querySelectorAll("#show-log-levels input[data-level]"))
      .filter((box) => box.checked).map((box) => box.dataset.level);
    for (const rule of Object.keys(savedRules.critical)) {
      form.critical[rule] = fieldOf(`critical-${rule}`).checked;
    }
    const limit = Number.parseInt(maxLines.value, 10);
    form.max_lines = Number.isNaN(limit) ? 0 : limit;
    form.version = savedRules.version;
    return form;
  }

  function fillFields(form) {
    for (const name of lists) {
      fieldOf(`${name}-case-sensitive`).checked = form[name].case_sensitive;
      fieldOf(`${name}-match-part-of-words`).checked =
        form[name].match_part_of_words;
      fieldOf(`${name}-keywords`).value = form[name].keywords;
    }
    for (const box of document.querySelectorAll(
      "#show-log-levels input[data-level]")) {
      box.checked = form.show_log_levels.includes(box.dataset.level);
    }
    for (const [rule, critical] of Object.entries(form.critical)) {
      fieldOf(`critical-${rule}`).checked = critical;
    }
    maxLines.value = String(form.max_lines);
  }

  function canonical(value) {
    if (Array.isArray(value)) return value.map(canonical);
    if (value === null || typeof value !== "object") return value;
    return Object.fromEntries(Object.keys(value).sort()
      .filter((key) => !["version", "accepted_log_levels"].includes(key))
      .map((key) => [key, canonical(value[key])]));
  }

  function same(a, b) {
    return JSON.stringify(canonical(a)) === JSON.stringify(canonical(b));
  }

  function showMistakes(mistakes) {
    for (const name of [...lists, "show_log_levels", "max_lines"]) {
      const error = fieldOf(`${name}-error`);
      const found = mistakes[name] || [];
      error.hidden = !found.length;
      error.textContent = found.join(" ");
      const field = name === "max_lines" ? maxLines
        : lists.includes(name) ? fieldOf(`${name}-keywords`) : null;
      if (field) field.classList.toggle("invalid", found.length > 0);
    }
  }

  function showRulesMessage(message, reload) {
    rulesMessage.hidden = message === null;
    rulesMessage.querySelector("p").textContent = message || "";
    fieldOf("reload-rules").hidden = !reload;
  }

  function markChanges(note) {
    const changed = savedRules !== null && !same(readFields(), savedRules);
    saveRules.disabled = !changed;
    undoRules.disabled = !changed;
    rulesStatus.classList.toggle("unsaved", changed);
    rules.classList.toggle("unsaved", changed);
    rulesStatus.textContent = changed ? "Changes not saved" : (note || "");
  }

  async function loadRules(note) {
    const response = await fetch("rules");
    const answer = await response.json();
    confirmBox.hidden = true;
    showMistakes({});
    if (!response.ok) {
      savedRules = null;
      showRulesMessage(answer.message, true);
      markChanges();
      return;
    }
    savedRules = answer;
    fillFields(answer);
    showRulesMessage(null, false);
    markChanges(note);
  }

  async function sendRules(confirmed) {
    confirmBox.hidden = true;
    saveRules.disabled = true;
    const body = JSON.stringify({ ...readFields(), confirmed });
    const response = await fetch("rules", { method: "POST", body });
    const answer = await response.json();
    showMistakes(answer.mistakes || {});
    if (answer.saved) {
      await loadRules(`Saved; the file as it was is kept as ${answer.copy}`);
      await poll();
    } else if (answer.confirm) {
      confirmList.replaceChildren(...answer.confirm.map((change) => {
        const li = document.createElement("li");
        li.textContent = change;
        return li;
      }));
      confirmBox.hidden = false;
      markChanges();
    } else if (answer.mistakes) {
      markChanges();
    } else {
      showRulesMessage(answer.message, Boolean(answer.changed));
      markChanges();
    }
  }

  const handle = document.getElementById("rules-handle");
  const layout = document.getElementById("layout");
  const limits = [Number(handle.getAttribute("aria-valuemin")),
    Number(handle.getAttribute("aria-valuemax"))];
  let width = Number(handle.getAttribute("aria-valuenow"));

  function setWidth(value) {
    width = Math.round(Math.min(limits[1], Math.max(limits[0], value)));
    document.body.style.setProperty("--rules-width", `${width}%`);
    handle.setAttribute("aria-valuenow", String(width));
  }
  const keepWidth = () => call("POST", `layout?width=${width}`);
  const onLeft = () => document.body.classList.contains("rules-left");

  handle.addEventListener("pointerdown", (event) => {
    handle.setPointerCapture(event.pointerId);
    handle.classList.add("dragging");
  });
  handle.addEventListener("pointermove", (event) => {
    if (!handle.hasPointerCapture(event.pointerId)) return;
    const box = layout.getBoundingClientRect();
    const from = onLeft() ? event.clientX - box.left : box.right - event.clientX;
    setWidth((from / box.width) * 100);
  });
  handle.addEventListener("pointerup", (event) => {
    handle.releasePointerCapture(event.pointerId);
    handle.classList.remove("dragging");
    keepWidth();
  });
  handle.addEventListener("keydown", (event) => {
    const step = { ArrowLeft: -2, ArrowRight: 2 }[event.key];
    if (step === undefined) return;
    event.preventDefault();
    setWidth(width + (onLeft() ? step : -step));
    keepWidth();
  });

  const foldRules = document.getElementById("rules-fold");
  const atSide = () => /rules-(left|right)/.test(document.body.className);

  function showLayout(state) {
    document.body.className = `rules-${state.rules_position}` +
      (state.rules_folded ? " rules-folded" : "");
    setWidth(state.rules_width);
    foldRules.setAttribute("aria-expanded",
      String(atSide() || !state.rules_folded));
  }

  foldRules.addEventListener("click", async () => {
    if (atSide()) return;
    const folded = !document.body.classList.contains("rules-folded");
    showLayout(await call("POST", `layout?folded=${folded}`));
  });

  for (const button of document.querySelectorAll(".positions button")) {
    button.addEventListener("click", async () => {
      const state = await call("POST", `layout?rules=${button.dataset.position}`);
      showLayout(state);
      for (const other of document.querySelectorAll(".positions button")) {
        other.setAttribute("aria-pressed",
          String(other.dataset.position === state.rules_position));
      }
    });
  }

  if (saveRules) {
    rules.addEventListener("input", () => markChanges());
    rules.addEventListener("change", () => markChanges());
    saveRules.addEventListener("click", () => sendRules(false));
    undoRules.addEventListener("click", () => {
      fillFields(savedRules);
      showMistakes({});
      confirmBox.hidden = true;
      markChanges();
    });
    fieldOf("confirm-save").addEventListener("click", () => sendRules(true));
    fieldOf("confirm-cancel").addEventListener("click", () => {
      confirmBox.hidden = true;
    });
    fieldOf("reload-rules").addEventListener("click", () => loadRules());
    loadRules();
  }
  poll();
})();
"""
