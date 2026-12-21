"""Tests for NLLB-200 FLORES-200 language tables and Whisper mapping."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.languages import (
    NLLB_LANGUAGES,
    POPULAR_NLLB_CODES,
    WHISPER_SOURCE_LANGUAGES,
    WHISPER_TO_NLLB,
    get_nllb_label,
    sorted_nllb_items,
    whisper_to_nllb,
)


def test_nllb_language_coverage() -> None:
    assert len(NLLB_LANGUAGES) >= 200
    for code in ("ind_Latn", "eng_Latn", "jpn_Jpan", "kor_Hang", "zho_Hans", "zho_Hant"):
        assert code in NLLB_LANGUAGES
        assert get_nllb_label(code) == NLLB_LANGUAGES[code]


def test_whisper_mapping_all_valid() -> None:
    for w_code, nllb_code in WHISPER_TO_NLLB.items():
        assert nllb_code in NLLB_LANGUAGES, f"Invalid NLLB code '{nllb_code}' for Whisper '{w_code}'"

    assert whisper_to_nllb("en") == "eng_Latn"
    assert whisper_to_nllb("ja") == "jpn_Jpan"
    assert whisper_to_nllb("ko") == "kor_Hang"
    assert whisper_to_nllb("zh") == "zho_Hans"
    assert whisper_to_nllb("jw") == "jav_Latn"
    assert whisper_to_nllb("en-US") == "eng_Latn"
    assert whisper_to_nllb("unknown_xyz", fallback="eng_Latn") == "eng_Latn"
    assert whisper_to_nllb("ind_Latn") == "ind_Latn"


def test_sorted_nllb_items_pins_popular() -> None:
    items = sorted_nllb_items()
    assert len(items) == len(NLLB_LANGUAGES)
    codes = [code for code, _ in items]
    assert codes[: len(POPULAR_NLLB_CODES)] == POPULAR_NLLB_CODES
    assert WHISPER_SOURCE_LANGUAGES[0][0] == "auto"
