"""Settings persisted next to the dictionary (``data/settings.json``)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

FILE = "settings.json"


@dataclass
class Settings:
    voice_id: str = ""
    speed: float = 1.0
    device: str = "auto"
    model_mode: str = "v3turbo"
    precision: str = "fp32"
    port: int = 8001
    dictionary_enabled: bool = True

    def public(self) -> dict[str, Any]:
        return asdict(self)


class SettingsStore:
    def __init__(self, data_dir: Path | str):
        self.path = Path(data_dir) / FILE
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.settings = self._load()

    def _load(self) -> Settings:
        if not self.path.exists():
            return Settings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return Settings()
        known = {field: raw[field] for field in Settings.__dataclass_fields__ if field in raw}
        try:
            return Settings(**known)
        except TypeError:
            return Settings()

    def save(self) -> None:
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.settings.public(), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def patch(self, changes: dict[str, Any]) -> Settings:
        for key, value in changes.items():
            if value is None or key not in Settings.__dataclass_fields__:
                continue
            current = getattr(self.settings, key)
            if isinstance(current, bool):
                setattr(self.settings, key, bool(value))
            elif isinstance(current, int) and not isinstance(current, bool):
                setattr(self.settings, key, int(value))
            elif isinstance(current, float):
                setattr(self.settings, key, float(value))
            else:
                setattr(self.settings, key, str(value))
        self.settings.speed = min(1.5, max(0.5, self.settings.speed))
        self.save()
        return self.settings
