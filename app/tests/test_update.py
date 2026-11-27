"""Update check + staging, with no network and no real install.

Run:  python app/tests/test_update.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app import updater  # noqa: E402
from app.updater import (  # noqa: E402
    UpdateService,
    asset_name,
    checksum_for,
    parse_version,
    version_from_tag,
)


class FakeReleaseService(UpdateService):
    """Answers /releases/latest from memory so the tests never touch GitHub."""

    def __init__(self, root: Path, data_dir: Path, release: dict, suffix: str = "win-x64"):
        super().__init__(root=root, data_dir=data_dir)
        self.release = release
        self._suffix = suffix

    def _fetch_release(self) -> dict:
        return self.release

    def current_version(self) -> str:
        return "1.1.0"


def make_service(release: dict, suffix: str = "win-x64") -> FakeReleaseService:
    root = Path(tempfile.mkdtemp(prefix="riu-update-root-"))
    data = root / "data"
    data.mkdir(parents=True, exist_ok=True)
    service = FakeReleaseService(root, data, release, suffix=suffix)
    return service


def release_for(version: str, suffix: str = "win-x64", notes: str = "notes", checksums: bool = True) -> dict:
    name = asset_name(version, suffix)
    assets = [
        {"name": name, "browser_download_url": f"https://example.test/{name}", "size": 1234},
    ]
    if checksums:
        assets.append(
            {"name": "SHA256SUMS.txt", "browser_download_url": "https://example.test/SHA256SUMS.txt", "size": 90}
        )
    return {
        "tag_name": f"voice-engine-v{version}",
        "body": notes,
        "published_at": "2026-11-27T00:00:00Z",
        "html_url": f"https://example.test/releases/v{version}",
        "assets": assets,
    }


def test_parse_and_tag_versions() -> None:
    assert parse_version("1.2.10") == (1, 2, 10)
    assert parse_version("v2.0.0") == (2, 0, 0)
    assert parse_version("") == (0, 0, 0)
    # 1.2.10 must beat 1.2.9 — the reason we do not compare strings.
    assert parse_version("1.2.10") > parse_version("1.2.9")

    assert version_from_tag("voice-engine-v1.1.0") == "1.1.0"
    assert version_from_tag("v1.0.3") == "1.0.3"
    assert version_from_tag(None, fallback="9.9.9") == "9.9.9"

    assert asset_name("1.1.0", "macos-arm64") == "Riu-Voice-Engine-v1.1.0-macos-arm64.zip"


def test_checksum_parsing() -> None:
    text = (
        "b5353ddf8fbfb27515734106386795693b092ece711b6f6189b2c5e2af069f88  Riu-Voice-Engine-v1.1.0-win-x64.zip\n"
        "32ed17f29cad3402984167b35874cf8bf42054adebd564d17b4607f1c3454423 *Riu-Voice-Engine-v1.1.0-linux-x64.zip\n"
        "not-a-hash  Riu-Voice-Engine-v1.1.0-macos-arm64.zip\n"
    )
    assert checksum_for(text, "Riu-Voice-Engine-v1.1.0-win-x64.zip").startswith("b5353ddf")
    # The star form (sha256sum -b) and a bad digest line must not confuse it.
    assert checksum_for(text, "Riu-Voice-Engine-v1.1.0-linux-x64.zip").startswith("32ed17f2")
    assert checksum_for(text, "Riu-Voice-Engine-v1.1.0-macos-arm64.zip") is None
    assert checksum_for(text, "Riu-Voice-Engine-v9.9.9-win-x64.zip") is None


def test_check_reports_newer_release() -> None:
    service = make_service(release_for("1.2.0"))
    info = service.check(force=True)
    assert info["error"] is None
    assert info["current"] == "1.1.0"
    assert info["latest"] == "1.2.0"
    assert info["hasUpdate"] is True
    assert info["asset"]["name"] == "Riu-Voice-Engine-v1.2.0-win-x64.zip"
    assert info["integrity"] == "sha256"
    # The installer must know where SHA256SUMS.txt lives.
    assert info["sums"]["url"].endswith("SHA256SUMS.txt")


def test_check_ignores_same_or_older_release() -> None:
    for version in ("1.1.0", "1.0.0"):
        info = make_service(release_for(version)).check(force=True)
        assert info["hasUpdate"] is False, version


def test_check_without_asset_for_this_platform() -> None:
    # Release only ships Linux, we are on win-x64: no update offered, and
    # installing must decline instead of crashing.
    service = make_service(release_for("1.2.0", suffix="linux-x64"))
    info = service.check(force=True)
    assert info["latest"] == "1.2.0"
    assert info["asset"] is None
    result = service.begin_install()
    assert result["started"] is False
    assert "chưa có gói" in result["message"]


def test_check_survives_network_failure() -> None:
    service = make_service(release_for("1.2.0"))

    def boom() -> dict:
        raise OSError("no network")

    service._fetch_release = boom  # type: ignore[method-assign]
    info = service.check(force=True)
    assert info["hasUpdate"] is False
    assert "Không kiểm tra được" in info["error"]


def test_status_roundtrip_and_clear() -> None:
    service = make_service(release_for("1.2.0"))
    assert service.read_status()["state"] == "idle"

    service.write_status("downloading", "Đang tải…", version="1.2.0", percent=42)
    status = service.read_status()
    assert status["state"] == "downloading"
    assert status["percent"] == 42
    assert status["version"] == "1.2.0"
    # Status must stay valid JSON on disk (the page reads it after a restart).
    json.loads(service.status_file.read_text(encoding="utf-8"))

    service.clear_status()
    assert service.read_status()["state"] == "idle"


def test_extract_rejects_path_traversal() -> None:
    service = make_service(release_for("1.2.0"))
    bundle = service.updates_dir / "evil.zip"
    service.updates_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(bundle, "w") as archive:
        archive.writestr("../outside.txt", "x")
    try:
        service._extract(bundle, "1.2.0")
    except ValueError as error:
        assert "không hợp lệ" in str(error)
    else:
        raise AssertionError("path traversal was accepted")


def test_extract_unwraps_single_folder_and_requires_layout() -> None:
    service = make_service(release_for("1.2.0"))
    service.updates_dir.mkdir(parents=True, exist_ok=True)

    wrapped = service.updates_dir / "wrapped.zip"
    with zipfile.ZipFile(wrapped, "w") as archive:
        archive.writestr("Riu-Voice-Engine/app/api.py", "")
        archive.writestr("Riu-Voice-Engine/scripts/update.ps1", "")
        archive.writestr("Riu-Voice-Engine/VERSION.txt", "1.2.0\n")
    content = service._extract(wrapped, "1.2.0")
    assert (content / "app" / "api.py").exists()

    incomplete = service.updates_dir / "incomplete.zip"
    with zipfile.ZipFile(incomplete, "w") as archive:
        archive.writestr("app/api.py", "")
    try:
        service._extract(incomplete, "1.2.0")
    except ValueError as error:
        assert "thiếu" in str(error)
    else:
        raise AssertionError("an incomplete release was accepted")


def test_install_declines_when_up_to_date() -> None:
    result = make_service(release_for("1.1.0")).begin_install()
    assert result["started"] is False
    assert "mới nhất" in result["message"]


def test_update_disabled_by_env() -> None:
    service = make_service(release_for("9.9.9"))
    previous = updater.os.environ.get("RIU_UPDATE")
    updater.os.environ["RIU_UPDATE"] = "0"
    try:
        info = service.check(force=True)
        assert info["hasUpdate"] is False
        assert "đang tắt" in info["error"]
    finally:
        if previous is None:
            updater.os.environ.pop("RIU_UPDATE", None)
        else:
            updater.os.environ["RIU_UPDATE"] = previous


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
