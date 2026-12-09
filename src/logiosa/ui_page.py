"""The page of ``lo ui``: log files, warnings, the report and the rules.

Log files are dropped anywhere on the page, or chosen in a file dialog. A
dropped folder is read with every file in it, as ``lo scan`` reads a
folder. After each change of the files the page asks the server to
analyse them all and shows its progress; the report is the same HTML that
``lo scan --html`` writes, shown in a frame that cannot reach the page.

Warnings, incomplete input and a mistake in a rule file stand in a red box
at the top that cannot be closed or folded away. Every text from the server
is set as text, never as HTML.
"""

import html
from collections.abc import Iterator, Sequence
from dataclasses import fields
from pathlib import Path

from logiosa.rules import LOG_FORMAT_FILE, FilteringRules, KeywordList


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
        "<h1>Logiosa</h1>",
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
            yield _row(name, "always", "never", values)
        yield _keyword_row(rules.log_request)
        yield "</table>"
        yield "<h3>Static rules</h3>"
        yield "<ul>"
        for flag in fields(rules.critical):
            critical = getattr(rules.critical, flag.name)
            group = "critical finding" if critical else "static finding"
            yield f"<li><code>{flag.name}</code>: {group}</li>"
        yield "</ul>"
        rule = rules.effective_level
        level = f"{rule.opening}…{rule.closing} after {rule.after!r}"
        yield "<h3>Log format</h3>"
        yield "<ul>"
        yield f"<li>Effective log level: <code>{html.escape(level)}</code></li>"
        yield f"<li>Timestamp: word {rules.timestamp.word}</li>"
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
    )


def _row(name: str, case: str, words: str, values: Sequence[str]) -> str:
    shown = ", ".join(f"<code>{html.escape(value)}</code>" for value in values)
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
</section>"""

_REPORT = """\
<section>
<h2>Report</h2>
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

_STYLE = """
body { font-family: system-ui, sans-serif; margin: 0 1.5rem 3rem; color: #1b1b1b; }
h1 { margin: 1rem 0 0.5rem; }
h2 { font-size: 1.2rem; margin: 1.5rem 0 0.5rem; }
h3 { font-size: 1rem; margin: 1rem 0 0.25rem; }
dl { display: grid; grid-template-columns: max-content 1fr; gap: 0.2rem 1rem; }
dt { font-weight: 600; }
dd { margin: 0; overflow-wrap: anywhere; }
table { border-collapse: collapse; }
th, td { text-align: left; padding: 2px 10px 2px 0; vertical-align: top; }
.alert { border-left: 6px solid #c62828; background: #fdecea; }
.alert { padding: 0 1rem 0.5rem; margin-top: 1rem; }
#drop { border: 2px dashed #888; padding: 1.5rem; text-align: center; }
body.dragging #drop { border-color: #1565c0; background: #e3f2fd; }
#files { list-style: none; padding: 0; }
#files li { padding: 2px 0; }
#files button { margin-left: 0.5rem; }
#report { width: 100%; height: 80vh; border: 1px solid #ccc; }
"""

_SCRIPT = """
(() => {
  const alerts = document.getElementById("alerts");
  const list = document.getElementById("files");
  const status = document.getElementById("status");
  const frame = document.getElementById("report");
  const picker = document.getElementById("picker");
  const number = (n) => n.toLocaleString("en").replace(/,/g, " ");
  let shownReport = 0;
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
    if (state.report !== shownReport) {
      shownReport = state.report;
      showReport(shownReport);
    }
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
    for (const [name, file] of files) {
      try {
        await call("POST", `files?name=${encodeURIComponent(name)}`, file);
      } catch (error) {
        problems.push(`${name}: ${error.message}`);
      }
    }
    await analyse();
    if (problems.length) alerts.prepend(box("Files not added", problems));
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
  document.getElementById("choose").addEventListener("click", () => picker.click());
  picker.addEventListener("change", async () => {
    const files = Array.from(picker.files).map((file) => [file.name, file]);
    picker.value = "";
    if (files.length) await upload(files);
  });
  poll();
})();
"""
