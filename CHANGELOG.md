# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Project skeleton with the `logiosa` command, its short alias `wl`, and a
  `--version` option.
- Leak guard pre-commit hooks that block secrets, log files and private
  patterns in files and commit messages.
- Continuous integration on Windows with ruff, mypy and pytest.
- Built-in example config with an invented log format and invented modules,
  so the tool can be tried and tested without real logs.
- Streamed reading of log files, directories and glob patterns, tolerant of
  Windows line endings and invalid UTF-8.
- Gzip-compressed log files are read directly, recognised by their content.
  A damaged or incomplete gzip file is read as far as possible and reported.
- Zip archives are read file by file without unpacking them to disk; damaged,
  incomplete or encrypted files inside are reported and the rest is read.
- Log lines can be piped in on standard input; they are buffered in a private
  temporary file that is deleted afterwards.
- Files with byte-identical content are read once; the copies are reported.

### Changed

- Renamed the project from `wingardium-logiosa` to `logiosa`: the package,
  the import package and the repository. The `wingardium-logiosa` command is
  gone; use `logiosa` or `wl`.

### Fixed

- Raise the minimum versions of `typer` (0.13) and `pyyaml` (6.0.1): the
  previous minimums failed with current `click` and on Python 3.12.
