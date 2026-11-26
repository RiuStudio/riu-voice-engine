"""Text normalisation + pronunciation dictionary application.

Rules (deterministic, tested):

1. NFC normalise, collapse whitespace.
2. Apply the **user** entries (longest term first, ``case_sensitive`` first),
   whole-word only, so ``An`` never matches inside ``Anh`` and ``CIT`` never
   inside ``CITPro``.
3. Apply the **builtin** entries the same way.
4. Read out numbers / dates / units that remain.

Only the text handed to the TTS model is rewritten. Captions and cue text keep
the original wording.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import TYPE_CHECKING

try:  # `regex` gives Unicode property classes (\p{L}) that `re` lacks.
    import regex
except ImportError:  # pragma: no cover - fallback keeps the engine usable
    regex = None  # type: ignore[assignment]

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .dictionary_store import DictionaryStore

_WS = re.compile(r"[ \t\u00a0]+")
_MULTI_NEWLINE = re.compile(r"\n{3,}")

if regex is not None:
    _UNIT_RULES: list[tuple[re.Pattern[str], str]] = [
        (regex.compile(r"(\d)\s*%\b"), r"\1 phần trăm"),
        (regex.compile(r"(\d)\s*km2\b", regex.IGNORECASE), r"\1 ki lô mét vuông"),
        (regex.compile(r"(\d)\s*m2\b", regex.IGNORECASE), r"\1 mét vuông"),
        (regex.compile(r"(\d)\s*km\b", regex.IGNORECASE), r"\1 ki lô mét"),
        (regex.compile(r"(\d)\s*cm\b", regex.IGNORECASE), r"\1 xen ti mét"),
        (regex.compile(r"(\d)\s*kg\b", regex.IGNORECASE), r"\1 ki lô gam"),
        (regex.compile(r"(\d)\s*m\b(?!\p{L})", regex.IGNORECASE), r"\1 mét"),
        (regex.compile(r"(\d)\s*đ\b(?!\p{L})"), r"\1 đồng"),
    ]
    _NUM_GROUP = regex.compile(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+|\d+)(?![\w])")
else:  # pragma: no cover - only when `regex` failed to install
    _UNIT_RULES = [
        (re.compile(r"(\d)\s*%\b"), r"\1 phần trăm"),
        (re.compile(r"(\d)\s*km2\b", re.IGNORECASE), r"\1 ki lô mét vuông"),
        (re.compile(r"(\d)\s*m2\b", re.IGNORECASE), r"\1 mét vuông"),
        (re.compile(r"(\d)\s*km\b", re.IGNORECASE), r"\1 ki lô mét"),
        (re.compile(r"(\d)\s*dm\b", re.IGNORECASE), r"\1 xi mét"),
        (re.compile(r"(\d)\s*kg\b", re.IGNORECASE), r"\1 ki lô gam"),
        (re.compile(r"(\d)\s*đ\b"), r"\1 đồng"),
    ]
    _NUM_GROUP = re.compile(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+|\d+)(?![\w])")

_DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_URL = re.compile(r"https?://\S+")


def _read_group(group: str) -> str:
    """Read a 3-digit group (Vietnamese)."""
    hundreds, rest = divmod(int(group), 100)
    tens, unit = divmod(rest, 10)
    words: list[str] = []
    if hundreds:
        words += [_DIGITS[hundreds], "trăm"]
    if tens:
        if not hundreds and tens == 1:
            words.append("mười")
        else:
            words += [_DIGITS[tens], "mươi"]
    elif hundreds and unit:
        words.append("lẻ")
    if unit:
        if unit == 1 and tens and tens > 1:
            words.append("mốt")
        elif unit == 5 and tens and tens > 0:
            words.append("lăm")
        elif unit == 4 and tens and tens > 1:
            words.append("tư")
        else:
            words.append(_DIGITS[unit])
    return " ".join(words)


_SCALES = ["", "nghìn", "triệu", "tỷ", "nghìn tỷ", "triệu tỷ"]

_NUMBER_WORDS = {"0": "không", "1": "một", "2": "hai", "3": "ba", "4": "bốn",
                 "5": "năm", "6": "sáu", "7": "bảy", "8": "tám", "9": "chín"}


def _read_number(raw: str) -> str:
    plain = raw.replace(".", "").replace(",", "")
    if not plain.isdigit():
        return raw
    # Short digit-by-digit reads are what people expect for years and codes
    # that are already unambiguous; real amounts use the grouped reading.
    chunks: list[str] = []
    groups: list[str] = []
    while len(plain) > 3:
        groups.insert(0, plain[-3:])
        plain = plain[:-3]
    groups.insert(0, plain)
    scale = len(groups) - 1
    for group in groups:
        value = int(group)
        if value == 0:
            scale -= 1
            continue
        words = _read_group(group)
        if scale and words:
            words = f"{words} {_SCALES[min(scale, len(_SCALES) - 1)]}"
        if words:
            chunks.append(words)
        scale -= 1
    return " ".join(chunks) if chunks else _NUMBER_WORDS.get(plain, "không")


def _read_digits(raw: str) -> str:
    return " ".join(_NUMBER_WORDS.get(char, char) for char in raw)


def normalize_text(text: str) -> str:
    """NFC + whitespace cleanup. No dictionary involved."""
    if not text:
        return ""
    value = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    value = _WS.sub(" ", value)
    lines = [line.strip() for line in value.split("\n")]
    return _MULTI_NEWLINE.sub("\n\n", "\n".join(lines)).strip()


@dataclass
class AppliedText:
    original: str
    normalized: str
    hits: list[dict]


def _term_pattern(term: str, case_sensitive: bool) -> re.Pattern[str]:
    escaped = re.escape(term)
    # Unicode-aware word boundaries: any letter or digit on either side blocks.
    # `\w` is Unicode-aware in Python 3, which covers Vietnamese diacritics.
    if regex is not None:
        flags = 0 if case_sensitive else regex.IGNORECASE
        return regex.compile(
            rf"(?<![\w]){escaped}(?![\w])",
            flags,
        )
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(rf"(?<!\w){escaped}(?!\w)", flags)


def apply_dictionary(text: str, store: "DictionaryStore | None", *, use_dictionary: bool = True) -> AppliedText:
    """Apply user + builtin dictionaries, then read out remaining numbers."""
    original = text or ""
    normalized = normalize_text(original)
    hits: list[dict] = []
    if not normalized:
        return AppliedText(original=original, normalized="", hits=[])

    if use_dictionary and store is not None:
        sources = store.hit_sources()
        builtin_seen: set[str] = set()
        for entry in store.active_entries():
            key = entry.term if entry.case_sensitive else entry.term.casefold()
            source = "user" if sources.get(key) == "user" else "builtin"
            if source == "builtin" and key in builtin_seen:
                continue
            builtin_seen.add(key)
            pattern = _term_pattern(entry.term, entry.case_sensitive)
            if not pattern.search(normalized):
                continue
            offset = 0

            def _replace(match: re.Match[str], _entry=entry, _source=source) -> str:
                nonlocal offset
                start = match.start() + offset
                replacement = _entry.replacement
                offset += len(replacement) - (match.end() - match.start())
                hits.append(
                    {
                        "term": _entry.term,
                        "replacement": replacement,
                        "start": start,
                        "end": start + len(replacement),
                        "mode": _entry.mode,
                        "source": _source,
                    }
                )
                return replacement

            normalized = pattern.sub(_replace, normalized)

    for pattern, replacement in _UNIT_RULES:
        normalized = pattern.sub(replacement, normalized)

    normalized = _URL.sub(lambda m: m.group(0), normalized)
    normalized = _EMAIL.sub(lambda m: m.group(0), normalized)
    normalized = _NUM_GROUP.sub(lambda m: _read_number(m.group(1)), normalized)
    normalized = _WS.sub(" ", normalized).strip()

    hits.sort(key=lambda hit: hit["start"])
    return AppliedText(original=original, normalized=normalized, hits=hits)


def split_sentences(text: str) -> list[str]:
    """Sentence split used for cue generation (keeps trailing punctuation)."""
    if not text:
        return []
    parts = re.split(r"(?<=[.!?…])\s+|\n+", text)
    return [part.strip() for part in parts if part and part.strip()]


def digits_reading(text: str) -> str:
    return _read_digits(text)
