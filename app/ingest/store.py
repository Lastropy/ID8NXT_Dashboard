"""Where usage data comes from.

The API only knows UsageStore, so a DB-backed store can swap in here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from ..models import Note, Row
from .cleaning import DATA_FILE, load_clean


class UsageStore(Protocol):
    """What the API needs from a data source."""

    def rows(self) -> list[Row]:
        """Cleaned daily rows."""

    def notes(self) -> list[Note]:
        """Every fix made to the raw data."""


class JsonFileStore:
    """A store backed by the JSON file, cleaned once at startup."""

    def __init__(self, path: Path = DATA_FILE):
        self._data = load_clean(path)  # cleaned once; the file is small and static

    def rows(self) -> list[Row]:
        """Cleaned daily rows."""
        return self._data.rows

    def notes(self) -> list[Note]:
        """Every fix made to the raw data."""
        return self._data.notes
