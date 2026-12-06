from datetime import UTC, datetime

import pytest

from logiosa.rules import TimestampRule
from logiosa.timestamps import TimestampReader

READER = TimestampReader(TimestampRule(1))


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        (
            "2026-01-01T08:15:02.123456+0000",
            datetime(2026, 1, 1, 8, 15, 2, 123456, tzinfo=UTC),
        ),
        ("2026-01-01T08:15:02+00:00", datetime(2026, 1, 1, 8, 15, 2, tzinfo=UTC)),
        ("2026-01-01T08:15:02Z", datetime(2026, 1, 1, 8, 15, 2, tzinfo=UTC)),
        ("2026-01-01T08:15", datetime(2026, 1, 1, 8, 15, tzinfo=UTC)),
    ],
    ids=["microseconds", "colon in zone", "Z", "no zone"],
)
def test_reads_an_iso_8601_timestamp_in_utc(word: str, expected: datetime) -> None:
    timestamp = READER.read(f"{word} quillon: [INFO] ready")

    assert timestamp.time == expected
    assert timestamp.word == word
    assert not timestamp.is_invalid


def test_turns_another_time_zone_into_utc() -> None:
    timestamp = READER.read("2026-01-01T10:15:02+0200 quillon: [INFO] ready")

    assert timestamp.time == datetime(2026, 1, 1, 8, 15, 2, tzinfo=UTC)


@pytest.mark.parametrize(
    "text",
    [
        "quillon: [INFO] ready",
        "2026-01-01T25:99:00+0000 quillon: [INFO] ready",
        "2026-01-01 08:15:02 quillon: [INFO] ready",
        "08:15:02 quillon: [INFO] ready",
        "2026-01-01Tlate quillon: [INFO] ready",
    ],
    ids=["no timestamp", "no such time", "space before time", "time only", "word"],
)
def test_timestamp_that_cannot_be_read_is_invalid(text: str) -> None:
    timestamp = READER.read(text)

    assert timestamp.is_invalid
    assert timestamp.word == text.split()[0]


@pytest.mark.parametrize("text", ["", "   "])
def test_log_line_without_words_has_no_timestamp(text: str) -> None:
    timestamp = READER.read(text)

    assert timestamp.is_invalid
    assert timestamp.word is None


def test_reads_the_word_the_timestamp_rule_names() -> None:
    reader = TimestampReader(TimestampRule(2))

    timestamp = reader.read("<14> 2026-01-01T08:15:02Z quillon: [INFO] ready")

    assert timestamp.time == datetime(2026, 1, 1, 8, 15, 2, tzinfo=UTC)


def test_log_line_with_fewer_words_than_the_rule_names_has_no_timestamp() -> None:
    reader = TimestampReader(TimestampRule(2))

    assert reader.read("2026-01-01T08:15:02Z").word is None


@pytest.mark.parametrize(
    "text",
    [
        "2026-01-01T08:00:01.000000+0000 quillon: [INFO] bram"
        "2026-01-01T08:00:02.000000+0000 quillon: [INFO] ready",
        "2026-01-01T08:00:01.000000+0000 quillon: [INFO] bramble "
        "2026-01-01T08:00:02.000000+0000",
        "2026-01-01T08:00:01 quillon: [INFO] bram2026-12-31T23:59:59 ready",
    ],
    ids=["inside a word", "at the end", "other form"],
)
def test_second_timestamp_of_the_same_form_is_found(text: str) -> None:
    assert READER.read(text).second_timestamp


@pytest.mark.parametrize(
    "text",
    [
        "2026-01-01T08:00:01.000000+0000 quillon: [INFO] ready",
        "2026-01-01T08:00:01.000000+0000 quillon: [INFO] valid until "
        "2027-01-01T00:00:00Z",
        "2026-01-01T08:00:01.000000+0000 quillon: [INFO] at 2026-01-01T08:00:02",
        "2026-01-01T08:00:01.000000+0000 quillon: [INFO] 12026-01-01T08:00:02"
        ".000000+0000",
        "quillon: [INFO] 2026-01-01T08:00:01 2026-01-01T08:00:02",
    ],
    ids=["none", "other form", "shorter form", "more digits", "no own timestamp"],
)
def test_other_timestamps_are_not_a_second_timestamp(text: str) -> None:
    assert not READER.read(text).second_timestamp
