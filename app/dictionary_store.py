"""Persistent pronunciation dictionary (``data-dictionary.json``).

Two layers are merged when synthesising:

1. The **user** layer — edited through the Settings UI, stored on this machine.
2. The **builtin** layer — shipped with the app (abbreviations, numbers, dates).

The user layer wins on conflicts (same ``term``). Every write bumps
``revision``; the web app folds that revision into its TTS cache key so an
edited entry actually changes the rendered audio.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Literal

from .models import DictionaryEntry, DictionaryEntryInput

Mode = Literal["replace", "phoneme"]
USER_FILE = "dictionary.json"
BUILTIN_FILE = Path(__file__).resolve().parent / "data" / "builtin_dictionary.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class _Entry:
    id: str
    term: str
    replacement: str
    mode: Mode = "replace"
    case_sensitive: bool = False
    enabled: bool = True
    note: str = ""
    updated_at: str = field(default_factory=_now)

    def to_model(self) -> DictionaryEntry:
        return DictionaryEntry(
            id=self.id,
            term=self.term,
            replacement=self.replacement,
            mode=self.mode,
            case_sensitive=self.case_sensitive,
            enabled=self.enabled,
            note=self.note,
            updated_at=self.updated_at,
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "term": self.term,
            "replacement": self.replacement,
            "mode": self.mode,
            "case_sensitive": self.case_sensitive,
            "enabled": self.enabled,
            "note": self.note,
            "updated_at": self.updated_at,
        }

    @staticmethod
    def from_json(raw: dict[str, Any]) -> "_Entry":
        mode = raw.get("mode") if raw.get("mode") in ("replace", "phoneme") else "replace"
        return _Entry(
            id=str(raw.get("id") or _new_id()),
            term=str(raw.get("term") or "").strip(),
            replacement=str(raw.get("replacement") or "").strip(),
            mode=mode,  # type: ignore[arg-type]
            case_sensitive=bool(raw.get("case_sensitive", False)),
            enabled=bool(raw.get("enabled", True)),
            note=str(raw.get("note") or ""),
            updated_at=str(raw.get("updated_at") or _now()),
        )


class DictionaryStore:
    """CRUD + import/export for the user pronunciation dictionary."""

    def __init__(self, data_dir: Path | str):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / USER_FILE
        self.revision = 0
        self.updated_at: str | None = None
        self._entries: list[_Entry] = []
        self._builtin: list[_Entry] = []
        self._load()

    # ------------------------------------------------------------------ loading

    def _load(self) -> None:
        self._builtin = _load_builtin()
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # A hand-edited broken file must never stop the engine: fall back to
            # an empty user layer and keep the builtin dictionary working.
            self._entries = []
            return
        if isinstance(raw, dict):
            self.revision = int(raw.get("revision") or 0)
            self.updated_at = raw.get("updated_at")
            entries = raw.get("entries") or []
        elif isinstance(raw, list):
            entries = raw
        else:
            entries = []
        self._entries = [
            entry
            for entry in (_Entry.from_json(item) for item in entries if isinstance(item, dict))
            if entry.term and entry.replacement
        ]

    def _persist(self) -> None:
        self.revision += 1
        self.updated_at = _now()
        payload = {
            "revision": self.revision,
            "updated_at": self.updated_at,
            "entries": [entry.to_json() for entry in self._entries],
        }
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    # ----------------------------------------------------------------- reading

    def document(self) -> dict[str, Any]:
        return {
            "revision": self.revision,
            "updated_at": self.updated_at,
            "entries": [entry.to_model() for entry in self._entries],
        }

    def builtin_count(self) -> int:
        return len(self._builtin)

    def active_entries(self) -> list[_Entry]:
        """User entries first (they win), then builtin fallbacks; enabled only."""
        seen: set[str] = set()
        merged: list[_Entry] = []
        for entry in [*self._entries, *self._builtin]:
            if not entry.enabled:
                continue
            key = entry.term if entry.case_sensitive else entry.term.casefold()
            if key in seen:
                continue
            seen.add(key)
            merged.append(entry)
        # Longest term first so "TP.HCM" wins over "TP", and ties stay stable.
        merged.sort(key=lambda e: (-len(e.term), not e.case_sensitive))
        return merged

    def hit_sources(self) -> dict[str, str]:
        return {
            entry.term if entry.case_sensitive else entry.term.casefold(): "user"
            for entry in self._entries
        }

    # ----------------------------------------------------------------- writing

    def add(self, payload: DictionaryEntryInput) -> DictionaryEntry:
        entry = _Entry(
            id=_new_id(),
            term=payload.term.strip(),
            replacement=payload.replacement.strip(),
            mode=payload.mode,
            case_sensitive=payload.case_sensitive,
            enabled=payload.enabled,
            note=payload.note or "",
        )
        self._entries = [e for e in self._entries if e.id != entry.id]
        self._entries.append(entry)
        self._persist()
        return entry.to_model()

    def update(self, entry_id: str, payload: DictionaryEntryInput) -> DictionaryEntry | None:
        for entry in self._entries:
            if entry.id != entry_id:
                continue
            entry.term = payload.term.strip()
            entry.replacement = payload.replacement.strip()
            entry.mode = payload.mode
            entry.case_sensitive = payload.case_sensitive
            entry.enabled = payload.enabled
            entry.note = payload.note or ""
            entry.updated_at = _now()
            self._persist()
            return entry.to_model()
        return None

    def set_enabled(self, entry_id: str, enabled: bool) -> DictionaryEntry | None:
        for entry in self._entries:
            if entry.id != entry_id:
                continue
            entry.enabled = enabled
            entry.updated_at = _now()
            self._persist()
            return entry.to_model()
        return None

    def delete(self, entry_id: str) -> bool:
        before = len(self._entries)
        self._entries = [entry for entry in self._entries if entry.id != entry_id]
        if len(self._entries) == before:
            return False
        self._persist()
        return True

    def reset(self) -> None:
        self._entries = []
        self._persist()

    # ------------------------------------------------------------ import/export

    def import_text(self, text: str, fmt: str | None = None) -> dict[str, Any]:
        added = 0
        skipped = 0
        errors: list[str] = []
        for index, payload in enumerate(_parse_import(text, fmt), start=1):
            if not payload.term or not payload.replacement:
                skipped += 1
                errors.append(f"Dòng {index}: thiếu từ hoặc cách đọc")
                continue
            if self._find_user(payload.term, payload.case_sensitive) is not None:
                skipped += 1
                errors.append(f"Dòng {index}: '{payload.term}' đã có")
                continue
            self._entries.append(
                _Entry(
                    id=_new_id(),
                    term=payload.term,
                    replacement=payload.replacement,
                    mode=payload.mode,
                    case_sensitive=payload.case_sensitive,
                    enabled=payload.enabled,
                    note=payload.note or "",
                )
            )
            added += 1
        if added:
            self._persist()
        return {"added": added, "skipped": skipped, "errors": errors}

    def _find_user(self, term: str, case_sensitive: bool) -> _Entry | None:
        needle = term if case_sensitive else term.casefold()
        for entry in self._entries:
            hay = entry.term if case_sensitive else entry.term.casefold()
            if hay == needle:
                return entry
        return None

    def export_csv(self) -> str:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\r\n")
        writer.writerow(["term", "cach_doc", "kieu", "hoa_thuong", "bat", "ghi_chu"])
        for entry in self._entries:
            writer.writerow(
                [
                    entry.term,
                    entry.replacement,
                    entry.mode,
                    "1" if entry.case_sensitive else "0",
                    "1" if entry.enabled else "0",
                    entry.note,
                ]
            )
        # UTF-8 BOM so Excel opens Vietnamese diacritics correctly.
        return "\ufeff" + buffer.getvalue()


def _load_builtin() -> list[_Entry]:
    if not BUILTIN_FILE.exists():
        return []
    try:
        raw = json.loads(BUILTIN_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items: Iterable[Any] = raw.get("entries", []) if isinstance(raw, dict) else raw
    entries: list[_Entry] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        entry = _Entry.from_json({**item, "id": item.get("id") or f"b-{_new_id()}"})
        if entry.term and entry.replacement:
            entries.append(entry)
    return entries


_TXT_LINE = re.compile(r"^\s*(.+?)\s*(?:=>|=|\t)\s*(.+?)\s*$")


def _parse_import(text: str, fmt: str | None) -> list[DictionaryEntryInput]:
    body = text.lstrip("\ufeff").strip()
    if not body:
        return []

    if fmt is None:
        if body[:1] in "[{":
            fmt = "json"
        elif "\t" in body or body.lower().startswith("term,") or "," in body.splitlines()[0]:
            fmt = "csv"
        else:
            fmt = "txt"

    if fmt == "json":
        try:
            raw = json.loads(body)
        except ValueError:
            return []
        items = raw.get("entries", []) if isinstance(raw, dict) else raw
        out: list[DictionaryEntryInput] = []
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            out.append(
                DictionaryEntryInput(
                    term=str(item.get("term") or "").strip(),
                    replacement=str(item.get("replacement") or item.get("read") or "").strip(),
                    mode="phoneme" if item.get("mode") == "phoneme" else "replace",
                    case_sensitive=bool(item.get("case_sensitive", False)),
                    enabled=bool(item.get("enabled", True)),
                    note=str(item.get("note") or ""),
                )
            )
        return out

    if fmt == "csv":
        out = []
        reader = csv.reader(io.StringIO(body))
        for row in reader:
            if not row:
                continue
            cells = [cell.strip() for cell in row]
            if cells[0].lower() in {"term", "từ", "tu"}:
                continue
            if len(cells) < 2:
                continue
            out.append(
                DictionaryEntryInput(
                    term=cells[0],
                    replacement=cells[1],
                    mode="phoneme" if len(cells) > 2 and cells[2].lower() == "phoneme" else "replace",
                    case_sensitive=len(cells) > 3 and cells[3] in {"1", "true", "yes", "có", "co"},
                    enabled=not (len(cells) > 4 and cells[4] in {"0", "false", "no", "không", "khong"}),
                    note=cells[5] if len(cells) > 5 else "",
                )
            )
        return out

    out = []
    for line in body.splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        match = _TXT_LINE.match(line)
        if not match:
            continue
        out.append(DictionaryEntryInput(term=match.group(1), replacement=match.group(2)))
    return out
