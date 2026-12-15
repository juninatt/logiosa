"""Where the Rules section stands on the page of lo ui.

Four buttons in the heading of the Rules section move it: Top, above Log
files; Left or Right, a column along that side; Bottom, below Report. It
stands at the top when lo ui starts, and the choice holds until the server
stops, also when the page is reloaded. The page asks the server with
``POST /<key>/layout?rules=<position>``, and the page carries the position
as a class on its body, so a reload shows it at once. Nothing is written to
disk.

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

import pytest

from logiosa.ui import UiServer

FIXTURES = Path(__file__).parent / "fixtures" / "dynamic"

NOT_BUILT = pytest.mark.xfail(reason="The Rules position is not built yet", strict=True)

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


@NOT_BUILT
def test_rules_stand_at_the_top_when_lo_ui_starts(ui: UiServer) -> None:
    page = _page(ui)

    assert '<body class="rules-top">' in page
    assert json.loads(_call(ui, "GET", "state")[1])["rules_position"] == "top"


@NOT_BUILT
def test_rules_heading_has_a_button_for_each_position(ui: UiServer) -> None:
    page = _page(ui)
    heading = page[page.index('<section id="rules">') :]
    heading = heading[: heading.index("</h2>")]

    for position in POSITIONS:
        assert f'id="rules-at-{position}"' in heading
    assert 'id="rules-at-top" aria-pressed="true"' in heading


@NOT_BUILT
@pytest.mark.parametrize("position", POSITIONS)
def test_chosen_position_holds_when_the_page_is_reloaded(
    ui: UiServer, position: str
) -> None:
    status, answer = _call(ui, "POST", f"layout?rules={position}")

    assert status == 200
    assert json.loads(answer)["rules_position"] == position
    page = _page(ui)
    assert f'<body class="rules-{position}">' in page
    assert f'id="rules-at-{position}" aria-pressed="true"' in page


@NOT_BUILT
@pytest.mark.parametrize("value", ["", "middle", "TOP"])
def test_unknown_position_is_refused_and_changes_nothing(
    ui: UiServer, value: str
) -> None:
    _call(ui, "POST", "layout?rules=left")

    status, _ = _call(ui, "POST", f"layout?rules={value}")

    assert status == 400
    assert '<body class="rules-left">' in _page(ui)


def test_position_is_never_written_to_disk(ui: UiServer, folder: Path) -> None:
    before = sorted(path.name for path in folder.iterdir())

    _call(ui, "POST", "layout?rules=right")

    assert sorted(path.name for path in folder.iterdir()) == before


@NOT_BUILT
def test_a_new_server_starts_with_the_rules_at_the_top(folder: Path) -> None:
    first = UiServer(folder / "filtering_rules.yaml")
    try:
        # Any until the workspace can hold the Rules position.
        workspace: Any = first.workspace
        workspace.set_rules_position("left")
    finally:
        first.close()

    second = UiServer(folder / "filtering_rules.yaml")
    try:
        assert '<body class="rules-top">' in second.page()
    finally:
        second.close()
