"""Telling whether a log file lacks its end.

A log file covers a single day. It ends either with the log request that
fetched the logs, or at the end of the day:

- with the log request when a log line that the ``end_of_file_keywords``
  list in log_format.yaml matches has a timestamp at most 60 seconds before
  the last timestamp of the file;
- at the end of the day when the last timestamp of the file has the time
  of day 23:55:00 UTC or later.

A log file that ends neither way is found by the static rule
``missing_end_of_file``, on its last log line. A log file without any
readable timestamp is not checked; its log lines are found by
``invalid_timestamp``. Each log file is checked on its own.
"""

from datetime import datetime, time, timedelta

LOG_REQUEST_WINDOW = timedelta(seconds=60)
END_OF_DAY = time(23, 55)
MISSING = f"no log request and before {END_OF_DAY:%H:%M}"


class EndOfFile:
    """Follows the timestamps of one log file to tell whether it lacks its end."""

    def __init__(self) -> None:
        """Start before the first log line of a log file."""
        self._last: datetime | None = None
        self._log_request: datetime | None = None

    def see(self, moment: datetime | None, *, log_request: bool) -> None:
        """Take note of one log line, in the order of the file.

        Args:
            moment: The timestamp of the log line, or None when it cannot be
                read.
            log_request: True when the ``end_of_file_keywords`` list matches
                the log entry.
        """
        if moment is None:
            return
        self._last = moment
        if log_request:
            self._log_request = moment

    def lacks_end(self) -> bool:
        """Tell whether the log file seen so far lacks its end.

        Returns:
            True when the log file has a readable timestamp but neither ends
            with the log request nor reaches the end of the day.
        """
        last = self._last
        if last is None:
            return False
        request = self._log_request
        if request is not None and last - request <= LOG_REQUEST_WINDOW:
            return False
        return last.time() < END_OF_DAY
