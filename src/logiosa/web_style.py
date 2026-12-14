"""The look shared by the page of ``lo ui`` and the HTML report.

Both use these colours, cards, buttons and marks, so the report shown in a
frame on the page looks like one with it. The accent colour, indigo, is none
of the colours that mark matches, so a heading or a button can never be
taken for a match.
"""

BASE_STYLE = """
:root {
  --page: #f3f4f8; --card: #ffffff; --text: #1f2330; --muted: #5c6273;
  --line: #e2e5ee; --stripe: #f7f8fb;
  --accent: #4338ca; --accent-soft: #eef0fe;
  --critical: #d32f2f; --static: #ef6c00; --findings: #1e88e5;
  --show-log-levels: #43a047; --alert: #c62828; --alert-soft: #fdecea;
}
* { box-sizing: border-box; }
body {
  font-family: system-ui, "Segoe UI", sans-serif; margin: 0; padding: 0 0 3rem;
  background: var(--page); color: var(--text); line-height: 1.45;
}
body > * { margin-left: 1.5rem; margin-right: 1.5rem; }
.bar {
  margin: 0 0 1.25rem; padding: 0.9rem 1.5rem;
  background: var(--accent); color: #fff;
}
.bar h1 { margin: 0; font-size: 1.4rem; font-weight: 650; letter-spacing: 0.01em; }
header, section, details.group {
  background: var(--card); border: 1px solid var(--line); border-radius: 10px;
  padding: 0.75rem 1.25rem 1rem; margin-top: 1rem;
  box-shadow: 0 1px 2px rgba(20, 24, 40, 0.05);
}
h2 { font-size: 1.15rem; margin: 0.25rem 0 0.5rem; }
h3 {
  font-size: 0.9rem; margin: 1rem 0 0.3rem; color: var(--muted);
  font-family: ui-monospace, "Cascadia Mono", monospace;
}
dl {
  display: grid; grid-template-columns: max-content 1fr; gap: 0.2rem 1rem;
  margin: 0.25rem 0 0.5rem;
}
dt { font-weight: 600; color: var(--muted); }
dd { margin: 0; overflow-wrap: anywhere; }
code { font-family: ui-monospace, "Cascadia Mono", monospace; font-size: 0.9em; }
input {
  font: inherit; padding: 0.35rem 0.6rem; border: 1px solid var(--line);
  border-radius: 6px; background: var(--card); color: var(--text);
}
button {
  font: inherit; padding: 0.3rem 0.8rem; border-radius: 6px; cursor: pointer;
  border: 1px solid var(--accent); background: var(--card); color: var(--accent);
}
button:hover { background: var(--accent-soft); }
button:disabled { cursor: default; opacity: 0.45; background: var(--card); }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.alert { border-left: 6px solid var(--alert); background: var(--alert-soft); }
mark { color: inherit; border-radius: 3px; padding: 0 1px; }
mark.ignore { background: #e0e0e0; text-decoration: line-through; color: #555; }
mark.show-log-levels { background: #c8e6c9; }
mark.show { background: #bbdefb; }
mark.static { background: #ffe0b2; }
mark.must-show { background: #ffcdd2; }
"""
"""The CSS of the shared look: colours, cards, buttons, fields and marks."""
