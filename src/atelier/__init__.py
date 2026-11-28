"""Atelier de confection : système multi-agent."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("atelier")
except PackageNotFoundError:  # code lu depuis les sources, paquet non installé
    __version__ = "0+unknown"
