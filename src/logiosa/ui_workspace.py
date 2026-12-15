"""The log files dropped onto the page of ``lo ui``, and their analysis.

The browser sends each file's content; it is kept in a temporary folder
that is removed when the server stops, so the copies never outlive it. Every
analysis reads filtering_rules.yaml and log_format.yaml again and runs the
same code as ``lo scan`` over every file, in the time period set on the
page, in a thread of its own. The
previous report stays until the new one is ready. When the files change
while an analysis runs, one more analysis follows it.
"""

import re
import shutil
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from logiosa.html_report import ReportHeader, render_html
from logiosa.period import PeriodError, TimePeriod, time_period
from logiosa.report import summary
from logiosa.rules import (
    LOG_FORMAT_FILE,
    LoadedRules,
    RulesError,
    load_filtering_rules,
)
from logiosa.rules_form import (
    fingerprint,
    form_from_json,
    form_mistakes,
    form_to_json,
    less_critical,
    read_form,
    write_form,
)
from logiosa.scan import scan_files
from logiosa.static_rules import write_static_rules_or_warn

_CHUNK = 1 << 20
# Where the Rules section can stand on the page; the first is where it starts.
RULES_POSITIONS = ("top", "left", "right", "bottom")
# The width of the Rules column along a side, in per cent of the page.
RULES_WIDTH = 40
RULES_WIDTH_LIMITS = (20, 70)
_SEPARATORS = re.compile(r"[\\/]+")
_UNSAFE = re.compile(r'[\x00-\x1f:*?"<>|]')
_CHANGED = (
    "filtering_rules.yaml has changed since the page read it; load the rules "
    "again, which drops the changes not saved"
)


class Readable(Protocol):
    """Anything a dropped file's content can be read from."""

    def read(self, size: int = -1, /) -> bytes:
        """Read at most ``size`` bytes."""
        ...


class FileNameError(ValueError):
    """Raised when a dropped file has a name that cannot be kept."""


@dataclass(frozen=True, slots=True)
class DroppedFile:
    """One log file dropped onto the page.

    Attributes:
        id: The number the page uses for the file.
        name: The name shown, with the folders it was dropped in, such as
            ``logs/a.log.gz``.
        size: The size in bytes.
        path: The copy in the temporary folder.
    """

    id: int
    name: str
    size: int
    path: Path


@dataclass(slots=True)
class _Outcome:
    """What one analysis found, for the page."""

    report: str | None = None
    warnings: list[str] = field(default_factory=list)
    incomplete: list[str] = field(default_factory=list)
    summary: list[str] = field(default_factory=list)
    error: str | None = None
    made: datetime | None = None


class Workspace:
    """The dropped log files and the latest analysis of them.

    Every method may be called from any thread.
    """

    def __init__(self, rules_path: Path) -> None:
        """Create the temporary folder.

        Args:
            rules_path: The filtering_rules.yaml to use; log_format.yaml is
                read from the same folder.
        """
        self.rules_path = rules_path
        self.folder = Path(tempfile.mkdtemp(prefix="logiosa-"))
        self._lock = threading.Lock()
        self._files: list[DroppedFile] = []
        self._next_id = 1
        self._wanted = 0
        self._started = 0
        self._done = 0
        self._running = False
        self._lines_read = 0
        self._outcome = _Outcome()
        self._period: TimePeriod | None = None
        self._period_fields: tuple[str, str] = ("", "")
        self._period_error: str | None = None
        self._rules_position = RULES_POSITIONS[0]
        self._rules_width = RULES_WIDTH
        self._rules_folded = False

    def check_rules(self) -> tuple[LoadedRules | None, list[str], str | None]:
        """Read the rule files again, and keep their warnings for the page.

        Returns:
            The rules, or None when a rule file has a mistake; the warnings;
            and the message about the mistake, or None.
        """
        loaded, outcome = self._load_rules()
        with self._lock:
            self._outcome.warnings = outcome.warnings
            self._outcome.error = outcome.error
        return loaded, outcome.warnings, outcome.error

    def add(self, name: str, content: Readable, size: int) -> DroppedFile:
        """Keep a copy of one dropped file.

        Args:
            name: The name the browser gave, with any folders, such as
                ``logs/a.log.gz``.
            content: The file's content.
            size: How many bytes to read from ``content``.

        Returns:
            The file kept.

        Raises:
            FileNameError: If the name has nothing that can be used as a file
                name, or characters a file name cannot hold.
            OSError: If the copy cannot be written.
        """
        parts = [
            part for part in _SEPARATORS.split(name) if part not in ("", ".", "..")
        ]
        if not parts or any(_UNSAFE.search(part) for part in parts):
            raise FileNameError(f"{name!r} cannot be used as a file name")
        with self._lock:
            file_id = self._next_id
            self._next_id += 1
        path = self.folder.joinpath(str(file_id), *parts)
        path.parent.mkdir(parents=True)
        left = size
        with path.open("wb") as copy:
            while left > 0:
                chunk = content.read(min(_CHUNK, left))
                if not chunk:
                    break
                copy.write(chunk)
                left -= len(chunk)
        dropped = DroppedFile(file_id, "/".join(parts), size - left, path)
        with self._lock:
            self._files.append(dropped)
        return dropped

    def remove(self, file_id: int) -> bool:
        """Remove one dropped file and its copy.

        Args:
            file_id: The number of the file.

        Returns:
            True when the file was there.
        """
        with self._lock:
            found = [f for f in self._files if f.id == file_id]
            self._files = [f for f in self._files if f.id != file_id]
        for dropped in found:
            shutil.rmtree(self.folder / str(dropped.id), ignore_errors=True)
        return bool(found)

    def set_period(self, start: str, end: str) -> bool:
        """Set the time period from the fields From and To on the page.

        Args:
            start: What stands in From; empty for the start of the day.
            end: What stands in To; empty for the end of the day.

        Returns:
            True when the time period can be used. Otherwise the message,
            the same as ``lo scan`` gives, is kept for the page, and the
            previous time period stays.
        """
        start, end = start.strip(), end.strip()
        try:
            period = time_period(start or None, end or None)
        except PeriodError as error:
            with self._lock:
                self._period_fields = (start, end)
                self._period_error = str(error)
            return False
        with self._lock:
            self._period = period
            self._period_fields = (start, end)
            self._period_error = None
        return True

    def rules_form(self) -> dict[str, Any]:
        """Return the rules of filtering_rules.yaml as the fields show them.

        Returns:
            The values of the fields, ready to be sent as JSON.

        Raises:
            RulesError: If a rule file has a mistake.
        """
        return form_to_json(read_form(self.rules_path))

    def save_rules(self, content: object) -> dict[str, Any]:
        """Write the fields to filtering_rules.yaml and analyse again.

        Nothing is written when the file has changed on disk since the page
        read it, when a field holds a mistake, or when a change can make a
        log entry stop being a critical finding or a static finding and the
        user has not
        confirmed it.

        Args:
            content: The values of the fields, as the page sends them.

        Returns:
            ``saved`` true and the name of the copy of the file as it was.
            Otherwise ``saved`` false and one of: ``changed`` true and a
            ``message``; the ``mistakes`` by field; the changes to
            ``confirm``; or the ``message`` about a mistake in a rule file.

        Raises:
            ValueError: If the content does not have the shape of the
                fields.
        """
        form, confirmed = form_from_json(content)
        with self._lock:
            try:
                if fingerprint(self.rules_path.read_bytes()) != form.version:
                    return {"saved": False, "changed": True, "message": _CHANGED}
                current = read_form(self.rules_path)
                mistakes = form_mistakes(form, current.accepted_log_levels)
                if mistakes:
                    return {"saved": False, "mistakes": mistakes}
                changes = less_critical(current, form)
                if changes and not confirmed:
                    return {"saved": False, "confirm": changes}
                copy = write_form(self.rules_path, form)
            except (RulesError, OSError) as error:
                return {"saved": False, "message": str(error)}
        self.analyse()
        return {"saved": True, "copy": copy.name}

    @property
    def rules_layout(self) -> tuple[str, int, bool]:
        """Where the Rules section stands, the width of a side column, and the fold.

        Returns:
            ``top``, ``left``, ``right`` or ``bottom``; the width of the
            column along a side in per cent of the page; and True when the
            section is folded, which only takes effect at the top or the
            bottom.
        """
        with self._lock:
            return self._rules_position, self._rules_width, self._rules_folded

    def set_layout(
        self,
        position: str | None,
        width: int | None,
        folded: bool | None = None,
    ) -> bool:
        """Move or fold the Rules section, or the border of its column.

        The choice holds until the server stops.

        Args:
            position: ``top``, ``left``, ``right`` or ``bottom``, or None to
                keep it.
            width: The width of the column along a side, in per cent of the
                page, from 20 to 70; or None to keep it.
            folded: True to fold the section at the top or the bottom, False
                to expand it, or None to keep it.

        Returns:
            False, and nothing changed, when a value is not allowed.
        """
        low, high = RULES_WIDTH_LIMITS
        if position is not None and position not in RULES_POSITIONS:
            return False
        if width is not None and not low <= width <= high:
            return False
        with self._lock:
            if position is not None:
                self._rules_position = position
            if width is not None:
                self._rules_width = width
            if folded is not None:
                self._rules_folded = folded
        return True

    def analyse(self) -> None:
        """Analyse every dropped file, now or as soon as a running analysis ends."""
        with self._lock:
            self._wanted += 1
            if self._running:
                return
            self._running = True
        threading.Thread(target=self._work, daemon=True).start()

    def state(self) -> dict[str, object]:
        """Return what the page shows, ready to be sent as JSON.

        Returns:
            The files, whether an analysis runs, the log lines read so far,
            the number of the latest report (0 for none), the warnings, the
            incomplete input, the summary and any mistake in a rule file.
        """
        with self._lock:
            outcome = self._outcome
            return {
                "files": [
                    {"id": f.id, "name": f.name, "size": f.size} for f in self._files
                ],
                "running": self._running,
                "lines_read": self._lines_read,
                "report": self._done if outcome.report is not None else 0,
                "warnings": list(outcome.warnings),
                "incomplete": list(outcome.incomplete),
                "summary": list(outcome.summary),
                "error": outcome.error,
                "period": {
                    "from": self._period_fields[0],
                    "to": self._period_fields[1],
                    "error": self._period_error,
                },
                "rules_position": self._rules_position,
                "rules_width": self._rules_width,
                "rules_folded": self._rules_folded,
            }

    def report(self) -> str | None:
        """Return the latest report, or None when there is none."""
        with self._lock:
            return self._outcome.report

    def report_to_save(self) -> tuple[str, str] | None:
        """Return the latest report and the name to save it as, or None.

        Returns:
            The name, after the time of the analysis in UTC, such as
            ``logiosa-report-2026-12-08T0915Z.html``, and the report; or None
            while an analysis runs or when there is no report, so a saved
            report never mixes an old and a new analysis.
        """
        with self._lock:
            outcome = self._outcome
            if self._running or outcome.report is None or outcome.made is None:
                return None
            return f"logiosa-report-{outcome.made:%Y-%m-%dT%H%MZ}.html", outcome.report

    def wait(self, timeout: float = 30) -> bool:
        """Wait until no analysis runs; for tests and for stopping.

        Args:
            timeout: The longest wait, in seconds.

        Returns:
            True when no analysis runs.
        """
        stop = threading.Event()
        for _ in range(int(timeout * 20)):
            with self._lock:
                if not self._running:
                    return True
            stop.wait(0.05)
        return False

    def close(self) -> bool:
        """Remove the temporary folder with every copy.

        Returns:
            True when the folder is gone.
        """
        self.wait(10)
        shutil.rmtree(self.folder, ignore_errors=True)
        return not self.folder.exists()

    def _work(self) -> None:
        """Run analyses until the latest wish has been met."""
        while True:
            with self._lock:
                if self._started == self._wanted:
                    self._running = False
                    return
                self._started = generation = self._wanted
                files = list(self._files)
                period = self._period
                self._lines_read = 0
            try:
                outcome = self._run(files, period, self._count)
            except Exception as error:  # a fault in this tool must not stop the page
                outcome = _Outcome(error=f"the analysis failed: {error!r}")
            with self._lock:
                self._outcome = outcome
                self._done = generation

    def _count(self, lines_read: int) -> None:
        with self._lock:
            self._lines_read = lines_read

    def _run(
        self,
        files: list[DroppedFile],
        period: TimePeriod | None,
        progress: Callable[[int], None],
    ) -> _Outcome:
        """Analyse the files with the rule files as they are now."""
        loaded, outcome = self._load_rules()
        if loaded is None or not files:
            return outcome
        result = scan_files(
            [f.path for f in files],
            loaded.rules,
            period,
            names={f.path: f.name for f in files},
            progress=progress,
        )
        outcome.made = datetime.now(UTC)
        header = ReportHeader(
            made=outcome.made,
            rule_files=(self.rules_path, self.rules_path.parent / LOG_FORMAT_FILE),
        )
        outcome.report = render_html(
            result, outcome.warnings, loaded.rules.critical, header
        )
        outcome.incomplete = [
            f"{item.source}:{item.line_no}  {item.reason}" for item in result.incomplete
        ]
        outcome.summary = list(summary(result))
        return outcome

    def _load_rules(self) -> tuple[LoadedRules | None, _Outcome]:
        try:
            loaded = load_filtering_rules(self.rules_path)
        except RulesError as error:
            return None, _Outcome(error=str(error))
        warnings = [
            *loaded.warnings,
            *write_static_rules_or_warn(self.rules_path.parent, loaded.rules.critical),
        ]
        return loaded, _Outcome(warnings=warnings)
