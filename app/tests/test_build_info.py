"""Build-stamp parsing tests (no model, no network)."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app import __version__  # noqa: E402
from app.build_info import build_stamp, short_stamp  # noqa: E402


def _stamp_file(content: str, encoding: str = "utf-8") -> Path:
    path = Path(tempfile.mkdtemp(prefix="riu-stamp-")) / "VERSION.txt"
    path.write_text(content, encoding=encoding)
    return path


def test_parses_version_commit_built() -> None:
    path = _stamp_file("1.2.3\ncommit: abc1234\nbuilt:  2026-11-26T10:00:00Z\n")
    info = build_stamp(path)
    assert info["version"] == "1.2.3"
    assert info["commit"] == "abc1234"
    assert info["built"] == "2026-11-26T10:00:00Z"


def test_strips_bom() -> None:
    # Windows PowerShell 5.1 "Set-Content -Encoding UTF8" writes a BOM.
    path = _stamp_file("1.2.3\ncommit: abc1234\n", encoding="utf-8-sig")
    info = build_stamp(path)
    assert info["version"] == "1.2.3", f"BOM leaked: {info['version']!r}"


def test_version_only() -> None:
    info = build_stamp(_stamp_file("1.2.3\n"))
    assert info["version"] == "1.2.3"
    assert info["commit"] is None


def test_missing_file_degrades_to_package_version() -> None:
    info = build_stamp(Path(tempfile.mkdtemp(prefix="riu-stamp-")) / "nope.txt")
    assert info["version"] == __version__
    assert info["commit"] is None


def test_empty_file_degrades() -> None:
    info = build_stamp(_stamp_file(""))
    assert info["version"] == __version__


def test_unknown_commit_placeholder_is_kept_but_short_stamp_handles_it() -> None:
    info = build_stamp(_stamp_file("1.0.0\ncommit: (unknown)\n"))
    assert info["version"] == "1.0.0"
    assert "1.0.0" in short_stamp(info)


def test_short_stamp() -> None:
    assert short_stamp({"version": "1.0.0", "commit": "abc1234"}) == "1.0.0 · abc1234"
    assert short_stamp({"version": "1.0.0", "commit": None}) == "1.0.0"


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as error:
                failures += 1
                print(f"FAIL {name}: {error}")
    raise SystemExit(1 if failures else 0)
