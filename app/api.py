"""FastAPI app: CIT-compatible TTS endpoints + settings + dictionary + engine."""

from __future__ import annotations

import base64
import logging
import os
import signal
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .build_info import build_stamp
from .dictionary_store import DictionaryStore
from .models import (
    AutostartRequest,
    Cue,
    DictionaryDocument,
    DictionaryEntry,
    DictionaryEntryInput,
    DictionaryImportRequest,
    DictionaryImportResult,
    PreviewHit,
    PreviewRequest,
    PreviewTextRequest,
    PreviewTextResult,
    SettingsPatch,
    SynthesisRequest,
    SynthesisResponse,
    Voice,
    VoiceList,
)
from .normalize import apply_dictionary
from .settings_store import SettingsStore
from .tts import VoiceEngine
from .updater import UpdateService

logger = logging.getLogger("voice-engine")

STATIC_DIR = Path(__file__).resolve().parent / "static"
ROOT = Path(__file__).resolve().parent.parent
STARTED_AT = time.time()


def create_app(*, data_dir: Path | str, engine: VoiceEngine | None = None) -> FastAPI:
    data_path = Path(data_dir)
    data_path.mkdir(parents=True, exist_ok=True)

    settings = SettingsStore(data_path)
    dictionary = DictionaryStore(data_path)
    voice_engine = engine or VoiceEngine(
        device=settings.settings.device,
        mode=settings.settings.model_mode,
        precision=settings.settings.precision,
    )

    app = FastAPI(title="Riu Voice Engine", version=__version__, docs_url="/api/docs", redoc_url=None)
    app.state.settings = settings
    app.state.dictionary = dictionary
    app.state.engine = voice_engine
    app.state.data_dir = data_path
    update_service = UpdateService(root=ROOT, data_dir=data_path)
    app.state.updates = update_service

    # The first TTS run downloads the ONNX model (minutes on a slow link). Kick
    # that off in the background at boot so it never blocks a request.
    warmup = getattr(voice_engine, "start_warmup", None)
    if callable(warmup):
        warmup()

    def _ensure_ready() -> None:
        """Answer 503 while the model is still loading instead of hanging."""
        if getattr(voice_engine, "loaded", False):
            return
        starter = getattr(voice_engine, "start_warmup", None)
        if callable(starter):
            starter()
        raise HTTPException(
            status_code=503,
            detail="Riu Voice Engine đang tải model giọng đọc, vui lòng thử lại sau ít phút.",
            headers={"Retry-After": "10"},
        )

    # The studio calls us straight from the browser (https page -> loopback), so
    # every response needs CORS headers or Chrome drops it before the app can
    # read /health, /voices or the TTS payload. Loopback is matched by regex and
    # the hosted studio by exact origin (see _configured_origins); everyone else
    # gets no grant and the browser blocks.
    allowed_origins = _configured_origins()
    app.state.allowed_origins = allowed_origins
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(allowed_origins),
        allow_origin_regex=_ALLOWED_ORIGIN_REGEX,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Accept", "X-API-Key"],
        max_age=600,
    )

    # ------------------------------------------------------------ CIT contract

    @app.get("/health")
    def health() -> dict[str, Any]:
        info = voice_engine.health()
        info.update(
            {
                "version": __version__,
                "dictionaryRevision": dictionary.revision,
                "dictionaryEnabled": settings.settings.dictionary_enabled,
            }
        )
        return info

    @app.get("/voices", response_model=VoiceList)
    def voices() -> VoiceList:
        try:
            items = voice_engine.voices()
        except Exception as error:  # pragma: no cover - model failures
            raise HTTPException(status_code=503, detail=f"Không tải được model: {error}") from error
        return VoiceList(value=[Voice(**item) for item in items])

    @app.post("/api/tts/generate-with-subtitles", response_model=SynthesisResponse)
    def generate_with_subtitles(payload: SynthesisRequest) -> SynthesisResponse:
        text = (payload.text or "").strip()
        if not text:
            raise HTTPException(status_code=422, detail="text rỗng")
        _ensure_ready()
        applied = apply_dictionary(
            text,
            dictionary,
            use_dictionary=settings.settings.dictionary_enabled,
        )
        try:
            result = voice_engine.synthesize(
                applied.normalized,
                voice_id=payload.voice_id or settings.settings.voice_id or None,
                speed=payload.speed or settings.settings.speed,
            )
        except Exception as error:  # pragma: no cover - model failures
            logger.exception("synthesis failed")
            raise HTTPException(status_code=500, detail=f"TTS lỗi: {error}") from error
        # Cues carry the original sentence wording, not the normalised text.
        original_cues = _original_cues(text, result.cues)
        return SynthesisResponse(
            audio_base64=base64.b64encode(result.wav).decode("ascii"),
            cues=[Cue(**cue) for cue in original_cues],
            duration_seconds=round(result.duration, 3),
            sample_rate=result.sample_rate,
        )

    # -------------------------------------------------------------- dictionary

    @app.get("/api/dictionary", response_model=DictionaryDocument)
    def get_dictionary() -> DictionaryDocument:
        return DictionaryDocument(**dictionary.document())

    @app.post("/api/dictionary", response_model=DictionaryEntry, status_code=201)
    def add_entry(payload: DictionaryEntryInput) -> DictionaryEntry:
        return dictionary.add(payload)

    @app.put("/api/dictionary/{entry_id}", response_model=DictionaryEntry)
    def update_entry(entry_id: str, payload: DictionaryEntryInput) -> DictionaryEntry:
        entry = dictionary.update(entry_id, payload)
        if entry is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy mục")
        return entry

    @app.patch("/api/dictionary/{entry_id}/enabled", response_model=DictionaryEntry)
    def toggle_entry(entry_id: str, enabled: bool) -> DictionaryEntry:
        entry = dictionary.set_enabled(entry_id, enabled)
        if entry is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy mục")
        return entry

    @app.delete("/api/dictionary/{entry_id}", status_code=204)
    def delete_entry(entry_id: str) -> Response:
        if not dictionary.delete(entry_id):
            raise HTTPException(status_code=404, detail="Không tìm thấy mục")
        return Response(status_code=204)

    @app.post("/api/dictionary/import", response_model=DictionaryImportResult)
    def import_entries(payload: DictionaryImportRequest) -> DictionaryImportResult:
        if payload.entries:
            added = 0
            skipped = 0
            errors: list[str] = []
            for item in payload.entries:
                if not item.term.strip() or not item.replacement.strip():
                    skipped += 1
                    continue
                dictionary.add(item)
                added += 1
            return DictionaryImportResult(added=added, skipped=skipped, errors=errors)
        result = dictionary.import_text(payload.text or "", payload.format)
        return DictionaryImportResult(**result)

    @app.get("/api/dictionary/export")
    def export_entries(fmt: str = "csv") -> Response:
        if fmt not in {"csv"}:
            raise HTTPException(status_code=400, detail="Chỉ hỗ trợ csv")
        csv_text = dictionary.export_csv()
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="dictionary.csv"'},
        )

    @app.post("/api/dictionary/apply-preview", response_model=PreviewTextResult)
    def apply_preview(payload: PreviewTextRequest) -> PreviewTextResult:
        applied = apply_dictionary(payload.text or "", dictionary)
        return PreviewTextResult(
            original=applied.original,
            normalized=applied.normalized,
            hits=[PreviewHit(**hit) for hit in applied.hits],
            revision=dictionary.revision,
        )

    @app.post("/api/dictionary/reset", response_model=DictionaryDocument)
    def reset_dictionary() -> DictionaryDocument:
        dictionary.reset()
        return DictionaryDocument(**dictionary.document())

    # ---------------------------------------------------------------- settings

    @app.get("/settings/api")
    def get_settings() -> dict[str, Any]:
        return {
            "settings": settings.settings.public(),
            "builtin_dictionary_count": dictionary.builtin_count(),
            "build": build_stamp(),
        }

    @app.post("/settings/api")
    def patch_settings(payload: SettingsPatch) -> dict[str, Any]:
        updated = settings.patch(payload.model_dump(exclude_unset=False))
        voice_engine.device = updated.device
        voice_engine.mode = updated.model_mode
        voice_engine.precision = updated.precision
        return {"settings": updated.public()}

    @app.post("/api/tts/preview")
    def preview(payload: PreviewRequest) -> Response:
        text = (payload.text or "").strip()
        if not text:
            raise HTTPException(status_code=422, detail="text rỗng")
        _ensure_ready()
        applied = apply_dictionary(text, dictionary, use_dictionary=payload.use_dictionary)
        try:
            result = voice_engine.synthesize(
                applied.normalized,
                voice_id=payload.voice_id or settings.settings.voice_id or None,
                speed=payload.speed or settings.settings.speed,
            )
        except Exception as error:  # pragma: no cover
            raise HTTPException(status_code=500, detail=f"TTS lỗi: {error}") from error
        return Response(content=result.wav, media_type="audio/wav")

    @app.get("/api/system/info")
    def system_info() -> dict[str, Any]:
        import sys

        return {
            **voice_engine.health(),
            **build_stamp(),
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "data_dir": str(data_path),
            "autostart": _autostart_state(),
        }

    # ------------------------------------------------------------------ update

    @app.get("/api/update/check")
    def update_check(force: int = 0) -> dict[str, Any]:
        return update_service.check(force=bool(force))

    @app.get("/api/update/status")
    def update_status() -> dict[str, Any]:
        return update_service.read_status()

    @app.post("/api/update/install")
    def update_install(request: Request) -> dict[str, Any]:
        _require_loopback(request)
        return update_service.begin_install()

    @app.post("/api/update/status/clear")
    def update_status_clear(request: Request) -> dict[str, Any]:
        _require_loopback(request)
        update_service.clear_status()
        return {"ok": True}

    # ------------------------------------------------------------------ engine

    @app.get("/api/engine/status")
    def engine_status() -> dict[str, Any]:
        info = voice_engine.health()
        return {
            "running": True,
            "pid": os.getpid(),
            "uptime_seconds": round(time.time() - STARTED_AT, 1),
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(STARTED_AT)),
            "autostart": _autostart_state(),
            "ready": info.get("ready", False),
            "loading": info.get("loading", False),
            "progress": info.get("progress"),
            "error": info.get("error"),
        }

    @app.post("/api/engine/autostart")
    def set_autostart(payload: AutostartRequest, request: Request) -> dict[str, Any]:
        _require_loopback(request)
        ok, message = _set_autostart(payload.enabled)
        if not ok:
            raise HTTPException(status_code=500, detail=message)
        return {"enabled": payload.enabled, "message": message}

    @app.post("/api/engine/cleanup")
    def cleanup_autostart(request: Request) -> dict[str, Any]:
        """Drop the login entry so the folder can be deleted without ghost errors."""
        _require_loopback(request)
        ok, message = _cleanup_autostart()
        if not ok:
            raise HTTPException(status_code=500, detail=message)
        return {"message": message}

    @app.post("/api/engine/shutdown")
    def shutdown(request: Request) -> dict[str, Any]:
        _require_loopback(request)

        def _stop() -> None:
            time.sleep(0.2)
            os.kill(os.getpid(), signal.SIGTERM)

        threading.Thread(target=_stop, daemon=True).start()
        return {"ok": True}

    # ------------------------------------------------------------------ static

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/settings", response_class=HTMLResponse)
    def settings_page() -> HTMLResponse:
        index = STATIC_DIR / "index.html"
        if not index.exists():
            return HTMLResponse("<h1>Riu Voice Engine</h1><p>Thiếu giao diện cài đặt.</p>", status_code=500)
        return HTMLResponse(index.read_text(encoding="utf-8"))

    @app.get("/", response_class=HTMLResponse)
    def root() -> HTMLResponse:
        return HTMLResponse('<meta http-equiv="refresh" content="0;url=/settings">')

    @app.get("/license", response_class=HTMLResponse)
    def license_page() -> HTMLResponse:
        """Serve THIRD-PARTY-NOTICES (Apache-2.0 asks that the notices ship with
        the product, and the Settings page links here)."""
        notices = Path(__file__).resolve().parent.parent / "THIRD-PARTY-NOTICES.txt"
        apache = Path(__file__).resolve().parent.parent / "LICENSES" / "Apache-2.0.txt"
        try:
            body = notices.read_text(encoding="utf-8")
        except OSError:
            body = "Khong tim thay THIRD-PARTY-NOTICES.txt trong ban cai nay."
        apache_html = ""
        if apache.exists():
            apache_html = f'<p><a href="/license/apache-2.0">Toan van Apache License 2.0</a></p>'
        return HTMLResponse(
            "<!doctype html><meta charset='utf-8'><title>Giấy phép — Riu Voice Engine</title>"
            "<style>body{font:14px/1.55 system-ui,sans-serif;max-width:860px;margin:2rem auto;"
            "padding:0 1rem;color:#1a1d21}pre{white-space:pre-wrap;background:#f7f5f1;"
            "padding:1rem;border-radius:8px;font-size:12.5px}</style>"
            f"<h1>Giấy phép &amp; thành phần bên thứ ba</h1>{apache_html}<pre>{_html_escape(body)}</pre>"
        )

    @app.get("/license/apache-2.0", response_class=PlainTextResponse)
    def license_apache() -> PlainTextResponse:
        apache = Path(__file__).resolve().parent.parent / "LICENSES" / "Apache-2.0.txt"
        try:
            return PlainTextResponse(apache.read_text(encoding="utf-8"))
        except OSError:
            raise HTTPException(status_code=404, detail="Khong tim thay LICENSES/Apache-2.0.txt")

    @app.exception_handler(404)
    def _not_found(request: Request, exc: Exception) -> JSONResponse:  # pragma: no cover
        return JSONResponse({"detail": "Not found"}, status_code=404)

    return app


def _html_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _original_cues(text: str, cues: list[dict]) -> list[dict]:
    """Replace cue text with the original sentences when counts line up."""
    from .normalize import split_sentences

    sentences = split_sentences(text)
    if len(sentences) == len(cues):
        return [
            {**cue, "text": sentence}
            for cue, sentence in zip(cues, sentences)
        ]
    return cues


# Browsers always send Origin on cross-site POSTs. A page on the open internet
# can reach 127.0.0.1, so checking the socket alone would let any website start
# or stop this engine (CSRF / DNS-rebinding). Only allow our own pages, plus the
# null/absent Origin of scripts (curl, the .bat launchers, the desktop app).
_LOCAL_ORIGIN_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}

# CORS mirror of _origin_allowed: any port on loopback (dev servers, the studio
# on localhost:3000) plus *.localhost. Ports are deliberately open — the socket
# guard above is what stops the open internet, not the port number.
_ALLOWED_ORIGIN_REGEX = (
    r"^https?://("
    r"127\.0\.0\.1|localhost|\[::1\]|"
    r"[A-Za-z0-9-]+\.localhost"
    r")(:\d+)?$"
)

# The hosted studio is not loopback, so its origin has to be named explicitly.
# Extend or replace at runtime with RIU_ALLOWED_ORIGINS (comma separated) when
# self-hosting on another domain.
_DEFAULT_PUBLIC_ORIGINS = (
    "https://riustudio.samlution.com",
    "https://app.xuongreel.com",
)


def _configured_origins() -> frozenset[str]:
    raw = os.environ.get("RIU_ALLOWED_ORIGINS", "")
    extra = {item.strip().rstrip("/").lower() for item in raw.split(",") if item.strip()}
    return frozenset(origin.lower() for origin in _DEFAULT_PUBLIC_ORIGINS) | frozenset(extra)


def _origin_allowed(origin: str, allowed: frozenset[str] | set[str] = frozenset()) -> bool:
    if not origin:
        return True
    if origin == "null":
        return True
    if origin.rstrip("/").lower() in allowed:
        return True
    parsed = urlsplit(origin)
    if parsed.scheme not in {"http", "https"}:
        # e.g. chrome-extension://... - the web app never runs there.
        return False
    host = (parsed.hostname or "").lower()
    if host in {h.strip("[]") for h in _LOCAL_ORIGIN_HOSTS}:
        return True
    return host.endswith(".localhost")


def _require_loopback(request: Request) -> None:
    client = request.client.host if request.client else ""
    if client not in {"127.0.0.1", "::1", "localhost"}:
        raise HTTPException(status_code=403, detail="Chỉ cho phép từ máy này")
    origin = request.headers.get("origin", "")
    allowed = getattr(request.app.state, "allowed_origins", frozenset())
    if not _origin_allowed(origin, allowed):
        raise HTTPException(status_code=403, detail="Chỉ cho phép từ máy này")


def _autostart_state() -> str:
    home = Path.home()
    if os.name == "nt":
        base = os.environ.get("APPDATA", "")
        shortcut = Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Riu Voice Engine.lnk"
        return "windows-startup-shortcut" if shortcut.exists() else "none"
    plist = home / "Library" / "LaunchAgents" / "com.riu.voiceengine.plist"
    desktop = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config")) / "autostart" / "riu-voice-engine.desktop"
    if plist.exists():
        return "launchagent"
    if desktop.exists():
        return "linux-autostart"
    return "none"


def _set_autostart(enabled: bool) -> tuple[bool, str]:
    root = Path(__file__).resolve().parent.parent
    script = root / "scripts" / ("install.ps1" if os.name == "nt" else "install.sh")
    uninstall = root / "scripts" / ("uninstall.ps1" if os.name == "nt" else "uninstall.sh")
    target = script if enabled else uninstall
    if not target.exists():
        return False, f"Thiếu script: {target}"
    try:
        import subprocess

        if os.name == "nt":
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(target)],
                check=True,
                cwd=str(root),
            )
        else:
            subprocess.run(["bash", str(target)], check=True, cwd=str(root))
        return True, "Đã bật tự khởi động cùng máy" if enabled else "Đã tắt tự khởi động cùng máy"
    except Exception as error:  # pragma: no cover - platform specific
        return False, str(error)


def _cleanup_autostart() -> tuple[bool, str]:
    """Remove autostart + stray processes without needing data/ intact.

    Separate from _set_autostart(False) because uninstall keeps the folder; this
    is the "I am about to delete the folder" path, so it must not depend on
    anything inside data/ and must never fail halfway.
    """
    root = Path(__file__).resolve().parent.parent
    script = root / "scripts" / ("cleanup.ps1" if os.name == "nt" else "cleanup.sh")
    if not script.exists():
        return False, f"Thiếu script: {script}"
    try:
        import subprocess

        if os.name == "nt":
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                check=False,
                cwd=str(root),
            )
        else:
            subprocess.run(["bash", str(script)], check=False, cwd=str(root))
        return True, "Đã gỡ khởi động cùng máy. Giờ có thể xoá thư mục an toàn."
    except Exception as error:  # pragma: no cover - platform specific
        return False, str(error)
