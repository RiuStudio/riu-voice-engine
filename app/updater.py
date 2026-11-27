"""Check for a newer Riu Voice Engine release and install it over this folder.

The check runs on the server, so the settings page only talks to
``127.0.0.1`` and the browser needs no GitHub access.

Installing is deliberately two-phase. The engine cannot replace the files it is
running from (on Windows ``runtime/python.exe`` is locked), so this module only
downloads, verifies and unpacks the release; then it hands over to
``scripts/update.ps1`` / ``update.sh``, which wait for the engine to exit, copy
the new tree over the install folder, leave ``data/`` untouched and start the
engine again.

Progress is written to ``<data>/updates/status.json`` so the page can follow a
job across the restart, when the API itself is briefly unreachable.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform as platform_module
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from . import __version__
from .build_info import build_stamp

DEFAULT_REPO = "RiuStudio/riu-voice-engine"
CHECK_TTL = 3600.0
CHUNK = 1 << 20
PROGRESS_STEP = 5  # write status at most every 5% of the download

_VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")

# Flat layout of every release zip: these must exist after extraction.
_REQUIRED_ENTRIES = ("app", "scripts", "VERSION.txt")


def parse_version(value: str | None) -> tuple[int, int, int]:
    match = _VERSION_RE.search(value or "")
    return tuple(int(part) for part in match.groups()) if match else (0, 0, 0)


def platform_suffix() -> str | None:
    """Release asset suffix for this machine, or None when we cannot tell."""
    machine = platform_module.machine().lower()
    if sys.platform.startswith("win"):
        return "win-x64"
    if sys.platform == "darwin":
        return "macos-arm64" if machine in {"arm64", "aarch64"} else "macos-x64"
    if sys.platform.startswith("linux"):
        return "linux-x64"
    return None


def asset_name(version: str, suffix: str) -> str:
    return f"Riu-Voice-Engine-v{version}-{suffix}.zip"


def version_from_tag(tag: str | None, fallback: str = "") -> str:
    match = _VERSION_RE.search(tag or "")
    return match.group(0) if match else fallback


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def checksum_for(text: str, name: str) -> str | None:
    """Pick our file out of a ``sha256sum``-style SHA256SUMS.txt."""
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) != 2:
            continue
        digest, filename = parts
        if filename.lstrip("*") == name and re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            return digest.lower()
    return None


class UpdateService:
    """Update check + install for one install folder."""

    def __init__(self, root: Path, data_dir: Path, repo: str | None = None) -> None:
        self.root = Path(root)
        self.data_dir = Path(data_dir)
        self.updates_dir = self.data_dir / "updates"
        self.status_file = self.updates_dir / "status.json"
        self.staging_dir = self.updates_dir / "staging"
        self.repo = repo or os.environ.get("RIU_UPDATE_REPO") or DEFAULT_REPO
        self._cache: dict[str, Any] | None = None
        self._cache_at = 0.0
        self._lock = threading.Lock()
        self._installing = False

    # ------------------------------------------------------------------ status

    def read_status(self) -> dict[str, Any]:
        try:
            payload = json.loads(self.status_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"state": "idle", "message": "", "version": None}
        return payload if isinstance(payload, dict) else {"state": "idle"}

    def write_status(self, state: str, message: str = "", **extra: Any) -> None:
        try:
            self.updates_dir.mkdir(parents=True, exist_ok=True)
            payload = {"state": state, "message": message, "at": time.time(), **extra}
            temporary = self.status_file.with_suffix(".tmp")
            temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, self.status_file)
        except OSError:
            # A status file we cannot write must never break an install.
            pass

    def clear_status(self) -> None:
        try:
            self.status_file.unlink()
        except OSError:
            pass

    @property
    def installing(self) -> bool:
        return self._installing

    # ------------------------------------------------------------------- check

    def current_version(self) -> str:
        return str(build_stamp().get("version") or __version__)

    def _fetch_release(self) -> dict[str, Any]:
        url = f"https://api.github.com/repos/{self.repo}/releases/latest"
        headers = {"Accept": "application/vnd.github+json", "User-Agent": f"RiuVoiceEngine/{__version__}"}
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GITHUB_RELEASES_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)

    def _release(self, force: bool) -> dict[str, Any]:
        if not force and self._cache and time.time() - self._cache_at < CHECK_TTL:
            return self._cache
        release = self._fetch_release()
        self._cache = release
        self._cache_at = time.time()
        return release

    def check(self, force: bool = False) -> dict[str, Any]:
        """Report whether a newer release exists. Never raises: the page must
        still load when the machine is offline."""
        current = self.current_version()
        suffix = platform_suffix()
        payload: dict[str, Any] = {
            "current": current,
            "suffix": suffix,
            "repo": self.repo,
            "latest": None,
            "hasUpdate": False,
            "asset": None,
            "notes": "",
            "publishedAt": None,
            "htmlUrl": f"https://github.com/{self.repo}/releases",
            "error": None,
            "integrity": "unavailable",
        }
        if os.environ.get("RIU_UPDATE", "1").strip() in {"0", "off", "false"}:
            payload["error"] = "Tự kiểm tra cập nhật đang tắt (RIU_UPDATE=0)."
            return payload

        try:
            release = self._release(force)
        except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError) as error:
            payload["error"] = f"Không kiểm tra được bản mới: {error}"
            return payload

        latest = version_from_tag(release.get("tag_name"), fallback=current)
        assets = {asset.get("name"): asset for asset in release.get("assets") or [] if asset.get("name")}
        name = asset_name(latest, suffix) if suffix else ""
        asset = assets.get(name or "")
        sums = assets.get("SHA256SUMS.txt")
        payload.update(
            {
                "latest": latest,
                "hasUpdate": parse_version(latest) > parse_version(current),
                "notes": (release.get("body") or "").strip()[:4000],
                "publishedAt": release.get("published_at"),
                "htmlUrl": release.get("html_url") or payload["htmlUrl"],
                "integrity": "sha256" if sums else "unavailable",
                "sums": {"url": sums.get("browser_download_url")} if sums else None,
                "asset": None
                if not asset
                else {
                    "name": name,
                    "url": asset.get("browser_download_url"),
                    "size": int(asset.get("size") or 0),
                },
            }
        )
        return payload

    # ----------------------------------------------------------------- install

    def begin_install(self, force_check: bool = True) -> dict[str, Any]:
        """Start the update in the background and return immediately."""
        if not self._lock.acquire(blocking=False):
            return {"started": False, "message": "Đang có một lần cập nhật chạy."}
        try:
            if self._installing:
                return {"started": False, "message": "Đang có một lần cập nhật chạy."}
            info = self.check(force=force_check)
            if info.get("error"):
                return {"started": False, "message": info["error"]}
            if not info.get("hasUpdate"):
                return {"started": False, "message": "Bạn đang dùng bản mới nhất."}
            if not info.get("asset"):
                return {
                    "started": False,
                    "message": f"Bản {info['latest']} chưa có gói cho máy này ({info.get('suffix') or 'không rõ nền tảng'}).",
                }
            self._installing = True
            self.write_status("preparing", "Đang chuẩn bị cập nhật…", version=info["latest"])
            thread = threading.Thread(target=self._install_worker, args=(info,), daemon=True)
            thread.start()
            return {"started": True, "version": info["latest"]}
        finally:
            self._lock.release()

    def _install_worker(self, info: dict[str, Any]) -> None:
        version = str(info["latest"])
        try:
            bundle = self._download(info, version)
            self._verify(bundle, info, version)
            staging = self._extract(bundle, version)
            self.write_status("installing", "Đang cài bản mới…", version=version)
            self._spawn_updater(staging, version)
        except Exception as error:  # noqa: BLE001 - surface any failure to the page
            self._installing = False
            self.write_status("error", f"Cập nhật thất bại: {error}", version=version)

    def _download(self, info: dict[str, Any], version: str) -> Path:
        asset = info["asset"]
        target = self.updates_dir / asset["name"]
        self.updates_dir.mkdir(parents=True, exist_ok=True)
        downloaded = 0
        last_reported = -PROGRESS_STEP
        request = urllib.request.Request(asset["url"], headers={"User-Agent": f"RiuVoiceEngine/{__version__}"})
        with urllib.request.urlopen(request, timeout=60) as response, target.open("wb") as out:
            total = int(response.headers.get("Content-Length") or asset.get("size") or 0)
            while True:
                block = response.read(CHUNK)
                if not block:
                    break
                out.write(block)
                downloaded += len(block)
                percent = int(downloaded * 100 / total) if total else 0
                if percent - last_reported >= PROGRESS_STEP:
                    last_reported = percent
                    self.write_status(
                        "downloading",
                        f"Đang tải bản {version}… {percent}%",
                        version=version,
                        downloaded=downloaded,
                        total=total,
                        percent=percent,
                    )
        self.write_status("downloading", "Đã tải xong", version=version, percent=100, downloaded=downloaded, total=downloaded)
        return target

    def _verify(self, bundle: Path, info: dict[str, Any], version: str) -> None:
        """Compare against SHA256SUMS.txt from the same release.

        Binary integrity matters: the zip replaces the interpreter and every
        module we ship. When the release has no checksum file we still install,
        because the download came from the release itself over HTTPS.
        """
        expected = None
        sums_asset = info.get("sums") or {}
        if sums_asset.get("url"):
            request = urllib.request.Request(sums_asset["url"], headers={"User-Agent": f"RiuVoiceEngine/{__version__}"})
            with urllib.request.urlopen(request, timeout=20) as response:
                expected = checksum_for(response.read().decode("utf-8", "replace"), bundle.name)
        if not expected:
            return
        self.write_status("verifying", "Đang kiểm tra gói tải về…", version=version)
        actual = _sha256(bundle)
        if actual != expected:
            bundle.unlink(missing_ok=True)
            raise ValueError("checksum không khớp — gói tải về có thể bị hỏng")

    def _extract(self, bundle: Path, version: str) -> Path:
        self.write_status("extracting", "Đang giải nén…", version=version)
        if self.staging_dir.exists():
            shutil.rmtree(self.staging_dir, ignore_errors=True)
        self.staging_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(bundle) as archive:
            for member in archive.infolist():
                target = (self.staging_dir / member.filename).resolve()
                if not str(target).startswith(str(self.staging_dir.resolve()) + os.sep):
                    raise ValueError(f"gói nén có đường dẫn không hợp lệ: {member.filename}")
            archive.extractall(self.staging_dir)
        content = self._content_root(self.staging_dir)
        missing = [entry for entry in _REQUIRED_ENTRIES if not (content / entry).exists()]
        if missing:
            raise ValueError(f"gói cập nhật thiếu {', '.join(missing)}")
        return content

    @staticmethod
    def _content_root(folder: Path) -> Path:
        """A zip that wraps everything in one folder is still a valid release."""
        entries = [item for item in folder.iterdir() if item.name not in {"__MACOSX"}]
        if len(entries) == 1 and entries[0].is_dir():
            return entries[0]
        return folder

    def _spawn_updater(self, staging: Path, version: str) -> None:
        """Run the copy from data/updates, not scripts/, which it is about to replace."""
        if os.name == "nt":
            source = self.root / "scripts" / "update.ps1"
            runner = self.updates_dir / "update.ps1"
            shutil.copy2(source, runner)
            command = [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(runner),
                "-Root",
                str(self.root),
                "-Staging",
                str(staging),
                "-Version",
                version,
            ]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        else:
            source = self.root / "scripts" / "update.sh"
            runner = self.updates_dir / "update.sh"
            shutil.copy2(source, runner)
            command = ["bash", str(runner), str(self.root), str(staging), version]
            flags = 0
        self.write_status("restarting", "Đang khởi động lại engine…", version=version)
        # CREATE_NO_WINDOW only: adding DETACHED_PROCESS makes the spawned
        # PowerShell exit before running anything (verified on Windows 11).
        # The child survives this process being killed, which is the point.
        process = subprocess.Popen(
            command,
            cwd=str(self.root),
            close_fds=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        # A script that dies straight away would leave the page waiting forever.
        # (When the real updater stops this process, we never reach this check.)
        # A script that finishes fast is normal too, so never overwrite the
        # outcome it already reported.
        time.sleep(1.5)
        if process.poll() is not None:
            self._installing = False
            reported = self.read_status().get("state")
            if reported not in {"done", "error"}:
                self.write_status(
                    "error",
                    "Không chạy được trình cài đặt. Hãy thử lại hoặc tải bản mới bằng tay.",
                    version=version,
                )
