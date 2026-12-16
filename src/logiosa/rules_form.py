"""The rules of filtering_rules.yaml as fields on the page of ``lo ui``.

The page changes the keyword lists ``must_show``, ``show`` and ``ignore``
with their ``case_sensitive`` and ``match_part_of_words`` settings, the
``show_log_levels`` list, the ``critical`` flag of each static rule and the
``max_lines`` limit of ``long_log_entry``. ``accepted_log_levels`` is shown
but never written, and log_format.yaml is never touched.

The keywords of a list are one text, one entry per line: a single keyword,
or a group whose keywords are separated by commas. A keyword in double
quotes is read as written, so ``"retry, giving up"`` is one keyword with a
comma; two double quotes inside the quotes stand for one. A line that
begins with ``all:`` is an all rule, its parts separated by commas and a
group of forms in square brackets, such as ``all: [failed, FAILED], slot 4``;
a keyword with a square bracket is then written in double quotes.

Saving writes only the values that changed, with ruamel.yaml, a library
that keeps the comments and layout of a YAML file. Before the file is
written, a copy of it as it was is kept in ``rules_history/`` next to it,
one copy per save named by the time in UTC. The new file is checked with
the same rules as every run before it replaces the old one, so a save can
never leave a file that stops the next run.
"""

import hashlib
import io
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

from logiosa.rules import (
    DEFAULT_MAX_ENTRY_LINES,
    KEYWORD_LISTS,
    STATIC_RULES,
    RulesError,
    all_rule_label,
    load_filtering_rules,
)

HISTORY_FOLDER = "rules_history"

_Part = str | list[str]
_Entry = str | list[str] | dict[str, list[_Part]]
_ALL = "all:"


@dataclass(frozen=True, slots=True)
class KeywordField:
    """One keyword list as the page shows it.

    Attributes:
        case_sensitive: True when a keyword only matches the same letter
            case.
        match_part_of_words: True when a keyword also matches as part of
            another word.
        keywords: The entries, one per line; a group's keywords are
            separated by commas.
    """

    case_sensitive: bool
    match_part_of_words: bool
    keywords: str


@dataclass(frozen=True, slots=True)
class RulesForm:
    """The values of the fields on the page.

    Attributes:
        lists: The keyword lists, by name: ``must_show``, ``show`` and
            ``ignore``.
        accepted_log_levels: The accepted log levels, shown but never
            written.
        show_log_levels: The effective log levels that are shown.
        critical: The ``critical`` flag of each static rule, by name.
        max_lines: The ``max_lines`` limit of ``long_log_entry``.
        version: A fingerprint of the file the values were read from.
    """

    lists: dict[str, KeywordField]
    accepted_log_levels: list[str]
    show_log_levels: list[str]
    critical: dict[str, bool]
    max_lines: int
    version: str = field(default="")


def read_form(path: Path) -> RulesForm:
    """Read filtering_rules.yaml as the fields on the page show it.

    Args:
        path: The filtering_rules.yaml to read.

    Returns:
        The values of the fields, with a missing setting as the run reads
        it: ``case_sensitive`` true, ``critical`` true, ``max_lines`` 200.

    Raises:
        RulesError: If the rule files have a mistake.
    """
    load_filtering_rules(path)
    content = path.read_bytes()
    data = _yaml().load(content.decode("utf-8"))
    lists = {
        name: KeywordField(
            case_sensitive=_setting(data[name], "case_sensitive", True),
            match_part_of_words=_setting(data[name], "match_part_of_words", False),
            keywords="\n".join(_entry_line(entry) for entry in data[name]["keywords"]),
        )
        for name in KEYWORD_LISTS
    }
    static = data.get("static_rules") or {}
    return RulesForm(
        lists=lists,
        accepted_log_levels=[str(v) for v in data["accepted_log_levels"]],
        show_log_levels=[str(v) for v in data["show_log_levels"]],
        critical={
            rule: _setting(static.get(rule) or {}, "critical", True)
            for rule in STATIC_RULES
        },
        max_lines=_setting(
            static.get("long_log_entry") or {}, "max_lines", DEFAULT_MAX_ENTRY_LINES
        ),
        version=fingerprint(content),
    )


def form_to_json(form: RulesForm) -> dict[str, object]:
    """Return the values of the fields, ready to be sent as JSON.

    Args:
        form: The values of the fields.

    Returns:
        The keyword lists by name, ``accepted_log_levels``,
        ``show_log_levels``, ``critical``, ``max_lines`` and ``version``.
    """
    lists: dict[str, object] = {
        name: {
            "case_sensitive": value.case_sensitive,
            "match_part_of_words": value.match_part_of_words,
            "keywords": value.keywords,
        }
        for name, value in form.lists.items()
    }
    return {
        **lists,
        "accepted_log_levels": form.accepted_log_levels,
        "show_log_levels": form.show_log_levels,
        "critical": form.critical,
        "max_lines": form.max_lines,
        "version": form.version,
    }


def form_from_json(content: object) -> tuple[RulesForm, bool]:
    """Read the values of the fields as the page sends them.

    Args:
        content: The JSON the page sent, already decoded.

    Returns:
        The values of the fields, and whether the user confirmed the
        changes that can make a log entry stop being a critical finding or
        a static finding.

    Raises:
        ValueError: If the content does not have the shape of the fields.
    """
    try:
        sent = _SentForm.model_validate(content)
    except ValidationError as error:
        raise ValueError("the fields do not have the expected shape") from error
    form = RulesForm(
        lists={
            name: KeywordField(
                field.case_sensitive, field.match_part_of_words, field.keywords
            )
            for name, field in (
                ("must_show", sent.must_show),
                ("show", sent.show),
                ("ignore", sent.ignore),
            )
        },
        accepted_log_levels=[],
        show_log_levels=sent.show_log_levels,
        critical=sent.critical.model_dump(),
        max_lines=sent.max_lines,
        version=sent.version,
    )
    return form, sent.confirmed


def form_mistakes(
    form: RulesForm, accepted_log_levels: list[str]
) -> dict[str, list[str]]:
    """Find the values of the fields that would be mistakes in the file.

    Args:
        form: The values of the fields.
        accepted_log_levels: The accepted log levels of filtering_rules.yaml.

    Returns:
        The mistakes by field, worded as when filtering_rules.yaml holds
        them; empty when there are none.
    """
    mistakes: dict[str, list[str]] = {}
    for name in KEYWORD_LISTS:
        found = parse_keywords(name, form.lists[name].keywords)[1]
        if found:
            mistakes[name] = found
    levels = [
        f"show_log_levels: {level} is not in accepted_log_levels"
        for level in form.show_log_levels
        if level not in accepted_log_levels
    ]
    if levels:
        mistakes["show_log_levels"] = levels
    if form.max_lines < 1:
        mistakes["max_lines"] = ["long_log_entry > max_lines: must be 1 or more"]
    return mistakes


def less_critical(before: RulesForm, after: RulesForm) -> list[str]:
    """List the changes that can make a log entry stop being found.

    Critical findings and static findings are always shown, and the only
    way out is an explicit change by the user (D-015), so each change that
    can make a log entry stop being one is confirmed on the page before it
    is saved. A higher ``max_lines`` is listed whether ``long_log_entry`` is
    critical or not. A change that can only find more, such as a
    new keyword in ``must_show``, is not listed.

    Args:
        before: The fields as filtering_rules.yaml holds them now.
        after: The fields to save. Their keyword texts must have no
            mistakes.

    Returns:
        One line per change, such as ``must_show: TimeOut is removed``.
    """
    changes: list[str] = []
    old, new = before.lists["must_show"], after.lists["must_show"]
    kept = set(_keywords("must_show", new.keywords))
    changes.extend(
        f"must_show: {keyword} is removed"
        for keyword in dict.fromkeys(_keywords("must_show", old.keywords))
        if keyword not in kept
    )
    if not old.case_sensitive and new.case_sensitive:
        changes.append("must_show: case_sensitive false → true")
    if old.match_part_of_words and not new.match_part_of_words:
        changes.append("must_show: match_part_of_words true → false")
    changes.extend(
        f"{rule}: critical true → false"
        for rule in STATIC_RULES
        if before.critical[rule] and not after.critical[rule]
    )
    if after.max_lines > before.max_lines:
        changes.append(
            f"long_log_entry: max_lines {before.max_lines} → {after.max_lines}"
        )
    return changes


def _keywords(name: str, text: str) -> list[str]:
    keywords: list[str] = []
    for entry in parse_keywords(name, text)[0]:
        if isinstance(entry, dict):
            keywords.append(_label(entry))
        else:
            keywords.extend(entry if isinstance(entry, list) else [entry])
    return keywords


def _label(entry: Any) -> str:
    """Name an all rule from the file or the fields, as the fields write it."""
    return all_rule_label(
        tuple(
            tuple(str(f) for f in part) if isinstance(part, list) else (str(part),)
            for part in entry["all"]
        )
    )


def fingerprint(content: bytes) -> str:
    """Return a fingerprint of the content of a rule file.

    Args:
        content: The bytes of the file.

    Returns:
        The SHA-256 of the bytes, in hexadecimal.
    """
    return hashlib.sha256(content).hexdigest()


def parse_keywords(name: str, text: str) -> tuple[list[_Entry], list[str]]:
    """Read the text of a keyword field into the entries of the list.

    Args:
        name: The name of the list, such as ``show``, used in the mistakes.
        text: One entry per line; a blank line is skipped.

    Returns:
        The entries, a single keyword, a group of keywords or an all rule,
        and the mistakes, worded as when filtering_rules.yaml holds them.
    """
    entries: list[_Entry] = []
    mistakes: list[str] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        where = f"{name} > keywords > entry {len(entries) + 1}"
        if line.lstrip().startswith(_ALL):
            parts, mistake = _split_all(line.lstrip()[len(_ALL) :])
            if mistake is not None:
                mistakes.append(f"{where}: {mistake}")
            entries.append({"all": parts})
            continue
        keywords, mistake = _split_line(line)
        if mistake is not None:
            mistakes.append(f"{where}: {mistake}")
        elif "" in keywords:
            mistakes.append(f"{where}: a keyword must not be empty")
        entries.append(keywords[0] if len(keywords) == 1 else keywords)
    return entries, mistakes


def write_form(path: Path, form: RulesForm, now: datetime | None = None) -> Path:
    """Write the changed values of the fields to filtering_rules.yaml.

    Args:
        path: The filtering_rules.yaml to write.
        form: The values of the fields. Their keyword texts must have no
            mistakes; ``accepted_log_levels`` and ``version`` are not used.
        now: The time of the save, for the name of the copy; the current
            time when None.

    Returns:
        The copy of the file as it was, in ``rules_history/``.

    Raises:
        RulesError: If a keyword text has a mistake, or the new file would
            break a rule of its format. The file is then not written.
    """
    original = path.read_bytes()
    text = original.decode("utf-8")
    yaml = _yaml()
    data = yaml.load(text)
    problems: list[str] = []
    for name in KEYWORD_LISTS:
        problems.extend(_apply_list(data[name], name, form.lists[name]))
    if problems:
        raise RulesError(f"{path}: " + "; ".join(problems))
    _apply_value(data, "show_log_levels", form.show_log_levels, flow=True)
    _apply_static_rules(data, form)
    stream = io.StringIO()
    yaml.dump(data, stream)
    written = stream.getvalue()
    if "\r\n" in text:
        written = written.replace("\n", "\r\n")
    temporary = path.with_name(f".{path.name}.saving")
    try:
        temporary.write_bytes(written.encode("utf-8"))
        load_filtering_rules(temporary)
        copy = _keep_copy(path, original, now or datetime.now(UTC))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return copy


class _Sent(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)


class _SentList(_Sent):
    case_sensitive: bool
    match_part_of_words: bool
    keywords: str


class _SentCritical(_Sent):
    missing_log_level: bool
    invalid_log_level: bool
    embedded_log_level: bool
    invalid_timestamp: bool
    interrupted_log_line: bool
    missing_end_of_file: bool
    long_log_entry: bool


class _SentForm(_Sent):
    must_show: _SentList
    show: _SentList
    ignore: _SentList
    show_log_levels: list[str]
    critical: _SentCritical
    max_lines: int
    version: str = ""
    confirmed: bool = False


def _yaml() -> YAML:
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def _setting(section: Any, name: str, missing: Any) -> Any:
    value = section.get(name) if isinstance(section, dict) else None
    return missing if value is None else value


def _entry_line(entry: Any) -> str:
    if isinstance(entry, dict):
        return _label(entry)
    group = entry if isinstance(entry, list) else [entry]
    return ", ".join(_keyword_text(str(keyword)) for keyword in group)


def _keyword_text(keyword: str) -> str:
    plain = (
        keyword
        and keyword == keyword.strip()
        and not set(keyword) & {",", '"'}
        and not keyword.startswith(_ALL)
    )
    return keyword if plain else '"' + keyword.replace('"', '""') + '"'


def _split_all(text: str) -> tuple[list[_Part], str | None]:
    """Split the parts of an all rule line, a group in square brackets."""
    parts: list[_Part] = []
    rest = text.strip()
    if not rest:
        return parts, "an all rule needs at least two parts"
    while True:
        rest = rest.lstrip()
        part: _Part
        if rest.startswith("["):
            close = _closing_bracket(rest)
            if close is None:
                return parts, "a square bracket is not closed"
            inner = rest[1:close]
            if not inner.strip():
                return parts, "the group in square brackets is empty"
            forms, mistake = _split_line(inner)
            if mistake is None and any("[" in f or "]" in f for f in forms):
                mistake = "a group cannot hold another group"
            if mistake is not None:
                return parts, mistake
            part = forms
            rest = rest[close + 1 :].lstrip()
            if rest and not rest.startswith(","):
                return parts, "a comma must follow the closing square bracket"
        elif rest.startswith('"'):
            keyword, rest, closed = _quoted(rest[1:])
            if not closed:
                return parts, "a quote is not closed"
            rest = rest.lstrip()
            if rest and not rest.startswith(","):
                return parts, "a comma must follow the closing quote"
            part = keyword
        else:
            keyword, comma, after = rest.partition(",")
            keyword = keyword.strip()
            if "[" in keyword or "]" in keyword:
                return parts, "a square bracket must start the group"
            if '"' in keyword:
                return parts, "a quote must start the keyword"
            part = keyword
            rest = comma + after
        parts.append(part)
        if not rest:
            break
        rest = rest[1:]
    return parts, _all_mistake(parts)


def _closing_bracket(text: str) -> int | None:
    """Find the square bracket that closes the group at the start of text.

    A bracket inside double quotes does not count; a second opening bracket
    outside quotes is found later as a group inside a group.
    """
    quoted = False
    depth = 0
    for index, character in enumerate(text):
        if character == '"':
            quoted = not quoted
        elif not quoted and character == "[":
            depth += 1
        elif not quoted and character == "]":
            depth -= 1
            if depth == 0:
                return index
    return None


def _all_mistake(parts: list[_Part]) -> str | None:
    """Check the parts of an all rule as filtering_rules.yaml is checked."""
    if len(parts) < 2:
        return "an all rule needs at least two parts"
    forms = [tuple(p) if isinstance(p, list) else (p,) for p in parts]
    if any("" in f for f in forms):
        return "a keyword must not be empty"
    if len(set(forms)) < len(forms):
        return "the same part stands twice"
    return None


def _split_line(line: str) -> tuple[list[str], str | None]:
    """Split a line at the commas outside double quotes."""
    keywords: list[str] = []
    rest = line
    while True:
        rest = rest.lstrip()
        if rest.startswith('"'):
            keyword, rest, closed = _quoted(rest[1:])
            if not closed:
                return keywords, "a quote is not closed"
            rest = rest.lstrip()
            if rest and not rest.startswith(","):
                return keywords, "a comma must follow the closing quote"
        else:
            keyword, comma, after = rest.partition(",")
            keyword = keyword.strip()
            if '"' in keyword:
                return keywords, "a quote must start the keyword"
            rest = comma + after
        keywords.append(keyword)
        if not rest:
            return keywords, None
        rest = rest[1:]


def _quoted(text: str) -> tuple[str, str, bool]:
    """Read a quoted keyword up to its closing quote."""
    keyword: list[str] = []
    index = 0
    while index < len(text):
        if text[index] == '"':
            if text[index + 1 : index + 2] == '"':
                keyword.append('"')
                index += 2
                continue
            return "".join(keyword), text[index + 1 :], True
        keyword.append(text[index])
        index += 1
    return "".join(keyword), "", False


def _apply_list(section: Any, name: str, wanted: KeywordField) -> list[str]:
    entries, mistakes = parse_keywords(name, wanted.keywords)
    if mistakes:
        return mistakes
    old = section["keywords"]
    current = [_plain(e) for e in old]
    if current != entries:
        section["keywords"] = _new_keywords(old, current, entries)
    _apply_setting(section, "case_sensitive", wanted.case_sensitive, True)
    _apply_setting(section, "match_part_of_words", wanted.match_part_of_words, False)
    return []


def _new_keywords(
    old: CommentedSeq, current: list[_Entry], entries: list[_Entry]
) -> CommentedSeq:
    """Build the new keywords, keeping the quotes and comments of kept entries."""
    keywords = CommentedSeq()
    # A list with an all rule is written one entry per line, to stay readable.
    if old.fa.flow_style() and not any(isinstance(e, dict) for e in entries):
        keywords.fa.set_flow_style()
    else:
        keywords.fa.set_block_style()
    unused = list(range(len(current)))
    for entry in entries:
        index = next((i for i in unused if current[i] == entry), None)
        if index is None:
            keywords.append(_new_entry(entry))
            continue
        unused.remove(index)
        keywords.append(old[index])
        if index in old.ca.items:
            keywords.ca.items[len(keywords) - 1] = old.ca.items[index]
    return keywords


def _plain(entry: Any) -> _Entry:
    """Turn an entry as ruamel.yaml reads it into plain text and lists."""
    if isinstance(entry, dict):
        return {
            "all": [
                [str(f) for f in part] if isinstance(part, list) else str(part)
                for part in entry["all"]
            ]
        }
    return [str(e) for e in entry] if isinstance(entry, list) else str(entry)


def _new_entry(entry: Any) -> Any:
    if isinstance(entry, str):
        return DoubleQuotedScalarString(entry) if "," in entry else entry
    if isinstance(entry, dict):
        parts = CommentedSeq(_new_entry(part) for part in entry["all"])
        parts.fa.set_flow_style()
        return CommentedMap(all=parts)
    group = CommentedSeq(_new_entry(keyword) for keyword in entry)
    group.fa.set_flow_style()
    return group


def _apply_setting(section: Any, name: str, wanted: Any, missing: Any) -> None:
    if _setting(section, name, missing) != wanted:
        section[name] = wanted


def _apply_value(data: Any, name: str, wanted: list[str], *, flow: bool) -> None:
    if [str(v) for v in data[name]] != wanted:
        value = CommentedSeq(wanted)
        if flow:
            value.fa.set_flow_style()
        data[name] = value


def _apply_static_rules(data: Any, form: RulesForm) -> None:
    static = data.get("static_rules")
    for rule in STATIC_RULES:
        section = static.get(rule) if isinstance(static, dict) else None
        wanted: dict[str, Any] = {"critical": form.critical[rule]}
        if rule == "long_log_entry":
            wanted["max_lines"] = form.max_lines
        missing = {"critical": True, "max_lines": DEFAULT_MAX_ENTRY_LINES}
        if all(_setting(section, k, missing[k]) == v for k, v in wanted.items()):
            continue
        if not isinstance(static, dict):
            static = CommentedMap()
            data["static_rules"] = static
        if not isinstance(section, dict):
            section = CommentedMap()
            section.fa.set_flow_style()
            static[rule] = section
        for name, value in wanted.items():
            _apply_setting(section, name, value, missing[name])


def _keep_copy(path: Path, content: bytes, now: datetime) -> Path:
    """Keep the file as it was in rules_history, never over an earlier copy."""
    history = path.parent / HISTORY_FOLDER
    history.mkdir(exist_ok=True)
    stem = f"{path.stem}.{now:%Y-%m-%dT%H-%M-%S}"
    copy = history / f"{stem}{path.suffix}"
    number = 2
    while copy.exists():
        copy = history / f"{stem}_{number}{path.suffix}"
        number += 1
    copy.write_bytes(content)
    return copy
