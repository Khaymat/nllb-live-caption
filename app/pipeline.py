"""Thread-safe live captioning pipeline decoupling audio, ASR, and NLLB-200 from Qt."""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import numpy as np

from app.asr_engine import FasterWhisperEngine
from app.audio_capture import FileAudioSource, WasapiAudioCapture
from app.config import AppConfig
from app.languages import whisper_to_nllb
from app.translator_engine import NllbTranslatorEngine, TranslationResult
from app.vad_segmenter import StreamingVadSegmenter

logger = logging.getLogger(__name__)


@dataclass
class CaptionEvent:
    """Single translated live caption entry."""

    index: int
    timestamp: str
    start_sec: float
    end_sec: float
    source_text: str
    translated_text: str
    src_nllb: str
    tgt_nllb: str
    detected_whisper_lang: str
    asr_ms: float
    nllb_ms: float


def _format_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000.0)))
    hours = ms_total // 3_600_000
    ms_total %= 3_600_000
    minutes = ms_total // 60_000
    ms_total %= 60_000
    secs = ms_total // 1000
    millis = ms_total % 1000
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def export_to_srt(events: list[CaptionEvent], include_original: bool = False) -> str:
    """Export caption events as a valid, monotonically non-overlapping SubRip (.srt) string."""
    blocks: list[str] = []
    prev_end = 0.0
    for seq, ev in enumerate(events, start=1):
        start = max(prev_end, float(ev.start_sec))
        duration = max(1.5, min(6.0, float(ev.end_sec) - float(ev.start_sec)))
        end = start + duration
        prev_end = end

        lines = [str(seq), f"{_format_srt_time(start)} --> {_format_srt_time(end)}"]
        if include_original and ev.source_text:
            lines.append(ev.source_text)
        lines.append(ev.translated_text or ev.source_text)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def export_to_txt(events: list[CaptionEvent], include_original: bool = True) -> str:
    """Export caption events as a readable plain-text transcript."""
    lines: list[str] = []
    for ev in events:
        if include_original and ev.source_text:
            lines.append(f"[{ev.timestamp}] ({ev.src_nllb} -> {ev.tgt_nllb})")
            lines.append(f"  Asli: {ev.source_text}")
            lines.append(f"  Terj: {ev.translated_text}")
        else:
            lines.append(f"[{ev.timestamp}] {ev.translated_text}")
    return "\n".join(lines) + ("\n" if lines else "")


class LiveCaptionPipeline:
    """Coordinates audio capture, VAD segmentation, Faster-Whisper ASR, and NLLB-200 MT."""

    def __init__(
        self,
        *,
        on_caption: Callable[[CaptionEvent], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        on_level: Callable[[float], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_latency_drop: Callable[[int], None] | None = None,
        on_finished: Callable[[], None] | None = None,
    ) -> None:
        self.on_caption = on_caption
        self.on_status = on_status
        self.on_level = on_level
        self.on_error = on_error
        self.on_latency_drop = on_latency_drop
        self.on_finished = on_finished

        self.asr_engine = FasterWhisperEngine()
        self.translator_engine = NllbTranslatorEngine()

        self._config_lock = threading.Lock()
        self._config: AppConfig = AppConfig()

        self._state_lock = threading.Lock()
        self._running = False
        self._stop_event = threading.Event()
        self._eof_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._audio_source: WasapiAudioCapture | FileAudioSource | None = None

        self._queue_cond = threading.Condition()
        self._utterance_queue: deque[tuple[np.ndarray, float]] = deque(maxlen=2)
        self._dropped_count = 0

        self._segmenter = StreamingVadSegmenter()
        self._session_start_mono = 0.0
        self._caption_index = 0
        self._last_confident_nllb = "eng_Latn"
        self._drop_on_overflow = True

    @property
    def is_running(self) -> bool:
        with self._state_lock:
            return self._running

    def _emit_status(self, message: str) -> None:
        if self.on_status:
            self.on_status(message)

    def _emit_error(self, message: str) -> None:
        if self.on_error:
            self.on_error(message)

    def update_config(self, cfg: AppConfig) -> None:
        """Hot-update runtime settings without restarting live capture."""
        with self._config_lock:
            self._config = cfg.copy()
        self._segmenter.update_params(
            energy_threshold=cfg.energy_threshold,
            silence_duration_sec=cfg.silence_duration_sec,
            min_speech_sec=cfg.min_speech_sec,
            max_chunk_sec=cfg.max_chunk_sec,
        )
        with self._queue_cond:
            if self._utterance_queue.maxlen != cfg.max_queue_size:
                existing = list(self._utterance_queue)[-cfg.max_queue_size :]
                self._utterance_queue = deque(existing, maxlen=cfg.max_queue_size)

    def start_live(self, cfg: AppConfig) -> None:
        """Start real-time captioning from the configured Windows WASAPI audio device."""
        self._start_session(cfg, wav_path=None, realtime=True)

    def start_wav_file(
        self,
        wav_path: str | Path,
        cfg: AppConfig,
        realtime: bool = True,
    ) -> None:
        """Run the full pipeline against a WAV file for testing without WASAPI."""
        self._start_session(cfg, wav_path=Path(wav_path), realtime=realtime)

    def _start_session(
        self,
        cfg: AppConfig,
        *,
        wav_path: Path | None,
        realtime: bool,
    ) -> None:
        self.stop()

        with self._state_lock:
            self._config = cfg.copy()
            self._running = True
            self._stop_event.clear()
            self._eof_event.clear()
            self._caption_index = 0
            self._dropped_count = 0
            self._drop_on_overflow = wav_path is None or realtime
            self._last_confident_nllb = cfg.source_nllb_fallback or "eng_Latn"
            queue_len = max(1, cfg.max_queue_size) if self._drop_on_overflow else 64
            self._utterance_queue = deque(maxlen=queue_len)

        self._segmenter = StreamingVadSegmenter(
            energy_threshold=cfg.energy_threshold,
            silence_duration_sec=cfg.silence_duration_sec,
            min_speech_sec=cfg.min_speech_sec,
            max_chunk_sec=cfg.max_chunk_sec,
        )
        self._session_start_mono = time.monotonic()

        self._worker_thread = threading.Thread(
            target=self._run_worker,
            args=(wav_path, realtime),
            name="LiveCaptionWorker",
            daemon=True,
        )
        self._worker_thread.start()

    def _enqueue_utterance(self, audio: np.ndarray) -> None:
        end_offset = max(0.0, time.monotonic() - self._session_start_mono)
        with self._queue_cond:
            if self._utterance_queue.maxlen is not None and len(self._utterance_queue) >= self._utterance_queue.maxlen:
                if self._drop_on_overflow:
                    self._utterance_queue.popleft()
                    self._dropped_count += 1
                    dropped_total = self._dropped_count
                else:
                    # Preserve every utterance in non-realtime WAV test mode
                    new_max = self._utterance_queue.maxlen + 16
                    self._utterance_queue = deque(self._utterance_queue, maxlen=new_max)
                    dropped_total = 0
            else:
                dropped_total = 0
            self._utterance_queue.append((audio, end_offset))
            self._queue_cond.notify()

        if dropped_total > 0 and self.on_latency_drop:
            self.on_latency_drop(dropped_total)

    def _handle_audio_chunk(self, chunk: np.ndarray, rms: float) -> None:
        if self._stop_event.is_set():
            return
        if self.on_level:
            self.on_level(rms)
        utterances = self._segmenter.push(chunk)
        for utt in utterances:
            self._enqueue_utterance(utt)

    def _handle_audio_eof(self) -> None:
        tail = self._segmenter.flush()
        if tail is not None:
            self._enqueue_utterance(tail)
        with self._queue_cond:
            self._eof_event.set()
            self._queue_cond.notify_all()

    def _resolve_source_nllb(self, cfg: AppConfig, detected_whisper_lang: str, prob: float) -> str:
        if cfg.source_lang and cfg.source_lang != "auto":
            return whisper_to_nllb(cfg.source_lang, fallback=cfg.source_nllb_fallback)
        if detected_whisper_lang:
            mapped = whisper_to_nllb(detected_whisper_lang, fallback=self._last_confident_nllb)
            if prob >= 0.55:
                self._last_confident_nllb = mapped
                return mapped
            return self._last_confident_nllb
        return self._last_confident_nllb

    def _process_utterance(self, audio: np.ndarray, end_offset: float) -> None:
        with self._config_lock:
            cfg = self._config.copy()

        duration_sec = float(audio.size) / 16000.0
        asr_res = self.asr_engine.transcribe(
            audio,
            language=cfg.source_lang,
            beam_size=cfg.whisper_beam_size,
        )
        if not asr_res.text or self._stop_event.is_set():
            return

        src_nllb = self._resolve_source_nllb(cfg, asr_res.language, asr_res.language_probability)
        tgt_nllb = cfg.target_lang

        trans_res = self.translator_engine.translate(
            asr_res.text,
            src_lang=src_nllb,
            tgt_lang=tgt_nllb,
            beam_size=cfg.nllb_beam_size,
        )
        if self._stop_event.is_set():
            return

        self._caption_index += 1
        start_offset = max(0.0, end_offset - duration_sec)
        event = CaptionEvent(
            index=self._caption_index,
            timestamp=datetime.now().strftime("%H:%M:%S"),
            start_sec=start_offset,
            end_sec=max(start_offset + 1.5, end_offset),
            source_text=asr_res.text,
            translated_text=trans_res.text or asr_res.text,
            src_nllb=src_nllb,
            tgt_nllb=tgt_nllb,
            detected_whisper_lang=asr_res.language,
            asr_ms=asr_res.elapsed_ms,
            nllb_ms=trans_res.elapsed_ms,
        )
        self._emit_status(
            f"Live • ASR {asr_res.elapsed_ms:.0f}ms | NLLB {trans_res.elapsed_ms:.0f}ms"
            + (" (cache)" if trans_res.cached else "")
        )
        if self.on_caption:
            self.on_caption(event)

    def _run_worker(self, wav_path: Path | None, realtime: bool) -> None:
        try:
            with self._config_lock:
                cfg = self._config.copy()

            self.asr_engine.load(
                model_size=cfg.whisper_model,
                cpu_threads=cfg.cpu_threads,
                status_callback=self._emit_status,
            )
            if self._stop_event.is_set():
                return

            self.translator_engine.load(
                repo_id=cfg.nllb_repo_id,
                cpu_threads=cfg.cpu_threads,
                local_path=cfg.nllb_local_path,
                status_callback=self._emit_status,
            )
            if self._stop_event.is_set():
                return

            if wav_path is not None:
                source: WasapiAudioCapture | FileAudioSource = FileAudioSource(
                    wav_path,
                    on_chunk=self._handle_audio_chunk,
                    on_eof=self._handle_audio_eof,
                    realtime=realtime,
                )
            else:
                source = WasapiAudioCapture(
                    device_id=cfg.audio_device_id,
                    on_chunk=self._handle_audio_chunk,
                )

            self._audio_source = source
            device_name = source.start()
            self._emit_status(f"Live • Mendengarkan: {device_name}")

            while not self._stop_event.is_set():
                item: tuple[np.ndarray, float] | None = None
                with self._queue_cond:
                    if not self._utterance_queue:
                        if self._eof_event.is_set():
                            break
                        self._queue_cond.wait(timeout=0.1)
                    if self._utterance_queue:
                        item = self._utterance_queue.popleft()

                if item is None:
                    # Flush speech when WASAPI pauses callbacks on silence
                    timed_out = self._segmenter.check_timeout()
                    if timed_out is not None:
                        self._enqueue_utterance(timed_out)
                    continue

                self._process_utterance(item[0], item[1])

            if self._eof_event.is_set() and not self._stop_event.is_set():
                self._emit_status("Selesai memproses file audio.")
        except Exception as exc:
            logger.exception("Pipeline berhenti karena error")
            self._emit_error(str(exc))
            self._emit_status("Error")
        finally:
            source = self._audio_source
            self._audio_source = None
            if source is not None:
                try:
                    source.stop()
                except Exception:
                    pass
            with self._state_lock:
                self._running = False
            if self.on_level:
                self.on_level(0.0)
            if self.on_finished:
                self.on_finished()

    def stop(self) -> None:
        """Stop capture and worker thread cleanly with zero orphan threads."""
        self._stop_event.set()
        source = self._audio_source
        if source is not None:
            try:
                source.stop()
            except Exception:
                pass
        with self._queue_cond:
            self._queue_cond.notify_all()

        thread = self._worker_thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=8.0)
        self._worker_thread = None

        with self._state_lock:
            self._running = False

    def translate_text_once(
        self,
        text: str,
        src_nllb: str,
        tgt_nllb: str,
        cfg: AppConfig,
        status_callback: Callable[[str], None] | None = None,
    ) -> TranslationResult:
        """Load NLLB-200 alone (without Whisper) and translate a single test sentence."""
        self.translator_engine.load(
            repo_id=cfg.nllb_repo_id,
            cpu_threads=cfg.cpu_threads,
            local_path=cfg.nllb_local_path,
            status_callback=status_callback,
        )
        return self.translator_engine.translate(
            text=text,
            src_lang=src_nllb,
            tgt_lang=tgt_nllb,
            beam_size=cfg.nllb_beam_size,
        )
