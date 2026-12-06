"""Reading the filter lists from filtering_rules.yaml.

The file holds three keyword lists, ``must_show``, ``show`` and ``ignore``,
each with its own ``case_sensitive`` setting; the ``log_levels`` list; and,
kept apart, the ``effective_level`` rule that finds the log line's own log
level. A keyword list entry is a single keyword or a group of keywords in
square brackets, such as ``[failed, FAILED, Failed]``; every keyword in a
group counts on its own.

Mistakes in the file stop the run with a message that says what is wrong and
where. A misspelled list name must never make a list disappear quietly,
because a missing ``must_show`` list would hide critical findings. A missing
``case_sensitive`` setting is not a mistake: the list is case-sensitive and a
warning says so.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, NoReturn

import yaml
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

_KEYWORD_LISTS = ("must_show", "show", "ignore")
_TOP_LEVEL_NAMES = (*_KEYWORD_LISTS, "log_levels", "effective_level")

_NonEmptyText = Annotated[str, StringConstraints(min_length=1)]


class RulesError(Exception):
    """Raised when filtering_rules.yaml cannot be read or breaks a rule."""


@dataclass(frozen=True, slots=True)
class KeywordList:
    """One keyword list, with its groups flattened into single keywords.

    Attributes:
        name: The name of the list in the file, such as ``must_show``.
        keywords: Every keyword of the list, in the order of the file.
        case_sensitive: True when a keyword only matches the same letter
            case.
    """

    name: str
    keywords: tuple[str, ...]
    case_sensitive: bool


@dataclass(frozen=True, slots=True)
class EffectiveLevelRule:
    """Where the effective log level stands on a log line.

    Attributes:
        after: The text whose first occurrence on the log line comes
            directly before the effective log level, such as ``": "``.
        opening: The character before the log level, such as ``[``.
        closing: The character after the log level, such as ``]``.
    """

    after: str
    opening: str
    closing: str


@dataclass(frozen=True, slots=True)
class FilteringRules:
    """Everything filtering_rules.yaml decides.

    Attributes:
        must_show: Keywords whose log lines are critical findings.
        show: Keywords whose log lines are findings.
        ignore: Keywords whose log lines are hidden.
        log_levels: The effective log levels whose log lines are shown.
        effective_level: The rule that finds the effective log level.
    """

    must_show: KeywordList
    show: KeywordList
    ignore: KeywordList
    log_levels: tuple[str, ...]
    effective_level: EffectiveLevelRule


@dataclass(frozen=True, slots=True)
class LoadedRules:
    """The result of reading filtering_rules.yaml.

    Attributes:
        rules: The filter lists and the effective level rule.
        warnings: Messages about settings that were missing and given their
            default value.
    """

    rules: FilteringRules
    warnings: tuple[str, ...]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _KeywordListFile(_Strict):
    case_sensitive: bool | None = None
    keywords: list[Any]


class _EffectiveLevelFile(_Strict):
    after: _NonEmptyText
    brackets: Annotated[str, StringConstraints(min_length=2, max_length=2)]


class _RulesFile(_Strict):
    must_show: _KeywordListFile
    show: _KeywordListFile
    ignore: _KeywordListFile
    log_levels: list[_NonEmptyText]
    effective_level: _EffectiveLevelFile


def load_filtering_rules(path: Path) -> LoadedRules:
    """Read and check filtering_rules.yaml.

    Args:
        path: The file to read.

    Returns:
        The filter lists, the effective level rule and any warnings.

    Raises:
        RulesError: If the file cannot be read, is not valid YAML, or breaks
            a rule of the format. The message names the file and every
            mistake found.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise RulesError(f"{path}: cannot be read: {error.strerror}") from error
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise RulesError(f"{path}: is not valid YAML: {error}") from error
    if data is None:
        raise RulesError(f"{path}: is empty")
    problems = [
        problem
        for name in _KEYWORD_LISTS
        for problem in _keyword_problems(name, _raw_keywords(data, name))
    ]
    try:
        parsed = _RulesFile.model_validate(data)
    except ValidationError as error:
        _fail(path, [_describe(e) for e in error.errors()] + problems)
    if problems:
        _fail(path, problems)

    warnings = tuple(
        f"{name}: case_sensitive is missing; the list is case-sensitive"
        for name in _KEYWORD_LISTS
        if getattr(parsed, name).case_sensitive is None
    )
    rule = parsed.effective_level
    rules = FilteringRules(
        must_show=_keyword_list("must_show", parsed.must_show),
        show=_keyword_list("show", parsed.show),
        ignore=_keyword_list("ignore", parsed.ignore),
        log_levels=tuple(parsed.log_levels),
        effective_level=EffectiveLevelRule(
            rule.after, rule.brackets[0], rule.brackets[1]
        ),
    )
    return LoadedRules(rules, warnings)


def _fail(path: Path, problems: list[str]) -> NoReturn:
    lines = "\n".join(f"  - {problem}" for problem in problems)
    raise RulesError(f"{path}: has mistakes:\n{lines}")


def _raw_keywords(data: object, name: str) -> list[Any]:
    """Return the keyword entries of a list as written, or none if misshapen.

    The keywords are checked from the file as written, so their mistakes are
    reported together with mistakes elsewhere in the file.
    """
    section = data.get(name) if isinstance(data, dict) else None
    keywords = section.get("keywords") if isinstance(section, dict) else None
    return keywords if isinstance(keywords, list) else []


def _keyword_problems(name: str, entries: list[Any]) -> list[str]:
    """Check that every entry is a keyword or a group of keywords."""
    problems: list[str] = []
    for number, entry in enumerate(entries, start=1):
        where = f"{name} > keywords > entry {number}"
        group = entry if isinstance(entry, list) else [entry]
        if not group:
            problems.append(f"{where}: the group in square brackets is empty")
        for keyword in group:
            if isinstance(keyword, list):
                problems.append(f"{where}: a group cannot hold another group")
            elif not isinstance(keyword, str):
                problems.append(
                    f"{where}: {keyword!r} must be text; put it in quotes, "
                    f"for example '{keyword}'"
                )
            elif not keyword:
                problems.append(f"{where}: a keyword must not be empty")
    return problems


def _keyword_list(name: str, parsed: _KeywordListFile) -> KeywordList:
    keywords: list[str] = []
    for entry in parsed.keywords:
        keywords.extend(entry if isinstance(entry, list) else [entry])
    case_sensitive = True if parsed.case_sensitive is None else parsed.case_sensitive
    return KeywordList(name, tuple(keywords), case_sensitive)


def _describe(error: Any) -> str:
    """Turn one pydantic error into a message a user of the file understands."""
    loc: tuple[object, ...] = error["loc"]
    where = " > ".join(
        f"entry {part + 1}" if isinstance(part, int) else str(part) for part in loc
    )
    kind = error["type"]
    if kind == "extra_forbidden":
        return f"{where}: unknown name; the allowed names here are " + (
            _allowed_names(loc)
        )
    if kind == "missing":
        return f"{where}: is missing"
    if kind == "string_type":
        return f"{where}: must be text; put it in quotes"
    if kind in ("string_too_short", "string_too_long") and loc[-1] == "brackets":
        return f"{where}: must be exactly two characters, for example '[]'"
    if kind == "string_too_short":
        return f"{where}: must not be empty"
    if kind == "bool_type":
        return f"{where}: must be true or false"
    if kind == "model_type":
        return f"{where or 'the file'}: must hold the names " + _allowed_names(
            (*loc, "")
        )
    if kind == "list_type":
        return f"{where}: must be a list in square brackets, for example [a, b]"
    return f"{where}: {error['msg']}"


def _allowed_names(loc: tuple[object, ...]) -> str:
    """Name what may stand at the level of the last part of ``loc``."""
    if len(loc) <= 1:
        return ", ".join(_TOP_LEVEL_NAMES)
    if loc[0] in _KEYWORD_LISTS:
        return "case_sensitive, keywords"
    return "after, brackets"
