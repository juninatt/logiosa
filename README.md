# Logiosa

> It's Log-i-**O**-sa, not Log-i-o-**SA**.

A command-line tool that lifts the important lines out of noisy logs.

> **Status:** early development. Only `wl --version` works so far. The
> requirements are in [docs/requirements](docs/requirements/README.md) and
> the design decisions in [DECISIONS.md](DECISIONS.md).

## Planned first

- **Log levels.** Every log line's log level is recognised, from a list of
  log level values in your config, and you can filter on one log level or
  a combination.
- **Three keyword lists** in your config:
  - *critical finding*: matching log lines are always shown;
  - *finding*: matching log lines are shown unless the ignore list also
    matches them;
  - *ignore*: matching log lines are hidden, but never a critical finding.
- **Nothing important is hidden.** Critical findings are always shown,
  whatever your config, filters or flags: the log lines your critical
  finding list matches, log lines without a log level, and input that could
  not be read to the end. If a setting or flag would have hidden one, the
  report says which.

## Installation

Requires Python 3.11 or later. Windows is supported in v0.x; Linux and macOS
follow in v1.0.0.

With [uv](https://docs.astral.sh/uv/):

```
uv tool install git+https://github.com/juninatt/logiosa
```

With pip:

```
pip install git+https://github.com/juninatt/logiosa
```

Both install the command `logiosa` and its short alias `wl`.

## Development

```
git clone https://github.com/juninatt/logiosa
cd logiosa
uv sync
uv run pre-commit install
```

Checks (the same as CI):

```
uv run ruff check
uv run ruff format --check
uv run mypy
uv run python -m pytest --cov
```

The pre-commit hooks run a leak guard on every commit. To add patterns of
your own that must never be committed, put one regular expression per line in
an untracked `.leakguard.local` file at the repository root.

Keep real logs and real configuration outside version control: `samples/real/`
and `private/` are ignored for that purpose.

## Licence

[MIT](LICENSE)
