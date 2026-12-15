"""The local web server of ``lo ui``.

The server answers only on 127.0.0.1, on a free port it picks itself, and
only requests whose address starts with a random key and whose ``Host``
header names that address. No other web page and no other program on the
computer can then use it (D-022). It analyses with the same code as ``lo
scan``, so critical findings and static findings are always shown in the
browser too.

Every address starts with ``/<key>/``:

- ``GET  /<key>/`` the page;
- ``GET  /<key>/state`` the files, the progress and the warnings, as JSON;
- ``GET  /<key>/report`` the latest report, the same HTML as ``lo scan
  --html`` writes;
- ``GET  /<key>/report/download`` the same report as a file to save;
- ``POST /<key>/files?name=<name>`` one dropped file, as the request body;
- ``DELETE /<key>/files/<id>`` removes one dropped file;
- ``POST /<key>/analyse`` analyses every dropped file;
- ``POST /<key>/period?from=<time>&to=<time>`` sets the time period and
  analyses again when it can be used;
- ``GET  /<key>/rules`` the rules of filtering_rules.yaml as the fields on
  the page show them, as JSON;
- ``POST /<key>/rules`` saves the fields, sent as JSON, to
  filtering_rules.yaml and analyses again;
- ``POST /<key>/layout?rules=<position>&width=<per cent>&folded=<true|false>``
  moves the Rules section to the top, left, right or bottom of the page,
  the border of its column along a side, or folds it at the top or the
  bottom, until the server stops.
"""

import json
import re
import secrets
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from logiosa.rules import RulesError
from logiosa.ui_page import render_page
from logiosa.ui_workspace import FileNameError, Workspace

_HOST = "127.0.0.1"
_MOST_DISCARDED = 1 << 20
_MOST_RULES = 1 << 20
_FILE_ROUTE = re.compile(r"files/(\d{1,9})")

_SECURITY = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}

_PAGE_POLICY = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)

_REPORT_POLICY = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
)


class UiServer:
    """The local web server of ``lo ui``.

    Attributes:
        rules_path: The filtering_rules.yaml to use; log_format.yaml is read
            from the same folder.
        key: The random key every address must start with.
        workspace: The dropped log files and their analysis.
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
        self.workspace = Workspace(rules_path)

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

    def close(self) -> bool:
        """Close the port and remove the copies of the dropped log files.

        Returns:
            True when the temporary folder with the copies is gone.
        """
        self._server.server_close()
        return self.workspace.close()

    def page(self) -> str:
        """Read the rule files again and return the page.

        Returns:
            The page as one HTML document.
        """
        loaded, warnings, error = self.workspace.check_rules()
        rules = None if loaded is None else loaded.rules
        return render_page(
            self.rules_path, rules, warnings, error, *self.workspace.rules_layout
        )


class _Server(ThreadingHTTPServer):
    """The HTTP server, with a reference back to ``UiServer``."""

    daemon_threads = True
    ui: UiServer


class _Handler(BaseHTTPRequestHandler):
    """Answers one request."""

    server: _Server

    def do_GET(self) -> None:
        """Answer the page, the state, the report or the rules."""
        route = self._route()
        workspace = self.server.ui.workspace
        if route == "":
            page = self.server.ui.page().encode("utf-8")
            self._send(HTTPStatus.OK, "text/html", page, _PAGE_POLICY)
        elif route == "state":
            self._json(HTTPStatus.OK, workspace.state())
        elif route == "report" and (report := workspace.report()) is not None:
            self._send(
                HTTPStatus.OK, "text/html", report.encode("utf-8"), _REPORT_POLICY
            )
        elif route == "report/download":
            self._download(workspace)
        elif route == "rules":
            try:
                self._json(HTTPStatus.OK, workspace.rules_form())
            except RulesError as error:
                self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {"message": str(error)})
        else:
            self._not_found()

    def do_POST(self) -> None:
        """Take a dropped file, start an analysis, or save the rules."""
        route = self._route()
        workspace = self.server.ui.workspace
        if route == "analyse":
            workspace.analyse()
            self._json(HTTPStatus.OK, workspace.state())
        elif route == "period":
            query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
            start = query.get("from", [""])[0]
            end = query.get("to", [""])[0]
            if workspace.set_period(start, end):
                workspace.analyse()
            self._json(HTTPStatus.OK, workspace.state())
        elif route == "files":
            self._take_file(workspace)
        elif route == "rules":
            self._save_rules(workspace)
        elif route == "layout":
            self._layout(workspace)
        else:
            self._not_found()

    def do_DELETE(self) -> None:
        """Remove a dropped file."""
        route = self._route()
        workspace = self.server.ui.workspace
        found = _FILE_ROUTE.fullmatch(route or "")
        if found is not None and workspace.remove(int(found.group(1))):
            self._json(HTTPStatus.OK, workspace.state())
        else:
            self._not_found()

    def _download(self, workspace: Workspace) -> None:
        """Send the latest report as a file to save, never during an analysis."""
        saved = workspace.report_to_save()
        if saved is None:
            self._json(HTTPStatus.CONFLICT, {"message": "no finished report to save"})
            return
        name, report = saved
        self._send(
            HTTPStatus.OK,
            "text/html",
            report.encode("utf-8"),
            _REPORT_POLICY,
            {"Content-Disposition": f'attachment; filename="{name}"'},
        )

    def _layout(self, workspace: Workspace) -> None:
        """Move or fold the Rules section, or the border of its column."""
        query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
        positions = query.get("rules", [])
        widths = query.get("width", [])
        folds = query.get("folded", [])
        width = widths[0] if len(widths) == 1 else None
        fold = folds[0] if len(folds) == 1 else None
        if (
            max(len(positions), len(widths), len(folds)) == 1
            and all(len(values) <= 1 for values in (positions, widths, folds))
            and (width is None or width.isdigit())
            and fold in (None, "true", "false")
            and workspace.set_layout(
                positions[0] if positions else None,
                None if width is None else int(width),
                None if fold is None else fold == "true",
            )
        ):
            self._json(HTTPStatus.OK, workspace.state())
        else:
            message = (
                "the position must be top, left, right or bottom, the width "
                "a whole number from 20 to 70, and folded true or false"
            )
            self._json(HTTPStatus.BAD_REQUEST, {"message": message})

    def _save_rules(self, workspace: Workspace) -> None:
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > _MOST_RULES:
            self._json(HTTPStatus.BAD_REQUEST, {"message": "the fields are too large"})
            self.close_connection = True
            return
        try:
            content = json.loads(self.rfile.read(int(length)).decode("utf-8"))
            answer = workspace.save_rules(content)
        except (ValueError, UnicodeDecodeError) as error:
            self._json(HTTPStatus.BAD_REQUEST, {"message": str(error)})
            return
        if answer["saved"] or "confirm" in answer:
            status = HTTPStatus.OK
        elif answer.get("changed"):
            status = HTTPStatus.CONFLICT
        else:
            status = HTTPStatus.UNPROCESSABLE_ENTITY
        self._json(status, answer)

    def _take_file(self, workspace: Workspace) -> None:
        query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
        names = query.get("name", [])
        length = self.headers.get("Content-Length", "")
        if not length.isdigit():
            self._json(HTTPStatus.LENGTH_REQUIRED, {"message": "the size is needed"})
            return
        size = int(length)
        try:
            if len(names) != 1:
                raise FileNameError("a file name is needed")
            workspace.add(names[0], self.rfile, size)
        except (FileNameError, OSError) as error:
            self._discard(size)
            self._json(HTTPStatus.BAD_REQUEST, {"message": str(error)})
            return
        self._json(HTTPStatus.OK, workspace.state())

    def _discard(self, size: int) -> None:
        """Read what is left of a refused file, so the browser hears why."""
        self.connection.settimeout(5)
        try:
            while size > 0 and (chunk := self.rfile.read(min(size, 1 << 20))):
                size -= len(chunk)
        except OSError:
            self.close_connection = True

    def _route(self) -> str | None:
        """Return the address after the key, or None for a request not ours."""
        ui = self.server.ui
        if self.headers.get("Host") != f"{_HOST}:{ui.port}":
            return None
        path = urlsplit(self.path).path
        prefix = f"/{ui.key}/"
        return path.removeprefix(prefix) if path.startswith(prefix) else None

    def _not_found(self) -> None:
        length = self.headers.get("Content-Length", "")
        if length.isdigit():
            self._discard(min(int(length), _MOST_DISCARDED))
        self._send(HTTPStatus.NOT_FOUND, "text/plain", b"Not found", None)

    def _json(self, status: HTTPStatus, content: object) -> None:
        body = json.dumps(content).encode("utf-8")
        self._send(status, "application/json", body, None)

    def _send(
        self,
        status: HTTPStatus,
        kind: str,
        body: bytes,
        policy: str | None,
        extra: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", policy or "default-src 'none'")
        for name, value in _SECURITY.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Write nothing: the terminal shows only what ``lo ui`` says."""
