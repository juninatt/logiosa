"""Writing the summary of the static rules to static_rules.yaml.

The static rules are built into the tool. On every run the tool writes a
summary of them next to filtering_rules.yaml, so the user can see what
produces the static findings. The file
is the tool's own: changing it has no effect.
"""

from pathlib import Path

import yaml

from logiosa.rules import CriticalFlags

FILE_NAME = "static_rules.yaml"

_HEADER = """\
# Written by logiosa on every run. Changing this file has no effect.
# The static rules are built into the tool and always shown. Their
# critical flags are set under static_rules in filtering_rules.yaml.
"""

_FINDS = {
    "missing_log_level": (
        "a log entry whose first log line has no effective log level and "
        "nothing that looks like one: empty brackets, an ordinary word after "
        "the first ': ', or nothing at all; continuation lines are not checked"
    ),
    "invalid_log_level": (
        "an attempt at a log level where the effective log level belongs on "
        "the first log line of a log entry that is not an accepted value in "
        "closed brackets, such as [NOTICE], [error], INFO without brackets or "
        "[INFO not closed; continuation lines are not checked"
    ),
    "embedded_log_level": (
        "a value from accepted_log_levels as a whole word, in any letter case, "
        "anywhere in a log entry except where the effective log level belongs "
        "on its first log line"
    ),
    "invalid_timestamp": (
        "a log entry whose first log line has a timestamp that is missing or "
        "cannot be read: the word named by the timestamp rule in "
        "log_format.yaml is not an ISO 8601 timestamp with a date and a time "
        "of day; continuation lines are not checked"
    ),
    "interrupted_log_line": (
        "a log line of a log entry that was interrupted partway through: a "
        "second timestamp of the same form later on the first log line or "
        "anywhere on a continuation line, bytes that are not valid UTF-8 or "
        "NUL bytes, or a last log line of a file without a line ending"
    ),
    "missing_end_of_file": (
        "a log file that lacks its end, found on its last log entry: no log "
        "request from the end_of_file_keywords list in log_format.yaml within "
        "the last 60 seconds, and a last timestamp before 23:55 UTC"
    ),
    "long_log_entry": (
        "a log entry with more log lines than max_lines under long_log_entry "
        "in filtering_rules.yaml, 200 when it is missing; it may mean that "
        "entry_start in log_format.yaml no longer matches the log entries"
    ),
}


def write_static_rules(folder: Path, critical: CriticalFlags) -> Path:
    """Write static_rules.yaml in a folder.

    Args:
        folder: The folder that holds filtering_rules.yaml.
        critical: The ``critical`` flag of each static rule.

    Returns:
        The file written.

    Raises:
        OSError: If the file cannot be written.
    """
    rules: dict[str, dict[str, object]] = {
        name: {"finds": finds, "critical": getattr(critical, name)}
        for name, finds in _FINDS.items()
    }
    rules["incomplete_input"] = {
        "finds": "a file that cannot be read to the end",
        "shown": "always, before everything else",
    }
    body = yaml.safe_dump(
        {"static_rules": rules}, sort_keys=False, allow_unicode=True, width=76
    )
    path = folder / FILE_NAME
    path.write_text(_HEADER + body, encoding="utf-8")
    return path


def write_static_rules_or_warn(folder: Path, critical: CriticalFlags) -> list[str]:
    """Write static_rules.yaml, and return a warning if it cannot be written.

    Args:
        folder: The folder that holds filtering_rules.yaml.
        critical: The ``critical`` flag of each static rule.

    Returns:
        A warning for the report, or nothing when the file was written.
    """
    try:
        write_static_rules(folder, critical)
    except OSError as error:
        return [f"{FILE_NAME} could not be written: {error.strerror}"]
    return []
