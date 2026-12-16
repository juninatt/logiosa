"""Reading the filter lists and the log format.

filtering_rules.yaml says what the user wants to see. It holds three keyword
lists, ``must_show``, ``show`` and ``ignore``, each with its own
``case_sensitive`` and ``match_part_of_words`` settings; the
``accepted_log_levels`` and ``show_log_levels`` lists; and a ``critical``
flag for each static rule. A keyword list entry is a single keyword or a
group of keywords in square brackets, such as ``[failed, FAILED, Failed]``;
every keyword in a group counts on its own. An entry can also be an all
rule, such as ``all: [[failed, FAILED], "slot 4"]``: it matches a log entry
only when every part matches somewhere in it, and a part is a keyword or a
group of forms, any one of which counts for the part.

log_format.yaml, in the same folder, says how the log files are written:
the ``effective_level`` rule that finds the log line's own log level, the
``timestamp`` rule that says where the timestamp stands, the
``entry_start`` rule whose pattern marks the first log line of a log entry,
and the ``end_of_file_keywords`` list that recognises the log request
ending the log file of the day the logs were fetched. The list was named
``log_request`` in version 1.0.0; that name is still read, with a warning
that names the new one. It changes only when the log format
changes. Without ``entry_start`` every log line is a log entry of its own,
and a warning says so, so that log_format.yaml files written before the rule
existed keep working.

Mistakes in either file stop the run with a message that says what is wrong and
where. A misspelled name must never make a list or a setting disappear
quietly, because a missing ``must_show`` list would hide critical findings.
A missing ``case_sensitive`` setting is not a mistake: the list is
case-sensitive and a warning says so. A missing ``match_part_of_words``
setting is off, without a warning. A missing ``critical`` flag is not a
mistake either: the static rule is critical and a warning says so. A value
in ``show_log_levels`` that is not in ``accepted_log_levels``, compared with
the same letter case, selects no log line, and a warning says so. The
static rule ``long_log_entry`` also has a ``max_lines`` limit; a missing
limit is 200, without a warning.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, NoReturn

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

KEYWORD_LISTS = ("must_show", "show", "ignore")
STATIC_RULES = (
    "missing_log_level",
    "invalid_log_level",
    "embedded_log_level",
    "invalid_timestamp",
    "interrupted_log_line",
    "missing_end_of_file",
    "long_log_entry",
)
_FILTERING_NAMES = (
    *KEYWORD_LISTS,
    "accepted_log_levels",
    "show_log_levels",
    "static_rules",
)
_END_OF_FILE_KEYWORDS = "end_of_file_keywords"
_OLD_END_OF_FILE_KEYWORDS = "log_request"
_ENTRY_START = "entry_start"
_LOG_FORMAT_NAMES = (
    "effective_level",
    "timestamp",
    _ENTRY_START,
    _END_OF_FILE_KEYWORDS,
)

LOG_FORMAT_FILE = "log_format.yaml"

_NonEmptyText = Annotated[str, StringConstraints(min_length=1)]

DEFAULT_MAX_ENTRY_LINES = 200
"""The limit of ``long_log_entry`` when ``max_lines`` is missing."""


class RulesError(Exception):
    """Raised when filtering_rules.yaml or log_format.yaml cannot be used."""


AllRule = tuple[tuple[str, ...], ...]
"""An all rule: its parts, each with its forms; any one form counts."""


@dataclass(frozen=True, slots=True)
class KeywordList:
    """One keyword list, with its groups flattened into single keywords.

    Attributes:
        name: The name of the list in the file, such as ``must_show``.
        keywords: Every keyword of the list, in the order of the file.
        case_sensitive: True when a keyword only matches the same letter
            case.
        match_part_of_words: True when a keyword also matches as part of
            another word, such as ``warn`` in ``warning``.
        all_rules: The all rules of the list, in the order of the file.
            The list's settings apply to every part.
    """

    name: str
    keywords: tuple[str, ...]
    case_sensitive: bool
    match_part_of_words: bool = False
    all_rules: tuple[AllRule, ...] = ()


def keyword_text(keyword: str) -> str:
    """Write a keyword as it stands in a field of lo ui.

    A keyword with a comma, a double quote, a square bracket, or a space at
    either end is put in double quotes, with each double quote doubled.

    Args:
        keyword: The keyword.

    Returns:
        The keyword, quoted when needed.
    """
    plain = (
        keyword
        and keyword == keyword.strip()
        and not set(keyword) & {",", '"', "[", "]"}
    )
    return keyword if plain else '"' + keyword.replace('"', '""') + '"'


def all_rule_label(rule: AllRule) -> str:
    """Name an all rule as it stands in a field of lo ui.

    Args:
        rule: The parts of the all rule.

    Returns:
        The rule, such as ``all: [failed, FAILED], slot 4``.
    """
    parts = (
        keyword_text(forms[0])
        if len(forms) == 1
        else "[" + ", ".join(keyword_text(form) for form in forms) + "]"
        for forms in rule
    )
    return "all: " + ", ".join(parts)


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
class TimestampRule:
    """Where the timestamp stands on a log line.

    Attributes:
        word: The position of the word that holds the timestamp, counted
            from 1 and separated by spaces.
    """

    word: int


@dataclass(frozen=True, slots=True)
class EntryStartRule:
    """Where a log entry begins.

    Attributes:
        pattern: A regular expression that matches the start of the first
            log line of a log entry. Every log line it does not match is a
            continuation line of the log entry before it.
    """

    pattern: str


@dataclass(frozen=True, slots=True)
class CriticalFlags:
    """Which static rules present their log lines as critical findings.

    A static rule without the flag presents its log lines as static
    findings. Both are always shown.

    Attributes:
        missing_log_level: The rule for log lines where nothing stands
            where the effective log level belongs.
        invalid_log_level: The rule for log lines where something other
            than an accepted log level stands there.
        embedded_log_level: The rule for log lines with an embedded log level.
        invalid_timestamp: The rule for log lines whose timestamp is missing
            or cannot be read.
        interrupted_log_line: The rule for interrupted log lines.
        missing_end_of_file: The rule for log files that lack their end.
        long_log_entry: The rule for log entries with more log lines than
            its limit.
    """

    missing_log_level: bool
    invalid_log_level: bool
    embedded_log_level: bool
    invalid_timestamp: bool
    interrupted_log_line: bool
    missing_end_of_file: bool
    long_log_entry: bool


@dataclass(frozen=True, slots=True)
class FilteringRules:
    """Everything filtering_rules.yaml and log_format.yaml decide.

    Attributes:
        must_show: Keywords whose log lines are critical findings.
        show: Keywords whose log lines are findings.
        ignore: Keywords whose log lines are hidden.
        accepted_log_levels: The values that count as effective log
            levels.
        show_log_levels: The effective log levels whose log lines are shown.
        critical: The ``critical`` flag of each static rule.
        effective_level: The rule from log_format.yaml that finds the
            effective log level.
        timestamp: The rule from log_format.yaml that says where the
            timestamp stands.
        end_of_file_keywords: The keywords from log_format.yaml that
            recognise the log request, which ends the log file of the day
            the logs were fetched.
        entry_start: The rule from log_format.yaml that says where a log
            entry begins, or None when every log line is a log entry of its
            own.
        max_entry_lines: The most log lines a log entry may have before the
            static rule ``long_log_entry`` finds it.
    """

    must_show: KeywordList
    show: KeywordList
    ignore: KeywordList
    accepted_log_levels: tuple[str, ...]
    show_log_levels: tuple[str, ...]
    critical: CriticalFlags
    effective_level: EffectiveLevelRule
    timestamp: TimestampRule
    end_of_file_keywords: KeywordList
    entry_start: EntryStartRule | None = None
    max_entry_lines: int = DEFAULT_MAX_ENTRY_LINES


@dataclass(frozen=True, slots=True)
class LoadedRules:
    """The result of reading filtering_rules.yaml and log_format.yaml.

    Attributes:
        rules: The filter lists and the log format.
        warnings: Messages about settings that were missing and given their
            default value.
    """

    rules: FilteringRules
    warnings: tuple[str, ...]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _KeywordListFile(_Strict):
    case_sensitive: bool | None = None
    match_part_of_words: bool = False
    keywords: list[Any]


class _EffectiveLevelFile(_Strict):
    after: _NonEmptyText
    brackets: Annotated[str, StringConstraints(min_length=2, max_length=2)]


class _TimestampFile(_Strict):
    word: Annotated[int, Field(ge=1)]


class _EntryStartFile(_Strict):
    pattern: _NonEmptyText


class _StaticRuleFile(_Strict):
    critical: bool | None = None


class _LongLogEntryFile(_StaticRuleFile):
    max_lines: Annotated[int, Field(ge=1)] = DEFAULT_MAX_ENTRY_LINES


class _StaticRulesFile(_Strict):
    missing_log_level: _StaticRuleFile | None = None
    invalid_log_level: _StaticRuleFile | None = None
    embedded_log_level: _StaticRuleFile | None = None
    invalid_timestamp: _StaticRuleFile | None = None
    interrupted_log_line: _StaticRuleFile | None = None
    missing_end_of_file: _StaticRuleFile | None = None
    long_log_entry: _LongLogEntryFile | None = None


class _RulesFile(_Strict):
    must_show: _KeywordListFile
    show: _KeywordListFile
    ignore: _KeywordListFile
    accepted_log_levels: Annotated[list[_NonEmptyText], Field(min_length=1)]
    show_log_levels: list[_NonEmptyText]
    static_rules: _StaticRulesFile | None = None


class _LogFormatFile(_Strict):
    effective_level: _EffectiveLevelFile
    timestamp: _TimestampFile
    entry_start: _EntryStartFile | None = None
    end_of_file_keywords: _KeywordListFile | None = None
    log_request: _KeywordListFile | None = None


def load_filtering_rules(path: Path) -> LoadedRules:
    """Read and check filtering_rules.yaml and the log_format.yaml next to it.

    Args:
        path: The filtering_rules.yaml to read. log_format.yaml is read from
            the same folder.

    Returns:
        The filter lists, the critical flags, the log format and any
        warnings.

    Raises:
        RulesError: If a file cannot be read, is not valid YAML, or breaks a
            rule of its format. The message names the file and every
            mistake found.
    """
    data = _read(path)
    problems = [
        problem
        for name in KEYWORD_LISTS
        for problem in _keyword_problems(
            name, _raw_keywords(data, name), all_rules=True
        )
    ]
    try:
        parsed = _RulesFile.model_validate(data)
    except ValidationError as error:
        described = [_describe(e, _FILTERING_NAMES) for e in error.errors()]
        _fail(path, described + problems)
    if problems:
        _fail(path, problems)
    log_format, end_of_file = _load_log_format(path.parent / LOG_FORMAT_FILE)

    warnings = [
        f"{name}: case_sensitive is missing; the list is case-sensitive"
        for name in KEYWORD_LISTS
        if getattr(parsed, name).case_sensitive is None
    ]
    if log_format.entry_start is None:
        warnings.append(
            f"{LOG_FORMAT_FILE}: {_ENTRY_START} is missing; every log line is a "
            "log entry of its own"
        )
    if log_format.end_of_file_keywords is None:
        warnings.append(
            f"{LOG_FORMAT_FILE}: {_OLD_END_OF_FILE_KEYWORDS} is an old name; "
            f"rename it {_END_OF_FILE_KEYWORDS}"
        )
    if end_of_file.case_sensitive is None:
        warnings.append(
            f"{_END_OF_FILE_KEYWORDS}: case_sensitive is missing; the list is "
            "case-sensitive"
        )
    warnings += [
        f"show_log_levels: {value} is not in accepted_log_levels; "
        "it selects no log line"
        for value in dict.fromkeys(parsed.show_log_levels)
        if value not in parsed.accepted_log_levels
    ]
    static_rules = parsed.static_rules or _StaticRulesFile()
    flags: dict[str, bool] = {}
    for name in STATIC_RULES:
        entry: _StaticRuleFile | None = getattr(static_rules, name)
        flag = None if entry is None else entry.critical
        if flag is None:
            warnings.append(
                f"static_rules > {name}: critical is missing; the rule is critical"
            )
        flags[name] = True if flag is None else flag
    long_entry = static_rules.long_log_entry
    rule = log_format.effective_level
    rules = FilteringRules(
        must_show=_keyword_list("must_show", parsed.must_show),
        show=_keyword_list("show", parsed.show),
        ignore=_keyword_list("ignore", parsed.ignore),
        accepted_log_levels=tuple(parsed.accepted_log_levels),
        show_log_levels=tuple(parsed.show_log_levels),
        critical=CriticalFlags(**flags),
        effective_level=EffectiveLevelRule(
            rule.after, rule.brackets[0], rule.brackets[1]
        ),
        timestamp=TimestampRule(log_format.timestamp.word),
        end_of_file_keywords=_keyword_list(_END_OF_FILE_KEYWORDS, end_of_file),
        entry_start=(
            None
            if log_format.entry_start is None
            else EntryStartRule(log_format.entry_start.pattern)
        ),
        max_entry_lines=(
            DEFAULT_MAX_ENTRY_LINES if long_entry is None else long_entry.max_lines
        ),
    )
    return LoadedRules(rules, tuple(warnings))


def _load_log_format(path: Path) -> tuple[_LogFormatFile, _KeywordListFile]:
    """Read and check log_format.yaml.

    Returns the file and its ``end_of_file_keywords`` list, which may stand
    under its old name ``log_request``, but not under both names.
    """
    data = _read(path)
    problems = [
        problem
        for name in (_END_OF_FILE_KEYWORDS, _OLD_END_OF_FILE_KEYWORDS)
        for problem in _keyword_problems(name, _raw_keywords(data, name))
    ]
    try:
        parsed = _LogFormatFile.model_validate(data)
    except ValidationError as error:
        described = [_describe(e, _LOG_FORMAT_NAMES) for e in error.errors()]
        _fail(path, described + problems)
    end_of_file = parsed.end_of_file_keywords or parsed.log_request
    if parsed.end_of_file_keywords is not None and parsed.log_request is not None:
        problems.append(
            f"{_OLD_END_OF_FILE_KEYWORDS}: is the old name of "
            f"{_END_OF_FILE_KEYWORDS}; keep only {_END_OF_FILE_KEYWORDS}"
        )
    elif end_of_file is None:
        problems.append(f"{_END_OF_FILE_KEYWORDS}: is missing")
    if problems or end_of_file is None:
        _fail(path, problems)
    if parsed.entry_start is not None:
        try:
            re.compile(parsed.entry_start.pattern)
        except re.error as error:
            _fail(
                path,
                [
                    f"{_ENTRY_START} > pattern: is not a valid regular "
                    f"expression: {error}"
                ],
            )
    return parsed, end_of_file


def _read(path: Path) -> object:
    """Read a YAML file that must exist and hold something."""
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
    return data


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


def _keyword_problems(
    name: str, entries: list[Any], *, all_rules: bool = False
) -> list[str]:
    """Check that every entry is a keyword, a group of keywords or an all rule."""
    problems: list[str] = []
    for number, entry in enumerate(entries, start=1):
        where = f"{name} > keywords > entry {number}"
        if all_rules and isinstance(entry, dict):
            problems.extend(f"{where}: {problem}" for problem in _all_problems(entry))
            continue
        problems.extend(f"{where}: {problem}" for problem in _group_problems(entry))
    return problems


def _group_problems(entry: Any) -> list[str]:
    """Check one keyword or group of keywords."""
    group = entry if isinstance(entry, list) else [entry]
    if not group:
        return ["the group in square brackets is empty"]
    problems: list[str] = []
    for keyword in group:
        if isinstance(keyword, list):
            problems.append("a group cannot hold another group")
        elif not isinstance(keyword, str):
            problems.append(
                f"{keyword!r} must be text; put it in quotes, for example '{keyword}'"
            )
        elif not keyword:
            problems.append("a keyword must not be empty")
    return problems


def _all_problems(entry: dict[Any, Any]) -> list[str]:
    """Check one all rule, written as ``all: [part, part, ...]``."""
    if list(entry) != ["all"]:
        return ["an entry with a name must be all: [part, part]"]
    parts = entry["all"]
    if not isinstance(parts, list) or len(parts) < 2:
        return ["an all rule needs at least two parts"]
    problems = [problem for part in parts for problem in _group_problems(part)]
    if not problems and len({_forms(part) for part in parts}) < len(parts):
        problems.append("the same part stands twice")
    return problems


def _forms(part: str | list[str]) -> tuple[str, ...]:
    """Return the forms of a part of an all rule: one keyword, or a group."""
    return tuple(part) if isinstance(part, list) else (part,)


def _keyword_list(name: str, parsed: _KeywordListFile) -> KeywordList:
    keywords: list[str] = []
    all_rules: list[AllRule] = []
    for entry in parsed.keywords:
        if isinstance(entry, dict):
            rule = tuple(_forms(part) for part in entry["all"])
            if rule not in all_rules:
                all_rules.append(rule)
        else:
            keywords.extend(entry if isinstance(entry, list) else [entry])
    case_sensitive = True if parsed.case_sensitive is None else parsed.case_sensitive
    return KeywordList(
        name,
        tuple(keywords),
        case_sensitive,
        parsed.match_part_of_words,
        tuple(all_rules),
    )


def _describe(error: Any, names: tuple[str, ...]) -> str:
    """Turn one pydantic error into a message a user of the file understands.

    ``names`` are the names that may stand at the top of the file.
    """
    loc: tuple[object, ...] = error["loc"]
    where = " > ".join(
        f"entry {part + 1}" if isinstance(part, int) else str(part) for part in loc
    )
    kind = error["type"]
    if kind == "extra_forbidden":
        return f"{where}: unknown name; the allowed names here are " + (
            _allowed_names(loc, names)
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
        return _expected_section(where, loc, names)
    if kind == "int_type":
        return f"{where}: must be a whole number, for example 1"
    if kind == "greater_than_equal":
        return f"{where}: must be 1 or more"
    if kind == "too_short":
        return f"{where}: must hold at least one value"
    if kind == "list_type":
        return f"{where}: must be a list in square brackets, for example [a, b]"
    return f"{where}: {error['msg']}"


def _expected_section(
    where: str, loc: tuple[object, ...], names: tuple[str, ...]
) -> str:
    """Say how a name that needs settings under it is written."""
    if not loc:
        return (
            f"the file: must hold the names {', '.join(names[:-1])} and "
            f"{names[-1]}, each followed by a colon"
        )
    if loc[0] in (*KEYWORD_LISTS, _END_OF_FILE_KEYWORDS, _OLD_END_OF_FILE_KEYWORDS):
        return (
            f"{where}: must have case_sensitive and keywords under it, for "
            f"example {where}: {{case_sensitive: true, keywords: [a, b]}}"
        )
    if loc == ("static_rules",):
        return (
            f"{where}: must have the static rules under it, for example "
            f"{where}: {{missing_log_level: {{critical: true}}}}"
        )
    if loc[:2] == ("static_rules", "long_log_entry"):
        return f"{where}: write it as {{critical: true, max_lines: 200}}"
    if loc[0] == "static_rules":
        return f"{where}: write it as {{critical: true}} or {{critical: false}}"
    if loc[0] == "timestamp":
        return f"{where}: must have word under it, for example {where}: {{word: 1}}"
    if loc[0] == _ENTRY_START:
        return (
            f"{where}: must have pattern under it, for example "
            f"{where}: {{pattern: '\\d{{4}}-\\d\\d-\\d\\dT'}}"
        )
    return (
        f"{where}: must have after and brackets under it, for example "
        f'{where}: {{after: ": ", brackets: "[]"}}'
    )


def _allowed_names(loc: tuple[object, ...], names: tuple[str, ...]) -> str:
    """Name what may stand at the level of the last part of ``loc``."""
    if len(loc) <= 1:
        return ", ".join(names)
    if loc[0] in (*KEYWORD_LISTS, _END_OF_FILE_KEYWORDS, _OLD_END_OF_FILE_KEYWORDS):
        return "case_sensitive, match_part_of_words, keywords"
    if loc[0] == "static_rules":
        if len(loc) == 2:
            return ", ".join(STATIC_RULES)
        return "critical, max_lines" if loc[1] == "long_log_entry" else "critical"
    if loc[0] == "timestamp":
        return "word"
    if loc[0] == _ENTRY_START:
        return "pattern"
    return "after, brackets"
