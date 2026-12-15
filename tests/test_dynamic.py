"""Dynamic mode: the rules are changed on the page of lo ui and saved.

The page reads the rules from ``GET /<key>/rules`` and saves them with
``POST /<key>/rules``. Save writes filtering_rules.yaml, keeps a copy of
the file as it was in ``rules_history/``, and analyses the log files on the
page again. The rule files in ``tests/fixtures/dynamic`` are invented and
hold comments and groups that Save must keep.

The tests were written before the behaviour was built. Each one that needs
behaviour not built yet is marked as an expected failure; the mark is
removed when the behaviour is built and the test passes.
"""

import http.client
import json
import shutil
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from logiosa.ui import UiServer

FIXTURES = Path(__file__).parent / "fixtures" / "dynamic"

NOT_BUILT = pytest.mark.xfail(reason="Dynamic mode is not built yet", strict=True)

_Form = dict[str, Any]


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """Return a folder with copies of the invented rule files and log file."""
    for path in FIXTURES.iterdir():
        shutil.copy(path, tmp_path / path.name)
    return tmp_path


@pytest.fixture
def ui(folder: Path) -> Iterator[UiServer]:
    server = UiServer(folder / "filtering_rules.yaml")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.close()
    thread.join()


def _call(
    ui: UiServer, method: str, path: str, body: bytes | None = None
) -> tuple[int, Any]:
    connection = http.client.HTTPConnection("127.0.0.1", ui.port, timeout=10)
    try:
        connection.request(method, f"/{ui.key}/{path}", body=body)
        response = connection.getresponse()
        text = response.read().decode("utf-8")
        content = text if path == "" else json.loads(text)
        return response.status, content
    finally:
        connection.close()


def _form(ui: UiServer) -> _Form:
    """Read the rules as the page shows them in its fields."""
    status, form = _call(ui, "GET", "rules")
    assert status == 200, form
    assert isinstance(form, dict)
    return form


def _save(ui: UiServer, form: _Form) -> tuple[int, Any]:
    """Save the fields as the page does."""
    return _call(ui, "POST", "rules", json.dumps(form).encode("utf-8"))


def _rules_text(folder: Path) -> str:
    return (folder / "filtering_rules.yaml").read_text(encoding="utf-8")


def _history(folder: Path) -> list[Path]:
    history = folder / "rules_history"
    return sorted(history.glob("filtering_rules.*.yaml")) if history.is_dir() else []


# The fields show what filtering_rules.yaml holds


@NOT_BUILT
def test_fields_show_the_keywords_one_entry_per_line(ui: UiServer) -> None:
    form = _form(ui)

    assert form["must_show"] == {
        "case_sensitive": True,
        "match_part_of_words": False,
        "keywords": 'overheated, OVERHEATED\nTimeOut\n"retry, giving up"',
    }
    assert form["show"]["keywords"] == "timeout"
    assert form["ignore"]["keywords"] == "heartbeat"


@NOT_BUILT
def test_fields_show_the_log_levels_the_flags_and_the_limit(ui: UiServer) -> None:
    form = _form(ui)

    assert form["accepted_log_levels"] == ["DEBUG", "INFO", "WARN", "ERROR"]
    assert form["show_log_levels"] == ["WARN"]
    assert form["critical"]["embedded_log_level"] is False
    assert form["critical"]["long_log_entry"] is True
    assert form["max_lines"] == 200
    assert form["version"]


# Save writes filtering_rules.yaml and keeps the comments


@NOT_BUILT
def test_save_writes_the_change_and_keeps_comments_and_groups(
    ui: UiServer, folder: Path
) -> None:
    before = _rules_text(folder)
    form = _form(ui)
    form["show"]["keywords"] = "timeout\nstalled"

    status, answer = _save(ui, form)

    assert status == 200, answer
    assert answer["saved"] is True
    after = _rules_text(folder)
    assert "stalled" in after
    for line in before.splitlines():
        if not line.startswith("  keywords: [timeout]"):
            assert line in after.splitlines(), line


@NOT_BUILT
def test_keyword_with_a_comma_and_groups_are_saved_as_written(
    ui: UiServer, folder: Path
) -> None:
    form = _form(ui)
    form["ignore"]["keywords"] = 'heartbeat\n"tick, tock"\nidle, IDLE'

    status, _ = _save(ui, form)

    assert status == 200
    again = _form(ui)
    assert again["ignore"]["keywords"] == 'heartbeat\n"tick, tock"\nidle, IDLE'
    assert again["must_show"]["keywords"] == (
        'overheated, OVERHEATED\nTimeOut\n"retry, giving up"'
    )


@NOT_BUILT
def test_save_writes_settings_log_levels_flags_and_limit(
    ui: UiServer, folder: Path
) -> None:
    form = _form(ui)
    form["show"]["case_sensitive"] = True
    form["show"]["match_part_of_words"] = True
    form["show_log_levels"] = ["WARN", "ERROR"]
    form["critical"]["embedded_log_level"] = True
    form["max_lines"] = 150

    status, _ = _save(ui, form)

    assert status == 200
    again = _form(ui)
    assert again["show"]["case_sensitive"] is True
    assert again["show"]["match_part_of_words"] is True
    assert again["show_log_levels"] == ["WARN", "ERROR"]
    assert again["critical"]["embedded_log_level"] is True
    assert again["max_lines"] == 150


@NOT_BUILT
def test_rules_not_changed_on_the_page_are_never_written(
    ui: UiServer, folder: Path
) -> None:
    form = _form(ui)
    form["accepted_log_levels"] = ["INFO"]
    form["show"]["keywords"] = "timeout\nstalled"
    log_format = (folder / "log_format.yaml").read_bytes()

    status, _ = _save(ui, form)

    assert status == 200
    assert "accepted_log_levels: [DEBUG, INFO, WARN, ERROR]" in _rules_text(folder)
    assert (folder / "log_format.yaml").read_bytes() == log_format


# A copy of the file as it was is kept before every Save


@NOT_BUILT
def test_every_save_keeps_a_copy_of_the_file_as_it_was(
    ui: UiServer, folder: Path
) -> None:
    original = _rules_text(folder)
    form = _form(ui)
    form["show"]["keywords"] = "timeout\nstalled"
    assert _save(ui, form)[0] == 200
    form = _form(ui)
    form["show"]["keywords"] = "timeout\nstalled\nslow"
    assert _save(ui, form)[0] == 200

    copies = _history(folder)

    assert len(copies) == 2
    assert copies[0].read_text(encoding="utf-8") == original
    assert "stalled" in copies[1].read_text(encoding="utf-8")
    assert "slow" not in copies[1].read_text(encoding="utf-8")


# The log files on the page are analysed again after Save


@NOT_BUILT
def test_save_analyses_the_log_files_on_the_page_again(
    ui: UiServer, folder: Path
) -> None:
    content = (folder / "lantern.txt").read_bytes()
    status, _ = _call(ui, "POST", f"files?name={quote('lantern.txt')}", content)
    assert status == 200
    _call(ui, "POST", "analyse")
    assert ui.workspace.wait()
    form = _form(ui)
    form["must_show"]["keywords"] += "\nstalled"

    assert _save(ui, form)[0] == 200
    assert ui.workspace.wait()

    report = ui.workspace.report()
    assert report is not None
    assert "must_show: stalled" in report


# Save asks before anything stops being a critical finding


@NOT_BUILT
def test_removing_a_must_show_keyword_asks_for_confirmation(
    ui: UiServer, folder: Path
) -> None:
    before = _rules_text(folder)
    form = _form(ui)
    form["must_show"]["keywords"] = 'overheated, OVERHEATED\n"retry, giving up"'

    status, answer = _save(ui, form)

    assert status == 200
    assert answer["saved"] is False
    assert answer["confirm"] == ["must_show: TimeOut is removed"]
    assert _rules_text(folder) == before
    assert _history(folder) == []


@NOT_BUILT
def test_confirmed_change_is_saved(ui: UiServer, folder: Path) -> None:
    form = _form(ui)
    form["must_show"]["keywords"] = 'overheated, OVERHEATED\n"retry, giving up"'
    form["confirmed"] = True

    status, answer = _save(ui, form)

    assert status == 200
    assert answer["saved"] is True
    assert "TimeOut" not in _rules_text(folder)


@NOT_BUILT
def test_clearing_a_critical_flag_and_raising_the_limit_ask_for_confirmation(
    ui: UiServer,
) -> None:
    form = _form(ui)
    form["critical"]["invalid_log_level"] = False
    form["max_lines"] = 500

    _, answer = _save(ui, form)

    assert answer["saved"] is False
    assert answer["confirm"] == [
        "invalid_log_level: critical true → false",
        "long_log_entry: max_lines 200 → 500",
    ]


@NOT_BUILT
def test_changes_that_hide_no_critical_finding_need_no_confirmation(
    ui: UiServer,
) -> None:
    form = _form(ui)
    form["must_show"]["keywords"] += "\nstalled"
    form["critical"]["embedded_log_level"] = True
    form["max_lines"] = 100
    form["ignore"]["keywords"] = ""

    _, answer = _save(ui, form)

    assert answer["saved"] is True


# Save never overwrites a change made in a text editor


@NOT_BUILT
def test_save_stops_when_the_file_changed_on_disk(ui: UiServer, folder: Path) -> None:
    form = _form(ui)
    edited = _rules_text(folder).replace("[timeout]", "[timeout, edited]")
    (folder / "filtering_rules.yaml").write_text(edited, encoding="utf-8")
    form["show"]["keywords"] = "timeout\nstalled"

    status, answer = _save(ui, form)

    assert status == 409
    assert "changed" in answer["message"]
    assert _rules_text(folder) == edited


# A mistake in a field stops Save


@pytest.mark.parametrize(
    ("change", "field", "message"),
    [
        (
            {"show": "timeout, , slow"},
            "show",
            "show > keywords > entry 1: a keyword must not be empty",
        ),
        (
            {"show": '"timeout'},
            "show",
            "show > keywords > entry 1: a quote is not closed",
        ),
        (
            {"max_lines": 0},
            "max_lines",
            "long_log_entry > max_lines: must be 1 or more",
        ),
        (
            {"show_log_levels": ["NOTICE"]},
            "show_log_levels",
            "show_log_levels: NOTICE is not in accepted_log_levels",
        ),
    ],
)
@NOT_BUILT
def test_mistake_stops_save_and_is_named_at_its_field(
    ui: UiServer, folder: Path, change: dict[str, Any], field: str, message: str
) -> None:
    before = _rules_text(folder)
    form = _form(ui)
    for name, value in change.items():
        if name in ("must_show", "show", "ignore"):
            form[name]["keywords"] = value
        else:
            form[name] = value

    status, answer = _save(ui, form)

    assert status == 422
    assert message in answer["mistakes"][field]
    assert _rules_text(folder) == before
    assert _history(folder) == []


# The page


@NOT_BUILT
def test_page_has_fields_for_the_rules_that_can_be_changed(ui: UiServer) -> None:
    status, page = _call(ui, "GET", "")

    assert status == 200
    for name in ("must_show", "show", "ignore"):
        assert f'<textarea id="{name}-keywords"' in page
        assert f'id="{name}-case-sensitive"' in page
        assert f'id="{name}-match-part-of-words"' in page
    for level in ("DEBUG", "INFO", "WARN", "ERROR"):
        assert f'id="show-log-level-{level}"' in page
    assert 'id="critical-long_log_entry"' in page
    assert 'id="max-lines"' in page
    assert 'id="save-rules"' in page
    assert 'id="undo-rules"' in page
    assert 'id="accepted-log-levels"' not in page
