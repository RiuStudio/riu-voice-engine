"""vieneu wrapper: lazy model load, synthesis, cue generation."""

from __future__ import annotations

import io
import json
import logging
import re
import threading
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np

from .normalize import split_sentences

logger = logging.getLogger("voice-engine.tts")

_SENTENCE_END = re.compile(r"[.!?…]$")

_VOICE_FILE_BY_MODE = {
    "v3nano": "voices_v3_nano.json",
    "v3turbo": "voices_v3_turbo.json",
}


def _vieneu_assets_dir() -> Path | None:
    """Directory holding vieneu's bundled asset JSON, or ``None`` if unavailable.

    The preset voice list lives here as static JSON; reading it needs neither the
    ONNX model nor the network, so ``/voices`` can answer before the first-use
    model download finishes.
    """
    try:
        import vieneu
    except Exception:
        return None
    base = Path(getattr(vieneu, "__file__", "")).resolve().parent
    return base / "assets"


@dataclass
class SynthesisResult:
    wav: bytes
    cues: list[dict]
    duration: float
    sample_rate: int


def wav_bytes(samples: np.ndarray, sample_rate: int) -> bytes:
    """float32 [-1, 1] mono -> 16-bit PCM WAV."""
    clipped = np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm.tobytes())
    return buffer.getvalue()


class VoiceEngine:
    """Wraps VieNeu-TTS v3 Turbo (torch-free ONNX on CPU)."""

    def __init__(self, *, device: str = "auto", mode: str = "v3turbo", precision: str = "fp32"):
        self.device = device
        self.mode = mode
        self.precision = precision
        self._tts: Any = None
        self._lock = threading.RLock()
        self._state_lock = threading.Lock()
        self._load_error: str | None = None
        self._loading = False
        self._progress = ""

    # ------------------------------------------------------------------ state

    @property
    def loaded(self) -> bool:
        return self._tts is not None

    def health(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "ok": True,
            "ready": self.loaded,
            "loading": self._loading and not self.loaded,
            "progress": self._progress or None,
            "device": self._resolved_device(),
            "model": self.mode,
            "precision": self.precision,
            "error": self._load_error,
        }
        if self.loaded:
            info["sample_rate"] = int(getattr(self._tts, "sample_rate", 48000))
        return info

    def _resolved_device(self) -> str:
        if self.device != "auto":
            return self.device
        try:
            import torch  # type: ignore

            if torch.cuda.is_available():
                return "cuda"
            if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
                return "mps"
        except Exception:
            pass
        return "cpu"

    # ------------------------------------------------------------------- load

    def _set_progress(self, on_progress: Callable[[str], None] | None, message: str) -> None:
        self._progress = message
        if on_progress:
            on_progress(message)

    def ensure_loaded(self, on_progress: Callable[[str], None] | None = None) -> None:
        if self._tts is not None:
            return
        with self._lock:
            if self._tts is not None:
                return
            self._loading = True
            try:
                self._set_progress(on_progress, "Đang tải model…")
                from vieneu import Vieneu

                kwargs: dict[str, Any] = {"device": self._resolved_device()}
                if self.mode == "v3nano":
                    instance = Vieneu(mode="v3nano", **kwargs)
                else:
                    instance = Vieneu(mode="v3turbo", precision=self.precision, **kwargs)
                self._set_progress(on_progress, "Đang chuẩn bị giọng đọc…")
                self._tts = instance
                self._load_error = None
                logger.info("vieneu loaded (%s, %s)", self.mode, self._resolved_device())
            except Exception as error:
                self._load_error = str(error)
                logger.exception("model load failed")
                raise
            finally:
                self._loading = False
                self._progress = ""

    def start_warmup(self) -> None:
        """Load the model in the background so it is ready before the first TTS.

        The first run downloads the ONNX weights from HuggingFace, which can take
        minutes. Doing it here keeps that download off the request path: ``/health``
        reports progress, ``/voices`` needs no model, and TTS answers 503 until ready
        instead of leaving the browser request pending.
        """
        with self._state_lock:
            if self._tts is not None or self._loading:
                return
            self._loading = True
        threading.Thread(target=self._warmup, name="voice-engine-warmup", daemon=True).start()

    def _warmup(self) -> None:
        try:
            self.ensure_loaded()
        except Exception:
            logger.exception("model warm-up failed")

    # ----------------------------------------------------------------- voices

    def _bundled_voices(self) -> tuple[dict[str, Any], str | None]:
        """Preset voices straight from vieneu's bundled JSON (no model / network)."""
        assets = _vieneu_assets_dir()
        if assets is None:
            return {}, None
        filename = _VOICE_FILE_BY_MODE.get(self.mode, _VOICE_FILE_BY_MODE["v3turbo"])
        try:
            data = json.loads((assets / filename).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}, None
        return data.get("presets") or {}, data.get("default_voice")

    def voices(self) -> list[dict[str, Any]]:
        # The list is static: read the bundled JSON directly so ``/voices`` works
        # immediately, even while the model is still downloading/loading.
        if self._tts is not None:
            presets = getattr(self._tts, "_preset_voices", {}) or {}
            default = getattr(self._tts, "_default_voice", None)
        else:
            presets, default = self._bundled_voices()
        result: list[dict[str, Any]] = []
        for voice_id, meta in presets.items():
            meta = meta or {}
            label = str(voice_id)
            description = str(meta.get("description") or "").strip()
            gender = str(meta.get("gender") or "").strip().lower()
            result.append(
                {
                    "id": voice_id,
                    "name": label,
                    "language": "vi-VN",
                    "gender": {"female": "nữ", "male": "nam"}.get(gender, gender or None),
                    "description": description or None,
                }
            )
        result.sort(key=lambda v: (v["id"] != default, v["name"]))
        return result

    def resolve_voice(self, voice_id: str | None) -> str | None:
        if not voice_id:
            return None
        try:
            resolved = self._tts.resolve_voice_name(voice_id)
        except Exception:
            resolved = None
        return resolved or voice_id

    # -------------------------------------------------------------- synthesis

    def synthesize(
        self,
        text: str,
        *,
        voice_id: str | None = None,
        speed: float = 1.0,
        apply_watermark: bool = False,
    ) -> SynthesisResult:
        self.ensure_loaded()
        with self._lock:
            audio = self._tts.infer(
                text,
                voice=self.resolve_voice(voice_id),
                apply_watermark=apply_watermark,
            )
        samples = np.asarray(audio, dtype=np.float32)
        if speed and abs(speed - 1.0) > 1e-3:
            samples = _change_speed(samples, speed)
        sample_rate = int(getattr(self._tts, "sample_rate", 48000))
        duration = len(samples) / float(sample_rate) if sample_rate else 0.0
        cues = _build_cues(text, duration)
        return SynthesisResult(
            wav=wav_bytes(samples, sample_rate),
            cues=cues,
            duration=duration,
            sample_rate=sample_rate,
        )

    def close(self) -> None:
        closer = getattr(self._tts, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception:  # pragma: no cover - best effort
                pass
        self._tts = None


def _change_speed(samples: np.ndarray, speed: float) -> np.ndarray:
    """Resample-based time stretch (pitch follows speed, acceptable for voice)."""
    if samples.size == 0:
        return samples
    target_length = max(1, int(round(samples.size / max(0.25, speed))))
    positions = np.linspace(0, samples.size - 1, target_length, dtype=np.float64)
    base = np.arange(samples.size, dtype=np.float64)
    return np.interp(positions, base, samples).astype(np.float32)


def _build_cues(text: str, duration: float) -> list[dict]:
    """Sentence-level cues distributed by character count.

    ``cue.text`` is always the ORIGINAL wording (dictionary replacements never
    leak into captions). Cues stay within the real audio duration.
    """
    sentences = split_sentences(text)
    if not sentences or duration <= 0:
        return []
    if len(sentences) == 1:
        return [{"start": 0.0, "end": round(duration, 3), "text": sentences[0]}]

    weights = [max(1, len(sentence)) for sentence in sentences]
    total = float(sum(weights))
    cues: list[dict] = []
    cursor = 0.0
    for index, (sentence, weight) in enumerate(zip(sentences, weights)):
        share = duration * weight / total
        end = duration if index == len(sentences) - 1 else cursor + share
        cues.append(
            {
                "start": round(cursor, 3),
                "end": round(end, 3),
                "text": sentence if _SENTENCE_END.search(sentence) else f"{sentence}.",
            }
        )
        cursor = end
    return cues
