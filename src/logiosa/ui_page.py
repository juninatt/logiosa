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

Warnings, incomplete input, a mistake in a rule file and the files that
could not be added stand in a red box at the top that cannot be closed or
folded away; the files not added stay there until the next files are
dropped or chosen. Every text from the server is set as text, never as
HTML.
"""

import html
from collections.abc import Iterator, Sequence
from dataclasses import fields
from pathlib import Path

from logiosa.rules import LOG_FORMAT_FILE, FilteringRules, KeywordList
from logiosa.web_style import BASE_STYLE


def render_page(
    rules_path: Path,
    rules: FilteringRules | None,
    warnings: Sequence[str],
    error: str | None,
) -> str:
    """Return the page of ``lo ui``.

    Args:
        rules_path: The filtering_rules.yaml used.
        rules: The rules read, or None when a rule file has a mistake.
        warnings: The warnings from reading the rule files.
        error: The message about the mistake, or None.

    Returns:
        The page as one HTML document.
    """
    body = [
        '<div class="bar"><h1>Logiosa</h1></div>',
        '<div id="alerts">',
        *alerts(warnings, [], error),
        "</div>",
        _FILES,
        _REPORT,
        *_rules(rules_path, rules),
    ]
    return _PAGE.format(body="\n".join(body), style=_STYLE, script=_SCRIPT)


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


def _rules(rules_path: Path, rules: FilteringRules | None) -> Iterator[str]:
    yield "<section>"
    yield "<h2>Rules</h2>"
    yield "<dl>"
    yield f"<dt>Filter lists</dt><dd>{html.escape(str(rules_path))}</dd>"
    log_format = rules_path.parent / LOG_FORMAT_FILE
    yield f"<dt>Log format</dt><dd>{html.escape(str(log_format))}</dd>"
    yield "</dl>"
    if rules is not None:
        yield "<table>"
        yield (
            "<tr><th>List</th><th>case_sensitive</th><th>match_part_of_words</th>"
            "<th>Values</th></tr>"
        )
        for keyword_list in (rules.must_show, rules.show, rules.ignore):
            yield _keyword_row(keyword_list)
        for name, values in (
            ("accepted_log_levels", rules.accepted_log_levels),
            ("show_log_levels", rules.show_log_levels),
        ):
            yield _row(name, "always", "never", values, _BADGE.get(name))
        yield _keyword_row(rules.end_of_file_keywords)
        yield "</table>"
        yield "<h3>Static rules</h3>"
        yield "<ul>"
        for flag in fields(rules.critical):
            critical = getattr(rules.critical, flag.name)
            group = "critical finding" if critical else "static finding"
            badge = "critical" if critical else "static"
            limit = (
                f" (max_lines {rules.max_entry_lines})"
                if flag.name == "long_log_entry"
                else ""
            )
            yield (
                f"<li><code>{flag.name}</code>{limit}: "
                f'<span class="group-badge {badge}">{group}</span></li>'
            )
        yield "</ul>"
        rule = rules.effective_level
        level = f"{rule.opening}…{rule.closing} after {rule.after!r}"
        yield "<h3>Log format</h3>"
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
        "<p>Change the rules in a text editor; they are read again at the next "
        "analysis and when this page is reloaded.</p>"
    )
    yield "</section>"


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
<body>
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
  poll();
})();
"""
