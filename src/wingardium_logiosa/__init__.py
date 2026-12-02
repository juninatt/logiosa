"""wingardium-logiosa: lift the important log lines above the noise."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("wingardium-logiosa")
except PackageNotFoundError:  # pragma: no cover - uninstalled source tree
    __version__ = "0.0.0"

__all__ = ["__version__"]
