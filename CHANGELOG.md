# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Project skeleton with the `wl`, `logiosa` and `wingardium-logiosa` commands
  and a `--version` option.
- Leak guard pre-commit hooks that block secrets, log files and private
  patterns in files and commit messages.
- Continuous integration on Windows with ruff, mypy and pytest.
