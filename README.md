# logiosa

A command-line tool that lifts the important lines out of noisy, structured
logs. It filters away the noise and detects known fault patterns, attributing
each finding to the component that caused it.

The name is a pun on a well-known levitation charm: it lifts the important
lines above the noise.

> **Status:** early development. Only `wl --version` works so far. The
> planned behaviour is described in [CLAUDE.md](CLAUDE.md) and the design
> decisions in [DECISIONS.md](DECISIONS.md).

## Highlights (planned)

- **Your format, your components.** The log format, the components and the
  fault patterns are all described in a YAML config. No code changes are
  needed for a new system.
- **Strict about structure.** If a log does not match the configured format,
  nothing is analysed and you get a precise report of what deviates and where
  to fix the config.
- **Short commands.** One search per run, with one-letter flags.
- **A safety net.** Suspicious events that your filter hides are still listed
  in a separate section.
- **Colour everywhere**, in the terminal and in saved HTML reports.

```
wl -t 11:50-12:20            # a time window, noise removed
wl -m frontend -l warn       # one component, WARN and above
wl -g "timeout|retry"        # lines matching a pattern
wl findings                  # everything that looks wrong
```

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
