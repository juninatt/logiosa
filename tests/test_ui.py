import http.client
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from logiosa.cli import app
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
"""

LOG_FORMAT = """\
effective_level:
  after: ": "
  brackets: "[]"
timestamp:
  word: 1
log_request:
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
    connection = http.client.HTTPConnection("127.0.0.1", ui.port, timeout=10)
    try:
        headers = {} if host is None else {"Host": host}
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        body = response.read().decode("utf-8")
        return response.status, dict(response.getheaders()), body
    finally:
        connection.close()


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

    assert str(rules) in body
    assert str(rules.parent / "log_format.yaml") in body
    assert "<code>overheated</code>" in body
    assert "<code>&lt;b&gt;x&lt;/b&gt;</code>" in body
    assert "<td><code>show</code></td><td>false</td><td>true</td>" in body
    assert "<code>invalid_log_level</code>: static finding" in body
    assert "<code>missing_log_level</code>: critical finding" in body


def test_page_shows_the_warnings_at_the_top(server: UiServer) -> None:
    _, _, body = _get(server, f"/{server.key}/")

    assert body.index("<h2>Warnings (1)</h2>") < body.index("<h2>Rules</h2>")
    assert "show_log_levels: WARNING is not in accepted_log_levels" in body


def test_rule_files_are_read_again_for_every_page_load(
    server: UiServer, rules: Path
) -> None:
    _get(server, f"/{server.key}/")
    rules.write_text(RULES.replace("overheated", "scorched"), encoding="utf-8")

    _, _, body = _get(server, f"/{server.key}/")

    assert "<code>scorched</code>" in body
    assert "overheated" not in body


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
    assert "The rules cannot be used" not in fixed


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
        "Logiosa stopped.",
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
