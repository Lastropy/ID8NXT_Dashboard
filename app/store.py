"""Where usage data comes from. The API only knows UsageStore, so a DB-backed store can swap in here."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from .data import DATA_FILE, Note, Row, load_clean


class UsageStore(Protocol):
    def rows(self) -> list[Row]: ...

    def notes(self) -> list[Note]: ...


class JsonFileStore:
    def __init__(self, path: Path = DATA_FILE):
        self._data = load_clean(path)  # cleaned once; the file is small and static

    def rows(self) -> list[Row]:
        return self._data.rows

    def notes(self) -> list[Note]:
        return self._data.notes
