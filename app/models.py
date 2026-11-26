"""Pydantic request/response models mirroring the CIT Voice Studio contract."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

DictMode = Literal["replace", "phoneme"]


class SynthesisRequest(BaseModel):
    text: str
    voice_id: Optional[str] = None
    speed: float = 1.0
    format: Optional[str] = "wav"


class PreviewRequest(BaseModel):
    text: str
    voice_id: Optional[str] = None
    speed: float = 1.0
    use_dictionary: bool = True


class Cue(BaseModel):
    start: float
    end: float
    text: str


class SynthesisResponse(BaseModel):
    audio_base64: str
    cues: list[Cue]
    duration_seconds: float
    sample_rate: int


class Voice(BaseModel):
    id: str
    name: str
    language: Optional[str] = None
    gender: Optional[str] = None
    description: Optional[str] = None


class VoiceList(BaseModel):
    value: list[Voice]


class DictionaryEntry(BaseModel):
    id: str
    term: str
    replacement: str
    mode: DictMode = "replace"
    case_sensitive: bool = False
    enabled: bool = True
    note: str = ""
    updated_at: Optional[str] = None


class DictionaryEntryInput(BaseModel):
    term: str = Field(min_length=1)
    replacement: str = Field(min_length=1)
    mode: DictMode = "replace"
    case_sensitive: bool = False
    enabled: bool = True
    note: str = ""


class DictionaryDocument(BaseModel):
    revision: int
    updated_at: Optional[str] = None
    entries: list[DictionaryEntry]


class DictionaryImportRequest(BaseModel):
    text: Optional[str] = None
    format: Optional[Literal["csv", "txt", "json"]] = None
    entries: Optional[list[DictionaryEntryInput]] = None


class DictionaryImportResult(BaseModel):
    added: int
    skipped: int
    errors: list[str] = []


class PreviewTextRequest(BaseModel):
    text: str


class PreviewHit(BaseModel):
    term: str
    replacement: str
    start: int
    end: int
    mode: DictMode = "replace"
    source: Literal["user", "builtin"] = "user"


class PreviewTextResult(BaseModel):
    original: str
    normalized: str
    hits: list[PreviewHit]
    revision: int


class SettingsPatch(BaseModel):
    voice_id: Optional[str] = None
    speed: Optional[float] = None
    device: Optional[str] = None
    model_mode: Optional[str] = None
    precision: Optional[str] = None
    port: Optional[int] = None
    dictionary_enabled: Optional[bool] = None


class AutostartRequest(BaseModel):
    enabled: bool
