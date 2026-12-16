"""Where the Rules section stands on the page of lo ui.

Four buttons in the heading of the Rules section move it: Top, above Log
files; Left or Right, a column along that side; Bottom, below Report. It
stands at the top when lo ui starts, and the choice holds until the server
stops, also when the page is reloaded. The page asks the server with
``POST /<key>/layout?rules=<position>``, and the page carries the position
as a class on its body, so a reload shows it at once. Nothing is written to
disk.
"""

import http.client
import json
import shutil
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from logiosa.ui import UiServer

FIXTURES = Path(__file__).parent / "fixtures" / "dynamic"

POSITIONS = ("top", "left", "right", "bottom")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    for name in ("filtering_rules.yaml", "log_format.yaml"):
        shutil.copy(FIXTURES / name, tmp_path / name)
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


def _call(ui: UiServer, method: str, path: str) -> tuple[int, str]:
    connection = http.client.HTTPConnection("127.0.0.1", ui.port, timeout=10)
    try:
        connection.request(method, f"/{ui.key}/{path}")
        response = connection.getresponse()
        return response.status, response.read().decode("utf-8")
    finally:
        connection.close()


def _page(ui: UiServer) -> str:
    status, page = _call(ui, "GET", "")
    assert status == 200
    return page


def test_rules_stand_at_the_top_when_lo_ui_starts(ui: UiServer) -> None:
    page = _page(ui)

    assert '<body class="rules-top" ' in page
    assert json.loads(_call(ui, "GET", "state")[1])["rules_position"] == "top"


def test_rules_heading_has_a_button_for_each_position(ui: UiServer) -> None:
    page = _page(ui)
    heading = page[page.index('<section id="rules">') :]
    heading = heading[: heading.index("</h2>")]

    for position in POSITIONS:
        assert f'id="rules-at-{position}"' in heading
    assert 'id="rules-at-top" aria-pressed="true"' in heading


@pytest.mark.parametrize("position", POSITIONS)
def test_chosen_position_holds_when_the_page_is_reloaded(
    ui: UiServer, position: str
) -> None:
    status, answer = _call(ui, "POST", f"layout?rules={position}")

    assert status == 200
    assert json.loads(answer)["rules_position"] == position
    page = _page(ui)
    assert f'<body class="rules-{position}" ' in page
    assert f'id="rules-at-{position}" aria-pressed="true"' in page


@pytest.mark.parametrize("value", ["", "middle", "TOP"])
def test_unknown_position_is_refused_and_changes_nothing(
    ui: UiServer, value: str
) -> None:
    _call(ui, "POST", "layout?rules=left")

    status, _ = _call(ui, "POST", f"layout?rules={value}")

    assert status == 400
    assert '<body class="rules-left" ' in _page(ui)


def test_position_is_never_written_to_disk(ui: UiServer, folder: Path) -> None:
    before = sorted(path.name for path in folder.iterdir())

    _call(ui, "POST", "layout?rules=right")

    assert sorted(path.name for path in folder.iterdir()) == before


def test_a_new_server_starts_with_the_rules_at_the_top(folder: Path) -> None:
    first = UiServer(folder / "filtering_rules.yaml")
    try:
        assert first.workspace.set_layout("left", None)
    finally:
        first.close()

    second = UiServer(folder / "filtering_rules.yaml")
    try:
        assert '<body class="rules-top" ' in second.page()
    finally:
        second.close()


# The border between the Rules column and the report


def test_rules_column_starts_at_40_percent(ui: UiServer) -> None:
    page = _page(ui)

    assert '<body class="rules-top" style="--rules-width: 40%">' in page
    assert json.loads(_call(ui, "GET", "state")[1])["rules_width"] == 40


def test_page_has_a_handle_to_move_the_border(ui: UiServer) -> None:
    page = _page(ui)

    assert '<div id="rules-handle" role="separator"' in page
    assert 'aria-valuemin="20" aria-valuemax="70" aria-valuenow="40"' in page
    assert 'tabindex="0"' in page[page.index('id="rules-handle"') :][:300]


@pytest.mark.parametrize("width", [20, 55, 70])
def test_chosen_width_holds_when_the_page_is_reloaded(ui: UiServer, width: int) -> None:
    status, answer = _call(ui, "POST", f"layout?width={width}")

    assert status == 200
    assert json.loads(answer)["rules_width"] == width
    assert f'style="--rules-width: {width}%"' in _page(ui)
    assert f'aria-valuenow="{width}"' in _page(ui)


@pytest.mark.parametrize("value", ["19", "71", "", "40.5", "wide"])
def test_width_outside_the_limits_is_refused_and_changes_nothing(
    ui: UiServer, value: str
) -> None:
    _call(ui, "POST", "layout?width=55")

    status, _ = _call(ui, "POST", f"layout?width={value}")

    assert status == 400
    assert json.loads(_call(ui, "GET", "state")[1])["rules_width"] == 55


def test_width_holds_when_the_column_moves_to_the_other_side(ui: UiServer) -> None:
    _call(ui, "POST", "layout?rules=left")
    _call(ui, "POST", "layout?width=30")

    _call(ui, "POST", "layout?rules=right")

    assert '<body class="rules-right" style="--rules-width: 30%">' in _page(ui)


def test_a_refused_layout_changes_neither_position_nor_width(ui: UiServer) -> None:
    status, _ = _call(ui, "POST", "layout?rules=left&width=99")

    assert status == 400
    assert '<body class="rules-top" style="--rules-width: 40%">' in _page(ui)


def test_a_new_server_starts_with_the_column_at_40_percent(folder: Path) -> None:
    first = UiServer(folder / "filtering_rules.yaml")
    try:
        assert first.workspace.set_layout(None, 60)
    finally:
        first.close()

    second = UiServer(folder / "filtering_rules.yaml")
    try:
        assert 'style="--rules-width: 40%"' in second.page()
    finally:
        second.close()


# Folding the Rules section at the top or the bottom


def test_rules_are_expanded_when_lo_ui_starts(ui: UiServer) -> None:
    page = _page(ui)

    assert '<body class="rules-top" ' in page
    assert '<button type="button" id="rules-fold" aria-expanded="true"' in page
    assert json.loads(_call(ui, "GET", "state")[1])["rules_folded"] is False


@pytest.mark.parametrize("position", ["top", "bottom"])
def test_folded_rules_hold_when_the_page_is_reloaded(
    ui: UiServer, position: str
) -> None:
    _call(ui, "POST", f"layout?rules={position}")

    status, answer = _call(ui, "POST", "layout?folded=true")

    assert status == 200
    assert json.loads(answer)["rules_folded"] is True
    page = _page(ui)
    assert f'<body class="rules-{position} rules-folded" ' in page
    assert 'id="rules-fold" aria-expanded="false"' in page


def test_rules_can_be_expanded_again(ui: UiServer) -> None:
    _call(ui, "POST", "layout?folded=true")

    _call(ui, "POST", "layout?folded=false")

    assert '<body class="rules-top" ' in _page(ui)


@pytest.mark.parametrize("value", ["", "yes", "1"])
def test_fold_with_another_value_is_refused(ui: UiServer, value: str) -> None:
    status, _ = _call(ui, "POST", f"layout?folded={value}")

    assert status == 400
    assert json.loads(_call(ui, "GET", "state")[1])["rules_folded"] is False


def test_folded_rules_still_show_the_note_and_the_dialogs(ui: UiServer) -> None:
    page = _page(ui)
    heading = page[page.index('<section id="rules">') :]
    heading = heading[: heading.index("</h2>")]

    assert '<span id="rules-folded-note">Changes not saved</span>' in heading
    assert (
        "body.rules-folded:is(.rules-top, .rules-bottom)\n"
        "  #rules > :not(h2, #rules-message, #confirm) { display: none; }"
    ) in page


def test_rules_in_a_side_column_are_never_folded(ui: UiServer) -> None:
    _call(ui, "POST", "layout?folded=true")

    _call(ui, "POST", "layout?rules=left")

    page = _page(ui)
    assert '<body class="rules-left rules-folded" ' in page
    # The fold is kept for when the rules move back, but only hides at the
    # top or the bottom.
    assert "body.rules-folded #rules" not in page


# Groups the user expanded stay expanded at a new analysis


def test_page_keeps_the_open_groups_of_the_report_across_analyses(
    ui: UiServer,
) -> None:
    page = _page(ui)

    assert "event.source !== frame.contentWindow" in page
    assert "openGroups = event.data.logiosaOpenGroups" in page
    assert "frame.contentWindow.postMessage({ logiosaOpenGroups: openGroups }" in page
