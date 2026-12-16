import http.client
import io
import json
import re
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from typer.testing import CliRunner

from logiosa.cli import app
from logiosa.scan import ScanResult, scan_files
from logiosa.ui import UiServer

RULES = """\
must_show:
  case_sensitive: true
  keywords: [overheated, "<b>x</b>"]
show:
  case_sensitive: false
  match_part_of_words: true
  keywords: [timeout]
ignore:
  case_sensitive: true
  keywords: []
accepted_log_levels: [DEBUG, INFO, WARN, ERROR]
show_log_levels: [WARNING]
static_rules:
  missing_log_level: {critical: true}
  invalid_log_level: {critical: false}
  embedded_log_level: {critical: false}
  invalid_timestamp: {critical: true}
  interrupted_log_line: {critical: true}
  missing_end_of_file: {critical: true}
  long_log_entry: {critical: true}
"""

LOG_FORMAT = """\
effective_level:
  after: ": "
  brackets: "[]"
timestamp:
  word: 1
# Every log line is a log entry of its own.
entry_start:
  pattern: '^'
end_of_file_keywords:
  case_sensitive: true
  keywords: [fetched]
"""


@pytest.fixture
def rules(tmp_path: Path) -> Path:
    (tmp_path / "log_format.yaml").write_text(LOG_FORMAT, encoding="utf-8")
    path = tmp_path / "filtering_rules.yaml"
    path.write_text(RULES, encoding="utf-8")
    return path


@pytest.fixture
def server(rules: Path) -> Iterator[UiServer]:
    ui = UiServer(rules)
    thread = threading.Thread(target=ui.serve_forever, daemon=True)
    thread.start()
    yield ui
    ui.shutdown()
    ui.close()
    thread.join()


def _get(
    ui: UiServer, path: str, host: str | None = None
) -> tuple[int, dict[str, str], str]:
    return _call(ui, "GET", path, host=host)


def _call(
    ui: UiServer,
    method: str,
    path: str,
    body: bytes | None = None,
    host: str | None = None,
) -> tuple[int, dict[str, str], str]:
    connection = http.client.HTTPConnection("127.0.0.1", ui.port, timeout=10)
    try:
        headers = {} if host is None else {"Host": host}
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        text = response.read().decode("utf-8")
        return response.status, dict(response.getheaders()), text
    finally:
        connection.close()


def upload(ui: UiServer, name: str, content: bytes) -> tuple[int, dict[str, object]]:
    """Send one file to the server as the page does."""
    status, _, text = _call(
        ui, "POST", f"/{ui.key}/files?name={quote(name)}", body=content
    )
    return status, json.loads(text)


def analyse(ui: UiServer) -> dict[str, object]:
    """Ask for an analysis, as the page does, and wait until it is done."""
    _call(ui, "POST", f"/{ui.key}/analyse")
    assert ui.workspace.wait()
    state: dict[str, object] = json.loads(_get(ui, f"/{ui.key}/state")[2])
    return state


def _names(state: dict[str, object]) -> list[str]:
    files = state["files"]
    assert isinstance(files, list)
    return [str(f["name"]) for f in files]


def report(ui: UiServer) -> str:
    status, _, text = _get(ui, f"/{ui.key}/report")
    assert status == 200, text
    return text


# Only this computer, and only with the key


def test_server_answers_only_on_127_0_0_1_with_a_random_key(rules: Path) -> None:
    first, second = UiServer(rules), UiServer(rules)
    try:
        assert first.url.startswith(f"http://127.0.0.1:{first.port}/")
        assert first.port != second.port
        assert first.key != second.key
        assert len(first.key) >= 40
    finally:
        first.close()
        second.close()


def test_page_is_served_with_the_key(server: UiServer) -> None:
    status, headers, body = _get(server, f"/{server.key}/")

    assert status == 200
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert headers["Cache-Control"] == "no-store"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert "<h1>Logiosa</h1>" in body


@pytest.mark.parametrize(
    "path",
    ["/", "/{key}", "/{key}x/", "/x{key}/", "/{key}/../", "/favicon.ico"],
)
def test_request_without_the_key_gets_nothing(server: UiServer, path: str) -> None:
    status, _, body = _get(server, path.format(key=server.key))

    assert status == 404
    assert body == "Not found"


@pytest.mark.parametrize(
    "host", ["localhost:{port}", "example.test:{port}", "127.0.0.1", "127.0.0.1:1"]
)
def test_request_for_another_host_gets_nothing(server: UiServer, host: str) -> None:
    status, _, body = _get(
        server, f"/{server.key}/", host=host.format(port=server.port)
    )

    assert status == 404
    assert "overheated" not in body


# The rules on the page


def test_page_shows_the_rule_files_and_their_lists(
    server: UiServer, rules: Path
) -> None:
    _, _, body = _get(server, f"/{server.key}/")
    form = json.loads(_get(server, f"/{server.key}/rules")[2])

    assert str(rules) in body
    assert str(rules.parent / "log_format.yaml") in body
    assert '<textarea id="must_show-keywords"' in body
    assert form["must_show"]["keywords"] == "overheated\n<b>x</b>"
    assert form["show"]["case_sensitive"] is False
    assert form["show"]["match_part_of_words"] is True
    assert form["critical"]["invalid_log_level"] is False
    assert form["critical"]["missing_log_level"] is True


def test_page_shows_the_warnings_at_the_top(server: UiServer) -> None:
    _, _, body = _get(server, f"/{server.key}/")

    assert body.index("<h2>Warnings (1)</h2>") < body.index('<section id="rules">')
    assert "show_log_levels: WARNING is not in accepted_log_levels" in body


def test_rule_files_are_read_again_for_every_page_load(
    server: UiServer, rules: Path
) -> None:
    _get(server, f"/{server.key}/")
    rules.write_text(RULES.replace("overheated", "scorched"), encoding="utf-8")

    _, _, body = _get(server, f"/{server.key}/")
    form = json.loads(_get(server, f"/{server.key}/rules")[2])

    assert '<textarea id="must_show-keywords"' in body
    assert form["must_show"]["keywords"].startswith("scorched\n")


def test_mistake_in_a_rule_file_is_shown_and_the_server_keeps_running(
    server: UiServer, rules: Path
) -> None:
    rules.write_text(RULES.replace("ignore:", "ignroe:"), encoding="utf-8")

    status, _, body = _get(server, f"/{server.key}/")
    rules.write_text(RULES, encoding="utf-8")
    _, _, fixed = _get(server, f"/{server.key}/")

    assert status == 200
    assert "<h2>The rules cannot be used</h2>" in body
    assert "ignroe: unknown name" in body
    assert "<h2>The rules cannot be used</h2>" not in fixed


def test_page_load_writes_static_rules_yaml(server: UiServer, rules: Path) -> None:
    _get(server, f"/{server.key}/")

    assert (rules.parent / "static_rules.yaml").is_file()


# The command


def test_lo_ui_opens_the_page_and_stops_with_ctrl_c(
    rules: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    monkeypatch.setattr("logiosa.cli.webbrowser.open", opened.append)
    monkeypatch.setattr(UiServer, "serve_forever", _press_ctrl_c)
    monkeypatch.chdir(rules.parent)

    result = CliRunner().invoke(app, ["ui"])

    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines == [
        f"Logiosa is running at {opened[0]}",
        "Press Ctrl+C to stop.",
        "Logiosa stopped; the copies of the log files are removed.",
    ]
    assert opened[0].startswith("http://127.0.0.1:")
    assert (rules.parent / "static_rules.yaml").is_file()


def test_lo_ui_without_the_rule_files_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(app, ["ui"])

    assert result.exit_code == 2
    assert str(tmp_path / "filtering_rules.yaml") in result.output
    assert "cannot be read" in result.output


def test_lo_ui_takes_another_rules_file(
    rules: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = rules.parent / "night.yaml"
    other.write_text(RULES, encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setattr("logiosa.cli.webbrowser.open", lambda _: True)
    monkeypatch.setattr(UiServer, "serve_forever", _press_ctrl_c)
    monkeypatch.chdir(elsewhere)

    result = CliRunner().invoke(app, ["ui", "--rules", str(other)])

    assert result.exit_code == 0, result.output


def _press_ctrl_c(_: UiServer) -> None:
    raise KeyboardInterrupt


# Dropped log files and their analysis

LOG = (
    "2026-01-01T08:00:01 quillon: [INFO] ready\n"
    "2026-01-01T08:00:02 quillon: [INFO] sensor overheated\n"
    "2026-01-01T08:00:03 quillon: [INFO] logs fetched\n"
)


def test_dropped_file_is_analysed_and_the_report_is_served(server: UiServer) -> None:
    status, state = upload(server, "a.log", LOG.encode())
    assert status == 200
    assert state["files"] == [{"id": 1, "name": "a.log", "size": len(LOG)}]

    state = analyse(server)
    page = report(server)

    assert state["running"] is False
    assert state["report"] == 1
    assert state["lines_read"] == 3
    assert state["summary"] == [
        "Read 3 log lines in 3 log entries from 1 file: "
        "Critical findings: 1 flagged log entry, 1 match; "
        "Static findings: 0 flagged log entries, 0 matches; "
        "Findings: 0 flagged log entries, 0 matches; "
        "Selected by show_log_levels: 0 flagged log entries, 0 matches."
    ]
    assert "sensor <mark" in page
    assert 'a.log:2"' in page
    assert str(server.workspace.folder) not in page


def test_report_is_served_only_after_an_analysis_and_with_the_key(
    server: UiServer,
) -> None:
    assert _get(server, f"/{server.key}/report")[0] == 404
    upload(server, "a.log", LOG.encode())
    analyse(server)

    status, headers, _ = _get(server, f"/{server.key}/report")
    assert status == 200
    assert "frame-ancestors 'self'" in headers["Content-Security-Policy"]
    assert _get(server, "/report")[0] == 404


def test_file_names_keep_their_folders_but_never_leave_the_temporary_folder(
    server: UiServer,
) -> None:
    upload(server, "logs/day/a.log", b"x")
    upload(server, "../../outside.log", b"x")
    upload(server, "logs\\b.log", b"x")

    assert _names(server.workspace.state()) == [
        "logs/day/a.log",
        "outside.log",
        "logs/b.log",
    ]
    folder = server.workspace.folder
    for path in folder.rglob("*.log"):
        assert path.resolve().is_relative_to(folder.resolve())


@pytest.mark.parametrize("name", ["", "/", "..", "C:/a.log", "a\x00.log"])
def test_file_name_that_cannot_be_kept_is_refused(server: UiServer, name: str) -> None:
    status, answer = upload(server, name, b"x")

    assert status == 400
    assert "message" in answer
    assert server.workspace.state()["files"] == []


def test_upload_without_the_key_keeps_nothing(server: UiServer) -> None:
    status, _, _ = _call(server, "POST", "/files?name=a.log", body=b"x")

    assert status == 404
    assert server.workspace.state()["files"] == []
    assert list(server.workspace.folder.iterdir()) == []


def test_removed_file_and_its_copy_are_gone(server: UiServer) -> None:
    upload(server, "a.log", LOG.encode())
    upload(server, "b.log", LOG.replace("ready", "idle").encode())

    status, _, _ = _call(server, "DELETE", f"/{server.key}/files/1")
    state = analyse(server)

    assert status == 200
    assert _names(state) == ["b.log"]
    assert not (server.workspace.folder / "1").exists()
    assert _call(server, "DELETE", f"/{server.key}/files/1")[0] == 404


def test_rule_files_are_read_again_for_every_analysis(
    server: UiServer, rules: Path
) -> None:
    upload(server, "a.log", LOG.encode())
    analyse(server)
    rules.write_text(RULES.replace("overheated", "ready"), encoding="utf-8")

    page = report(server)
    analyse(server)
    again = report(server)

    assert "<h3>must_show: overheated (1 log entry, 1 match)</h3>" in page
    assert "<h3>must_show: ready (1 log entry, 1 match)</h3>" in again


def test_mistake_in_a_rule_file_stops_the_analysis_and_is_stated(
    server: UiServer, rules: Path
) -> None:
    upload(server, "a.log", LOG.encode())
    rules.write_text(RULES.replace("ignore:", "ignroe:"), encoding="utf-8")

    state = analyse(server)

    assert "ignroe: unknown name" in str(state["error"])
    assert state["report"] == 0


def test_stopping_removes_the_copies(rules: Path) -> None:
    ui = UiServer(rules)
    ui.workspace.add("a.log", io.BytesIO(b"x"), 1)

    assert ui.close() is True
    assert not ui.workspace.folder.exists()


# The time period and Save report


def _period(ui: UiServer, start: str, end: str) -> dict[str, object]:
    query = f"from={quote(start)}&to={quote(end)}"
    _call(ui, "POST", f"/{ui.key}/period?{query}")
    assert ui.workspace.wait()
    state: dict[str, object] = json.loads(_get(ui, f"/{ui.key}/state")[2])
    return state


def test_time_period_reads_only_the_log_lines_inside_it(server: UiServer) -> None:
    upload(server, "a.log", LOG.encode())
    analyse(server)

    state = _period(server, "08:00:02", "")

    assert state["period"] == {"from": "08:00:02", "to": "", "error": None}
    assert state["report"] == 2
    assert state["summary"] == [
        "Read 3 log lines in 3 log entries from 1 file: "
        "Critical findings: 1 flagged log entry, 1 match; "
        "Static findings: 0 flagged log entries, 0 matches; "
        "Findings: 0 flagged log entries, 0 matches; "
        "Selected by show_log_levels: 0 flagged log entries, 0 matches.",
        "Outside the time period --from 08:00:02: 0 critical findings, "
        "0 static findings, 1 other log entry.",
    ]
    assert "<dt>Time period</dt><dd>--from 08:00:02</dd>" in report(server)


def test_empty_fields_read_the_whole_day(server: UiServer) -> None:
    upload(server, "a.log", LOG.encode())
    _period(server, "08:00:02", "")

    state = _period(server, " ", "")

    assert len(state["summary"]) == 1  # type: ignore[arg-type]
    assert "Time period" not in report(server)


@pytest.mark.parametrize(
    ("start", "end", "message"),
    [
        ("8.00", "", "--from 8.00: is not a clock time; write it as 08:00"),
        ("", "25:00", "--to 25:00: there is no such time of day"),
        ("10:00", "09:00", "--from 10:00 is later than --to 09:00"),
    ],
)
def test_clock_time_that_cannot_be_used_is_stated_and_nothing_is_analysed(
    server: UiServer, start: str, end: str, message: str
) -> None:
    upload(server, "a.log", LOG.encode())
    _period(server, "08:00:02", "")

    state = _period(server, start, end)

    period = state["period"]
    assert isinstance(period, dict)
    assert message in period["error"]
    assert (period["from"], period["to"]) == (start, end)
    assert state["report"] == 1
    assert "--from 08:00:02" in report(server)


def test_saved_report_is_the_report_shown_named_after_its_time(
    server: UiServer,
) -> None:
    assert _get(server, f"/{server.key}/report/download")[0] == 409
    upload(server, "a.log", LOG.encode())
    analyse(server)

    status, headers, body = _get(server, f"/{server.key}/report/download")

    assert status == 200
    disposition = headers["Content-Disposition"]
    assert re.fullmatch(
        r'attachment; filename="logiosa-report-\d{4}-\d\d-\d\dT\d{4}Z\.html"',
        disposition,
    )
    assert body == report(server)
    assert _get(server, "/report/download")[0] == 404


def test_report_cannot_be_saved_while_an_analysis_runs(
    server: UiServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload(server, "a.log", LOG.encode())
    analyse(server)
    release = threading.Event()
    real_scan = scan_files

    def slow_scan(*args: Any, **kwargs: Any) -> ScanResult:
        release.wait(10)
        return real_scan(*args, **kwargs)

    monkeypatch.setattr("logiosa.ui_workspace.scan_files", slow_scan)
    _call(server, "POST", f"/{server.key}/analyse")

    status, _, _ = _get(server, f"/{server.key}/report/download")
    release.set()
    assert server.workspace.wait()

    assert status == 409
    assert _get(server, f"/{server.key}/report/download")[0] == 200


def test_rule_values_have_the_colours_of_their_matches(server: UiServer) -> None:
    body = _get(server, f"/{server.key}/")[2]

    assert '<mark class="badge must-show"><code>must_show</code></mark>' in body
    assert '<span class="badge"><code>DEBUG</code></span>' in body
    assert '<div class="bar"><h1>Logiosa</h1></div>' in body
