"""Boot the API with a stub engine and exercise the HTTP contract end to end.

Run:  python app/tests/test_api.py
"""

from __future__ import annotations

import base64
import json
import sys
import tempfile
import wave
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.tts as tts_module  # noqa: E402
from app.api import _configured_origins, _origin_allowed, create_app  # noqa: E402
from app.tts import SynthesisResult, VoiceEngine, _build_cues, wav_bytes  # noqa: E402


class StubEngine:
    """Same surface the real VoiceEngine exposes, but no model required."""

    device = "cpu"
    mode = "v3turbo"
    precision = "fp32"
    loaded = True

    def health(self) -> dict:
        return {"ok": True, "ready": True, "device": "cpu", "model": "stub", "precision": "fp32", "error": None}

    def voices(self) -> list[dict]:
        return [
            {"id": "Hải Đăng", "name": "Hải Đăng", "language": "vi-VN", "gender": "nam", "description": "Bắc"},
            {"id": "Minh Quân", "name": "Minh Quân", "language": "vi-VN", "gender": "nam", "description": None},
        ]

    def synthesize(self, text: str, *, voice_id=None, speed=1.0, apply_watermark=False) -> SynthesisResult:
        samples = np.zeros(int(48000 * 1.5), dtype=np.float32)
        return SynthesisResult(
            wav=wav_bytes(samples, 48000),
            cues=_build_cues(text, 1.5),
            duration=1.5,
            sample_rate=48000,
        )


def make_client() -> TestClient:
    data_dir = Path(tempfile.mkdtemp(prefix="riu-api-"))
    return TestClient(create_app(data_dir=data_dir, engine=StubEngine()))


def test_health_and_voices() -> None:
    client = make_client()
    health = client.get("/health").json()
    assert health["ok"] is True
    assert "dictionaryRevision" in health
    payload = client.get("/voices").json()
    assert len(payload["value"]) == 2
    assert payload["value"][0]["id"]


def test_voices_without_model() -> None:
    """Voice list must come from the bundled JSON, not from loading the model.

    The first TTS run downloads the ONNX weights from HuggingFace; if /voices had
    to load the model it would hang (or 503) until that download finished. Read
    the static list instead so the picker fills immediately.
    """
    engine = VoiceEngine(mode="v3turbo")
    assets = Path(tempfile.mkdtemp(prefix="riu-voices-"))
    (assets / "voices_v3_turbo.json").write_text(
        json.dumps(
            {
                "default_voice": "Hải Đăng",
                "presets": {
                    "Minh Quân": {"description": "", "gender": "female"},
                    "Hải Đăng": {"description": "Bắc", "gender": "male"},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    original = tts_module._vieneu_assets_dir
    tts_module._vieneu_assets_dir = lambda: assets
    try:
        voices = engine.voices()
    finally:
        tts_module._vieneu_assets_dir = original

    assert engine.loaded is False
    assert [voice["id"] for voice in voices] == ["Hải Đăng", "Minh Quân"]
    assert voices[0]["gender"] == "nam"
    assert voices[1]["gender"] == "nữ"


def test_synthesis_contract() -> None:
    client = make_client()
    response = client.post(
        "/api/tts/generate-with-subtitles",
        json={"text": "Xin chào. Đây là câu hai.", "voice_id": "Hải Đăng", "speed": 1},
    )
    assert response.status_code == 200
    body = response.json()
    audio = base64.b64decode(body["audio_base64"])
    with wave.open(BytesIO(audio), "rb") as handle:
        assert handle.getframerate() == 48000
        assert handle.getnchannels() == 1
    assert body["sample_rate"] == 48000
    assert [cue["text"] for cue in body["cues"]] == ["Xin chào.", "Đây là câu hai."]
    assert body["cues"][0]["start"] == 0.0
    assert body["cues"][-1]["end"] == 1.5


def test_dictionary_crud_and_preview() -> None:
    client = make_client()
    created = client.post("/api/dictionary", json={"term": "CIT", "replacement": "xi ai ti"}).json()
    assert created["term"] == "CIT"
    revision = client.get("/health").json()["dictionaryRevision"]
    assert revision >= 1

    preview = client.post(
        "/api/dictionary/apply-preview",
        json={"text": "Tôi dùng CIT và CITPro và Anh"},
    ).json()
    assert preview["normalized"].count("xi ai ti") == 1
    assert "CITPro" in preview["normalized"]
    assert "Anh" in preview["normalized"]

    toggled = client.patch(f"/api/dictionary/{created['id']}/enabled?enabled=false").json()
    assert toggled["enabled"] is False
    again = client.post("/api/dictionary/apply-preview", json={"text": "CIT"}).json()
    assert "xi ai ti" not in again["normalized"]

    assert client.delete(f"/api/dictionary/{created['id']}").status_code == 204
    assert client.delete(f"/api/dictionary/{created['id']}").status_code == 404


def test_dictionary_changes_audio() -> None:
    client = make_client()
    base = client.post("/api/tts/generate-with-subtitles", json={"text": "Giá 1500000 đồng"}).json()
    client.post("/api/dictionary", json={"term": "1500000", "replacement": "một chấm năm triệu"})
    after = client.post("/api/tts/generate-with-subtitles", json={"text": "Giá 1500000 đồng"}).json()
    assert base["cues"] == after["cues"]
    # Cue text must stay the original wording.
    assert base["cues"][0]["text"] == "Giá 1500000 đồng"


def test_import_export() -> None:
    client = make_client()
    result = client.post(
        "/api/dictionary/import",
        json={"text": "abc => a b c\ndef = d e f", "format": "txt"},
    ).json()
    assert result["added"] == 2
    exported = client.get("/api/dictionary/export")
    assert exported.status_code == 200
    assert exported.content.decode("utf-8-sig").startswith("term,")


def test_preview_audio_is_wav() -> None:
    client = make_client()
    response = client.post("/api/tts/preview", json={"text": "Thử giọng", "use_dictionary": False})
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.content[:4] == b"RIFF"


def test_cors_grants_own_origins_only() -> None:
    """The studio calls this engine from the browser, so responses need CORS.

    Without Access-Control-Allow-Origin Chrome fails the fetch and "Kiểm tra
    kết nối" reports the engine as unreachable even while /health returns 200.
    """
    client = TestClient(create_app(data_dir=Path(tempfile.mkdtemp(prefix="riu-cors-")), engine=StubEngine()))

    for origin in (
        "http://localhost:3000",
        "http://127.0.0.1:3001",
        "http://app.localhost",
        "https://riustudio.samlution.com",
    ):
        response = client.get("/health", headers={"Origin": origin})
        assert response.status_code == 200
        assert response.headers.get("access-control-allow-origin") == origin, origin

    # A preflight must be answered, not 405'd.
    preflight = client.options(
        "/api/tts/generate-with-subtitles",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight.status_code in {200, 204}, preflight.status_code
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:3000"

    # Sites on the open internet must not receive a grant.
    for origin in ("https://evil.example", "https://xuongreel.com", "https://samlution.com"):
        response = client.get("/health", headers={"Origin": origin})
        assert response.headers.get("access-control-allow-origin") is None, origin


def test_origin_guard_matches_cors_allowlist() -> None:
    """The engine-control guard must agree with CORS, or the hosted studio gets
    403 on autostart/shutdown while reads work — a confusing half-connection."""
    allowed = _configured_origins()

    for origin in ("https://riustudio.samlution.com", "http://localhost:3000", "http://127.0.0.1:9999"):
        assert _origin_allowed(origin, allowed), origin
    # Trailing slash must not be a bypass (or a false rejection).
    assert _origin_allowed("https://riustudio.samlution.com/", allowed)

    for origin in ("https://evil.example", "https://riustudio.samlution.com.evil.example"):
        assert not _origin_allowed(origin, allowed), origin

    # Scripts (curl, the .bat launchers) send no Origin and must keep working.
    assert _origin_allowed("", allowed)


def test_engine_shutdown_rejects_remote() -> None:
    client = make_client()
    # TestClient connects from "testclient", so loopback guard must reject it.
    assert client.post("/api/engine/shutdown").status_code == 403


def test_cross_site_origin_is_rejected() -> None:
    """A page on the open internet can reach 127.0.0.1; it must not control us.

    Uses /api/engine/cleanup because it is the only guarded route with no side
    effect on a dev machine (autostart would really install a login item, and
    shutdown would kill pytest itself).
    """
    route = "/api/engine/cleanup"

    local = TestClient(
        create_app(data_dir=Path(tempfile.mkdtemp(prefix="riu-origin-")), engine=StubEngine()),
        client=("127.0.0.1", 50000),
        base_url="http://127.0.0.1",
    )
    # Our own pages: the web app runs on another localhost port.
    for origin in ("http://localhost:3000", "http://127.0.0.1:3001", None):
        headers = {"Origin": origin} if origin else {}
        response = local.post(route, headers=headers)
        assert response.status_code != 403, f"{route} blocked its own caller {origin!r}"

    # Any site on the open internet.
    for origin in ("https://evil.example", "https://xuongreel.com"):
        response = local.post(route, headers={"Origin": origin})
        assert response.status_code == 403, f"{route} accepted {origin}"


def test_cleanup_route_runs_cleanup_script() -> None:
    client = TestClient(
        create_app(data_dir=Path(tempfile.mkdtemp(prefix="riu-cleanup-")), engine=StubEngine()),
        client=("127.0.0.1", 50000),
        base_url="http://127.0.0.1",
    )
    response = client.post("/api/engine/cleanup")
    assert response.status_code == 200
    assert "message" in response.json()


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
