"""CPU-optimized NLLB-200 distilled 600M CTranslate2 INT8 translator engine."""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

logger = logging.getLogger(__name__)

StatusCallback = Callable[[str], None]

DEFAULT_NLLB_REPO = "mijuanlo/nllb-200-distilled-600M-ct2-int8"
FALLBACK_NLLB_REPO = "mydubber-org/nllb-200-distilled-600M-ct2-int8"
REQUIRED_FILES = [
    "config.json",
    "model.bin",
    "sentencepiece.bpe.model",
    "shared_vocabulary.json",
]

_SPECIAL_TOKENS_TO_STRIP = {"<s>", "</s>", "<pad>"}
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？\n])\s*")


@dataclass
class TranslationResult:
    """Result from translating a text segment using NLLB-200."""

    text: str
    src_lang: str
    tgt_lang: str
    elapsed_ms: float
    cached: bool = False


def split_sentences(text: str) -> list[str]:
    """Split multi-sentence text while keeping punctuation attached."""
    cleaned = text.strip()
    if not cleaned:
        return []
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(cleaned) if p and p.strip()]
    return parts if parts else [cleaned]


def _validate_model_dir(model_dir: Path) -> None:
    missing = [name for name in REQUIRED_FILES if not (model_dir / name).is_file()]
    if missing:
        raise FileNotFoundError(
            f"Folder model NLLB-200 tidak lengkap di '{model_dir}'. "
            f"File yang hilang: {', '.join(missing)}"
        )


def resolve_model_dir(
    repo_id: str = DEFAULT_NLLB_REPO,
    local_path: str = "",
    status_callback: StatusCallback | None = None,
) -> str:
    """Locate a valid local NLLB-200 CTranslate2 directory or download it from Hugging Face."""
    local = (local_path or "").strip()
    if local:
        model_path = Path(local).expanduser().resolve()
        _validate_model_dir(model_path)
        return str(model_path)

    from huggingface_hub import snapshot_download

    candidates = [repo_id.strip() or DEFAULT_NLLB_REPO]
    if FALLBACK_NLLB_REPO not in candidates:
        candidates.append(FALLBACK_NLLB_REPO)

    last_exc: Exception | None = None
    for idx, candidate in enumerate(candidates):
        try:
            if status_callback:
                if idx == 0:
                    status_callback(f"Menyiapkan model NLLB-200 ({candidate})...")
                else:
                    status_callback(f"Repo utama gagal, mencoba cadangan ({candidate})...")
            downloaded = snapshot_download(
                repo_id=candidate,
                allow_patterns=REQUIRED_FILES,
            )
            _validate_model_dir(Path(downloaded))
            return str(downloaded)
        except Exception as exc:
            last_exc = exc
            logger.warning("Gagal mengunduh model NLLB-200 dari '%s': %s", candidate, exc)

    raise RuntimeError(
        f"Tidak dapat mengunduh model NLLB-200 distilled 600M INT8. Detail: {last_exc}"
    ) from last_exc


class NllbTranslatorEngine:
    """Thread-safe CTranslate2 INT8 wrapper for NLLB-200 distilled 600M."""

    def __init__(self, cache_size: int = 512) -> None:
        self._translator = None
        self._sp = None
        self._vocab: set[str] = set()
        self._loaded_key: tuple[str, int] | None = None
        self._model_dir: str = ""
        self._cache_size = max(16, int(cache_size))
        self._cache: OrderedDict[tuple[str, str, str], str] = OrderedDict()
        self._lock = threading.Lock()

    @property
    def is_loaded(self) -> bool:
        return self._translator is not None and self._sp is not None

    @property
    def model_dir(self) -> str:
        return self._model_dir

    @property
    def vocab(self) -> set[str]:
        return set(self._vocab)

    def load(
        self,
        repo_id: str = DEFAULT_NLLB_REPO,
        cpu_threads: int = 4,
        local_path: str = "",
        status_callback: StatusCallback | None = None,
    ) -> None:
        """Download (if needed) and load NLLB-200 CTranslate2 INT8 on CPU."""
        threads = max(1, int(cpu_threads))
        resolved_dir = resolve_model_dir(
            repo_id=repo_id,
            local_path=local_path,
            status_callback=status_callback,
        )
        key = (resolved_dir, threads)

        with self._lock:
            if self.is_loaded and self._loaded_key == key:
                return

            if status_callback:
                status_callback("Memuat NLLB-200 distilled 600M (INT8 CPU)...")

            import ctranslate2
            import sentencepiece as spm

            spm_path = str(Path(resolved_dir) / "sentencepiece.bpe.model")
            vocab_path = Path(resolved_dir) / "shared_vocabulary.json"

            sp = spm.SentencePieceProcessor()
            sp.load(spm_path)

            vocab_data = json.loads(vocab_path.read_text(encoding="utf-8"))
            vocab_set = set(vocab_data) if isinstance(vocab_data, list) else set()

            try:
                translator = ctranslate2.Translator(
                    resolved_dir,
                    device="cpu",
                    compute_type="int8",
                    intra_threads=threads,
                    inter_threads=1,
                )
            except ValueError:
                logger.warning("INT8 tidak didukung di CPU ini; fallback ke compute_type='default'.")
                translator = ctranslate2.Translator(
                    resolved_dir,
                    device="cpu",
                    compute_type="default",
                    intra_threads=threads,
                    inter_threads=1,
                )

            self._sp = sp
            self._translator = translator
            self._vocab = vocab_set
            self._model_dir = resolved_dir
            self._loaded_key = key
            self._cache.clear()
            logger.info("NLLB-200 siap: dir=%s, threads=%d, vocab=%d", resolved_dir, threads, len(vocab_set))

    def _validate_lang(self, code: str, role: str) -> str:
        cleaned = (code or "").strip()
        if not cleaned:
            raise ValueError(f"Kode bahasa {role} kosong.")
        if self._vocab and cleaned not in self._vocab:
            raise ValueError(f"Kode bahasa {role} '{cleaned}' tidak ditemukan di vocabulary NLLB-200.")
        return cleaned

    def translate(
        self,
        text: str,
        src_lang: str,
        tgt_lang: str,
        beam_size: int = 2,
    ) -> TranslationResult:
        """Translate text from src_lang to tgt_lang using FLORES-200 codes."""
        cleaned = re.sub(r"\s+", " ", (text or "")).strip()
        src = (src_lang or "").strip()
        tgt = (tgt_lang or "").strip()

        if not cleaned:
            return TranslationResult(text="", src_lang=src, tgt_lang=tgt, elapsed_ms=0.0)

        if src == tgt:
            return TranslationResult(text=cleaned, src_lang=src, tgt_lang=tgt, elapsed_ms=0.0)

        cache_key = (src, tgt, cleaned)

        with self._lock:
            if not self.is_loaded:
                raise RuntimeError("NllbTranslatorEngine belum dimuat. Panggil load() terlebih dahulu.")

            src = self._validate_lang(src, "sumber")
            tgt = self._validate_lang(tgt, "target")

            if cache_key in self._cache:
                self._cache.move_to_end(cache_key)
                return TranslationResult(
                    text=self._cache[cache_key],
                    src_lang=src,
                    tgt_lang=tgt,
                    elapsed_ms=0.0,
                    cached=True,
                )

            sentences = split_sentences(cleaned)
            batch_tokens: list[list[str]] = []
            for sent in sentences:
                pieces = self._sp.encode_as_pieces(sent)[:400]
                if not pieces:
                    continue
                # NLLB format: [src_lang] + subwords + ["</s>"]
                batch_tokens.append([src] + pieces + ["</s>"])

            if not batch_tokens:
                return TranslationResult(text="", src_lang=src, tgt_lang=tgt, elapsed_ms=0.0)

            target_prefix = [[tgt]] * len(batch_tokens)
            t0 = time.perf_counter()
            results = self._translator.translate_batch(
                batch_tokens,
                target_prefix=target_prefix,
                beam_size=max(1, int(beam_size)),
                max_decoding_length=180,
                no_repeat_ngram_size=3,
                repetition_penalty=1.1,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0

            decoded_parts: list[str] = []
            for res in results:
                hyp = list(res.hypotheses[0]) if res.hypotheses else []
                if hyp and hyp[0] == tgt:
                    hyp = hyp[1:]
                hyp = [tok for tok in hyp if tok not in _SPECIAL_TOKENS_TO_STRIP and tok != tgt]
                decoded = self._sp.decode(hyp).strip()
                if decoded:
                    decoded_parts.append(decoded)

            translated = re.sub(r"\s+", " ", " ".join(decoded_parts)).strip()
            self._cache[cache_key] = translated
            self._cache.move_to_end(cache_key)
            while len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)

        return TranslationResult(
            text=translated,
            src_lang=src,
            tgt_lang=tgt,
            elapsed_ms=elapsed_ms,
            cached=False,
        )
