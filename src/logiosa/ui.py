"""The page in the browser that ``lo ui`` serves.

The server answers only on 127.0.0.1, on a free port it picks itself, and
only requests whose address starts with a random key and whose ``Host``
header names that address. No other web page and no other program on the
computer can then use it. It analyses with the same code as ``lo scan``,
so critical findings and static findings are always shown in the browser
too.

filtering_rules.yaml and log_format.yaml are read again every time the page
is loaded, so a change saved in a text editor shows at once. A mistake in
a file is shown on the page; the server keeps running.
"""

import html
import secrets
from collections.abc import Iterator, Sequence
from dataclasses import fields
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from logiosa.rules import (
    LOG_FORMAT_FILE,
    FilteringRules,
    KeywordList,
    RulesError,
    load_filtering_rules,
)
from logiosa.static_rules import write_static_rules_or_warn

_HOST = "127.0.0.1"

_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class UiServer:
    """The local web server of ``lo ui``.

    Attributes:
        rules_path: The filtering_rules.yaml to use; log_format.yaml is read
            from the same folder.
        key: The random key every address must start with.
    """

    def __init__(self, rules_path: Path) -> None:
        """Open the server on a free port of 127.0.0.1.

        Args:
            rules_path: The filtering_rules.yaml to use.

        Raises:
            OSError: If no port can be opened.
        """
        self.rules_path = rules_path
        self.key = secrets.token_urlsafe(32)
        self._server = _Server((_HOST, 0), _Handler)
        self._server.ui = self

    @property
    def port(self) -> int:
        """The port the server answers on."""
        return int(self._server.server_address[1])

    @property
    def url(self) -> str:
        """The address of the page, with the key."""
        return f"http://{_HOST}:{self.port}/{self.key}/"

    def serve_forever(self) -> None:
        """Answer requests until ``shutdown`` is called or Ctrl+C is pressed."""
        self._server.serve_forever()

    def shutdown(self) -> None:
        """Stop ``serve_forever`` from another thread."""
        self._server.shutdown()

    def close(self) -> None:
        """Close the port."""
        self._server.server_close()

    def page(self) -> str:
        """Read the rule files again and return the page.

        Returns:
            The page as one HTML document.
        """
        try:
            loaded = load_filtering_rules(self.rules_path)
        except RulesError as error:
            return render_page(self.rules_path, None, [], str(error))
        warnings = [
            *loaded.warnings,
            *write_static_rules_or_warn(self.rules_path.parent, loaded.rules.critical),
        ]
        return render_page(self.rules_path, loaded.rules, warnings, None)


class _Server(ThreadingHTTPServer):
    """The HTTP server, with a reference back to ``UiServer``."""

    daemon_threads = True
    ui: UiServer


class _Handler(BaseHTTPRequestHandler):
    """Answers one request."""

    server: _Server

    def do_GET(self) -> None:
        """Answer a GET request: the page, or 404 without the key."""
        ui = self.server.ui
        if not self._is_ours(ui) or urlsplit(self.path).path != f"/{ui.key}/":
            self._send(HTTPStatus.NOT_FOUND, "text/plain", b"Not found")
            return
        self._send(HTTPStatus.OK, "text/html", ui.page().encode("utf-8"))

    def _is_ours(self, ui: UiServer) -> bool:
        """Tell whether the request names this server in its Host header."""
        return self.headers.get("Host") == f"{_HOST}:{ui.port}"

    def _send(self, status: HTTPStatus, kind: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for name, value in _HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Write nothing: the terminal shows only what ``lo ui`` says."""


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
        *_alerts(warnings, error),
        *_rules(rules_path, rules),
    ]
    return _PAGE.format(body="\n".join(body), style=_STYLE)


def _alerts(warnings: Sequence[str], error: str | None) -> Iterator[str]:
    if error is not None:
        yield '<section class="alert">'
        yield "<h2>The rules cannot be used</h2>"
        yield f"<p>{html.escape(error)}</p>"
        yield "<p>Nothing is analysed until the file is corrected.</p>"
        yield "</section>"
    if warnings:
        yield '<section class="alert">'
        yield f"<h2>Warnings ({len(warnings)})</h2>"
        yield "<ul>"
        for warning in warnings:
            yield f"<li>{html.escape(warning)}</li>"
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
    yield "<p>Change the rules in a text editor; reload this page to see them.</p>"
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
"""
