"""CPU-optimized Faster-Whisper INT8 speech-to-text engine."""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable

import numpy as np

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

logger = logging.getLogger(__name__)

StatusCallback = Callable[[str], None]

_HALLUCINATION_SUBSTRINGS = (
    "thank you for watching",
    "thanks for watching",
    "please subscribe",
    "subscribe to my channel",
    "subtitles by",
    "amara.org",
    "mbc뉴스",
    "ご視聴ありがとうございました",
    "チャンネル登録",
    "字幕",
)

_HALLUCINATION_EXACT = {
    "",
    ".",
    "..",
    "...",
    "…",
    "you",
    "thank you",
    "thank you.",
    "thanks",
    "thanks.",
    "bye",
    "bye.",
    "music",
    "[music]",
    "(music)",
    "applause",
    "[applause]",
}

_REPEAT_WORD_RE = re.compile(r"\b(\w+)(?:\s+\1\b){3,}", re.IGNORECASE)
_REPEAT_CHAR_RE = re.compile(r"(.)\1{5,}")


@dataclass
class AsrResult:
    """Result from transcribing a single speech utterance."""

    text: str
    language: str
    language_probability: float
    elapsed_ms: float


def is_hallucination(text: str) -> bool:
    """Detect common Whisper silence hallucinations and repetitive loops."""
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    lower = cleaned.lower()
    if lower in _HALLUCINATION_EXACT:
        return True
    if not re.search(r"[\w\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0e00-\u0e7f\u0600-\u06ff]", cleaned):
        return True
    for phrase in _HALLUCINATION_SUBSTRINGS:
        if phrase in lower:
            return True
    if _REPEAT_WORD_RE.search(lower):
        return True
    if _REPEAT_CHAR_RE.search(lower):
        return True
    return False


class FasterWhisperEngine:
    """Thread-safe Faster-Whisper wrapper configured for CPU INT8 inference."""

    def __init__(self) -> None:
        self._model = None
        self._loaded_key: tuple[str, int] | None = None
        self._lock = threading.Lock()

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load(
        self,
        model_size: str,
        cpu_threads: int,
        status_callback: StatusCallback | None = None,
    ) -> None:
        """Load or reuse a Faster-Whisper INT8 CPU model."""
        key = (model_size.strip(), max(1, int(cpu_threads)))
        with self._lock:
            if self._model is not None and self._loaded_key == key:
                return

            if status_callback:
                status_callback(f"Memuat Faster-Whisper '{key[0]}' (INT8 CPU)...")

            from faster_whisper import WhisperModel

            try:
                model = WhisperModel(
                    key[0],
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=key[1],
                    num_workers=1,
                )
            except ValueError:
                logger.warning("INT8 tidak didukung di CPU ini; fallback ke compute_type='default'.")
                model = WhisperModel(
                    key[0],
                    device="cpu",
                    compute_type="default",
                    cpu_threads=key[1],
                    num_workers=1,
                )

            self._model = model
            self._loaded_key = key
            logger.info("Faster-Whisper siap: model=%s, threads=%d", key[0], key[1])

    def transcribe(
        self,
        audio: np.ndarray,
        language: str | None = None,
        beam_size: int = 1,
    ) -> AsrResult:
        """Transcribe a 16 kHz mono float32 utterance and filter silence hallucinations."""
        if audio is None or audio.size == 0:
            return AsrResult(text="", language="", language_probability=0.0, elapsed_ms=0.0)

        lang_arg = None if (not language or language == "auto") else language.strip()
        audio_f32 = np.ascontiguousarray(audio, dtype=np.float32)

        with self._lock:
            if self._model is None:
                raise RuntimeError("FasterWhisperEngine belum dimuat. Panggil load() terlebih dahulu.")

            t0 = time.perf_counter()
            segments_gen, info = self._model.transcribe(
                audio_f32,
                language=lang_arg,
                beam_size=max(1, int(beam_size)),
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 300, "speech_pad_ms": 150},
                condition_on_previous_text=False,
                no_speech_threshold=0.6,
                log_prob_threshold=-1.0,
                compression_ratio_threshold=2.4,
            )

            parts: list[str] = []
            for seg in segments_gen:
                no_speech = getattr(seg, "no_speech_prob", 0.0) or 0.0
                avg_logprob = getattr(seg, "avg_logprob", 0.0) or 0.0
                if no_speech > 0.78 or avg_logprob < -1.25:
                    continue
                seg_text = (seg.text or "").strip()
                if seg_text:
                    parts.append(seg_text)

            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            detected_lang = str(getattr(info, "language", "") or lang_arg or "")
            lang_prob = float(getattr(info, "language_probability", 0.0) or 0.0)

        joined = re.sub(r"\s+", " ", " ".join(parts)).strip()
        if is_hallucination(joined):
            joined = ""

        return AsrResult(
            text=joined,
            language=detected_lang,
            language_probability=lang_prob,
            elapsed_ms=elapsed_ms,
        )
