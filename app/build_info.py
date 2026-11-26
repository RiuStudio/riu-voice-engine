"""Build stamp written into the portable zip (``<root>/VERSION.txt``).

Format (one ``key: value`` per line after the version):

    1.0.0
    commit: abc1234
    built:  2026-11-26T10:00:00Z

Missing file or keys degrade to the package version — the engine must never
refuse to start because a build stamp is absent.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import __version__

STAMP_FILE = Path(__file__).resolve().parent.parent / "VERSION.txt"


def build_stamp(path: Path | None = None) -> dict[str, Any]:
    target = path or STAMP_FILE
    info: dict[str, Any] = {"version": __version__, "commit": None, "built": None}
    try:
        # utf-8-sig strips a BOM someone may have written by hand (Set-Content
        # -Encoding UTF8 adds one on Windows PowerShell 5.1).
        text = target.read_text(encoding="utf-8-sig")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
    except OSError:
        return info
    if not lines:
        return info
    info["version"] = lines[0]
    for line in lines[1:]:
        key, _, value = line.partition(":")
        key = key.strip().lower()
        if key in {"commit", "built"} and value.strip():
            info[key] = value.strip()
    return info


def short_stamp(info: dict[str, Any] | None = None) -> str:
    """``1.0.0 · abc1234`` (or just the version when there is no commit)."""
    data = info or build_stamp()
    commit = data.get("commit")
    return f"{data.get('version')} · {commit}" if commit else str(data.get("version"))
