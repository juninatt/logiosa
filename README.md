# Logiosa

> It's Log-i-**O**-sa, not Log-i-o-**SA**.

A command-line tool that lifts the important lines out of noisy logs.

> **Status:** early development. Only `lo --version` works so far. The
> design decisions are in [DECISIONS.md](DECISIONS.md).

## Planned first

- **Log levels.** Every log line's own log level is recognised: a value
  from the `accepted_log_levels` list, such as ERROR, WARN, INFO or DEBUG,
  in square brackets after the first `: `. The `show_log_levels` list picks
  which of them to show.
- **Keyword lists** in `filtering_rules.yaml`. Each matches whole words
  with the same letter case, unless you turn that off for the list:
  - `must_show`: matching log lines are always shown;
  - `show`: matching log lines are shown unless `ignore` also matches
    them;
  - `ignore`: matching log lines are hidden, but never a critical finding
    or a static finding.
- **Nothing important is hidden.** Static rules built into the tool are
  always applied, and every run writes a summary of them to
  `static_rules.yaml`. They find log lines with a missing or an invalid log
  level, log lines with an embedded log level, interrupted log lines, and input that could not
  be read to the end. A `critical` flag per rule decides whether these are
  presented as critical findings or static findings; both are always
  shown. If a
  filter list or flag would have hidden a critical finding or a static
  finding, the report says which. Every shown log line says which lists
  and rules matched it.

## Installation

Requires Python 3.11 or later. Windows is supported.

With [uv](https://docs.astral.sh/uv/):

```
uv tool install git+https://github.com/juninatt/logiosa
```

With pip:

```
pip install git+https://github.com/juninatt/logiosa
```

Both install the command `logiosa` and its short alias `lo`.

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

Keep real logs and real filter lists outside version control: `samples/real/`
and `private/` are ignored for that purpose.

## Licence

[MIT](LICENSE)
