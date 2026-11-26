"""Normalisation + dictionary unit tests (no model needed).

Run:  python -m pytest app/tests -q     (or  python app/tests/test_normalize.py )
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.dictionary_store import DictionaryStore  # noqa: E402
from app.models import DictionaryEntryInput  # noqa: E402
from app.normalize import apply_dictionary, normalize_text  # noqa: E402


def fresh_store() -> DictionaryStore:
    tmp = tempfile.mkdtemp(prefix="riu-dict-")
    return DictionaryStore(tmp)


def test_whole_word_vietnamese() -> None:
    store = fresh_store()
    store.add(DictionaryEntryInput(term="An", replacement="A-nờ"))
    applied = apply_dictionary("Anh An và An đi về.", store)
    assert "A-nờ" in applied.normalized
    assert "Anh" in applied.normalized  # never inside another word
    assert applied.normalized.count("A-nờ") == 2


def test_never_matches_suffix() -> None:
    store = fresh_store()
    store.add(DictionaryEntryInput(term="CIT", replacement="xi ai ti"))
    applied = apply_dictionary("Tôi dùng CIT và CITPro.", store)
    assert "xi ai ti" in applied.normalized
    assert "CITPro" in applied.normalized
    assert applied.normalized.count("xi ai ti") == 1


def test_case_sensitive() -> None:
    store = fresh_store()
    store.add(DictionaryEntryInput(term="PN", replacement="phòng ngủ", case_sensitive=True))
    applied = apply_dictionary("PN rộng, pn nhỏ.", store)
    assert "phòng ngủ" in applied.normalized
    assert applied.normalized.count("phòng ngủ") == 1


def test_disabled_entry_is_ignored() -> None:
    store = fresh_store()
    entry = store.add(DictionaryEntryInput(term="zzz", replacement="quét"))
    store.set_enabled(entry.id, False)
    applied = apply_dictionary("zzz", store)
    assert "quét" not in applied.normalized


def test_longest_term_wins() -> None:
    store = fresh_store()
    store.add(DictionaryEntryInput(term="TP", replacement="thành phố"))
    store.add(DictionaryEntryInput(term="TP.HCM", replacement="thành phố Hồ Chí Minh"))
    applied = apply_dictionary("TP.HCM và TP", store)
    assert "thành phố Hồ Chí Minh" in applied.normalized
    assert applied.normalized.startswith("thành phố Hồ Chí Minh")


def test_builtin_dictionary_applies() -> None:
    store = fresh_store()
    applied = apply_dictionary("Nhà ở Q.7, giá 2 tỷ.", store)
    assert "quận bảy" in applied.normalized


def test_revision_bumps() -> None:
    store = fresh_store()
    before = store.revision
    store.add(DictionaryEntryInput(term="abc", replacement="a b c"))
    assert store.revision > before


def test_nfc_and_whitespace() -> None:
    assert normalize_text("  Xin   chào\tbạn  ") == "Xin chào bạn"


def test_numbers_are_read_out() -> None:
    store = fresh_store()
    applied = apply_dictionary("Giá 1500000 đồng", store)
    assert "một triệu năm trăm nghìn" in applied.normalized


def test_import_txt_and_csv() -> None:
    store = fresh_store()
    assert store.import_text("abc => a b c\ndef = d e f")["added"] == 2
    csv_text = "\ufeffterm,cach_doc,kieu\nghi,giờ,replace\n"
    assert store.import_text(csv_text, "csv")["added"] == 1
    assert store.import_text("ghi => giờ", "txt")["skipped"] == 1


def test_corrupt_dictionary_file_does_not_crash() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="riu-dict-"))
    (tmp / "dictionary.json").write_text("{not json", encoding="utf-8")
    store = DictionaryStore(tmp)
    assert store.document()["entries"] == []
    assert apply_dictionary("Q.1", store).normalized  # builtin still works


def test_export_has_bom() -> None:
    store = fresh_store()
    store.add(DictionaryEntryInput(term="abc", replacement="a b c"))
    assert store.export_csv().startswith("\ufeff")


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
