"""Real CPU INT8 integration test for NLLB-200 distilled 600M via CTranslate2."""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.languages import NLLB_LANGUAGES, WHISPER_TO_NLLB
from app.translator_engine import DEFAULT_NLLB_REPO, NllbTranslatorEngine


def test_nllb_real_model_vocab_and_translations() -> None:
    threads = max(2, min(4, os.cpu_count() or 4))
    engine = NllbTranslatorEngine()
    engine.load(repo_id=DEFAULT_NLLB_REPO, cpu_threads=threads)

    vocab = engine.vocab
    assert len(vocab) > 250000

    # Verify all language codes exist in model vocab
    missing_nllb = [code for code in NLLB_LANGUAGES if code not in vocab]
    assert not missing_nllb, f"Codes missing from NLLB vocab: {missing_nllb}"

    missing_whisper = [v for v in WHISPER_TO_NLLB.values() if v not in vocab]
    assert not missing_whisper, f"Whisper-mapped codes missing from NLLB vocab: {missing_whisper}"

    samples = [
        ("eng_Latn", "ind_Latn", "Hello everyone, welcome back to the live stream today!"),
        ("jpn_Jpan", "ind_Latn", "皆さんこんにちは、今日の配信へようこそ！"),
        ("kor_Hang", "ind_Latn", "안녕하세요 여러분, 오늘 방송에 오신 것을 환영합니다."),
    ]
    print("\n=== NLLB-200 distilled 600M INT8 CPU Benchmark ===")
    for src, tgt, text in samples:
        res = engine.translate(text, src_lang=src, tgt_lang=tgt, beam_size=2)
        print(f"[{src} -> {tgt}] ({res.elapsed_ms:.1f} ms) {text!r} => {res.text!r}")
        assert res.text
        assert res.text != text
        assert tgt not in res.text
        assert "</s>" not in res.text
        assert "<s>" not in res.text
        assert res.elapsed_ms < 3000.0

    # Same-language bypass returns immediately with 0ms
    bypass = engine.translate("Halo semuanya", src_lang="ind_Latn", tgt_lang="ind_Latn")
    assert bypass.text == "Halo semuanya"
    assert bypass.elapsed_ms == 0.0

    # LRU cache hit
    cached_res = engine.translate(samples[0][2], src_lang="eng_Latn", tgt_lang="ind_Latn", beam_size=2)
    assert cached_res.cached is True
    assert cached_res.elapsed_ms == 0.0
    print(f"Cache hit verified: {cached_res.text!r}")
