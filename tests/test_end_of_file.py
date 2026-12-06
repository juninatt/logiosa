from datetime import UTC, datetime

import pytest

from logiosa.end_of_file import EndOfFile


def _at(clock: str) -> datetime:
    return datetime.fromisoformat(f"2026-01-01T{clock}").replace(tzinfo=UTC)


def _lacks_end(*seen: tuple[str | None, bool]) -> bool:
    end = EndOfFile()
    for clock, log_request in seen:
        end.see(None if clock is None else _at(clock), log_request=log_request)
    return end.lacks_end()


@pytest.mark.parametrize(
    ("seen", "lacks"),
    [
        ([("13:40:00", False), ("13:40:33", True), ("13:40:34", False)], False),
        ([("13:40:00", True), ("13:41:00", False)], False),
        ([("13:40:00", True), ("13:41:00.000001", False)], True),
        ([("13:40:00", True), ("13:45:00", False)], True),
        ([("13:40:00", False), ("13:40:34", False)], True),
    ],
    ids=[
        "log request at the end",
        "log request 60 s before",
        "log request just over 60 s before",
        "log request long before",
        "no log request",
    ],
)
def test_log_file_ends_with_the_log_request(
    seen: list[tuple[str, bool]], lacks: bool
) -> None:
    assert _lacks_end(*seen) is lacks


@pytest.mark.parametrize(
    ("last", "lacks"),
    [("23:59:58", False), ("23:55:00", False), ("23:54:59.999999", True)],
)
def test_log_file_reaches_the_end_of_the_day_at_23_55(last: str, lacks: bool) -> None:
    assert _lacks_end(("08:00:00", False), (last, False)) is lacks


def test_log_line_without_a_readable_timestamp_does_not_move_the_end() -> None:
    assert not _lacks_end(("23:59:00", False), (None, False))
    assert not _lacks_end(("13:40:00", True), (None, False))


def test_log_file_without_any_readable_timestamp_is_not_checked() -> None:
    assert not _lacks_end((None, False), (None, True))
    assert not EndOfFile().lacks_end()
