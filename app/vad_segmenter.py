"""Low-latency streaming energy-based VAD utterance segmenter."""

from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np


def _frame_rms(samples: np.ndarray) -> float:
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))


class StreamingVadSegmenter:
    """Segments 16 kHz mono float32 audio into speech utterances with pre-roll and silence flush."""

    def __init__(
        self,
        sample_rate: int = 16000,
        energy_threshold: float = 0.010,
        silence_duration_sec: float = 0.45,
        min_speech_sec: float = 0.55,
        max_chunk_sec: float = 4.0,
        pre_roll_sec: float = 0.25,
        frame_duration_sec: float = 0.05,
        split_search_window_sec: float = 0.8,
        split_overlap_sec: float = 0.15,
    ) -> None:
        self.sample_rate = sample_rate
        self.frame_samples = max(160, int(round(sample_rate * frame_duration_sec)))
        self.energy_threshold = float(energy_threshold)
        self.silence_duration_sec = float(silence_duration_sec)
        self.min_speech_sec = float(min_speech_sec)
        self.max_chunk_sec = float(max_chunk_sec)
        self.pre_roll_sec = float(pre_roll_sec)
        self.split_search_window_sec = float(split_search_window_sec)
        self.split_overlap_sec = float(split_overlap_sec)

        self._lock = threading.Lock()
        self._pre_roll: deque[np.ndarray] = deque()
        self._pre_roll_samples = 0
        self._pending_remainder = np.empty(0, dtype=np.float32)

        self._speech_frames: list[np.ndarray] = []
        self._speech_samples = 0
        self._silence_samples = 0
        self._in_speech = False
        self._last_speech_wall_time: float | None = None

    @property
    def _pre_roll_max_samples(self) -> int:
        return int(round(self.sample_rate * self.pre_roll_sec))

    @property
    def _silence_max_samples(self) -> int:
        return int(round(self.sample_rate * self.silence_duration_sec))

    @property
    def _min_speech_samples(self) -> int:
        return int(round(self.sample_rate * self.min_speech_sec))

    @property
    def _max_chunk_samples(self) -> int:
        return int(round(self.sample_rate * self.max_chunk_sec))

    def update_params(
        self,
        *,
        energy_threshold: float | None = None,
        silence_duration_sec: float | None = None,
        min_speech_sec: float | None = None,
        max_chunk_sec: float | None = None,
    ) -> None:
        """Hot-update VAD tuning parameters thread-safely."""
        with self._lock:
            if energy_threshold is not None:
                self.energy_threshold = max(0.001, float(energy_threshold))
            if silence_duration_sec is not None:
                self.silence_duration_sec = max(0.20, float(silence_duration_sec))
            if min_speech_sec is not None:
                self.min_speech_sec = max(0.20, float(min_speech_sec))
            if max_chunk_sec is not None:
                self.max_chunk_sec = max(1.5, float(max_chunk_sec))

    def reset(self) -> None:
        """Clear all buffered audio and state."""
        with self._lock:
            self._pre_roll.clear()
            self._pre_roll_samples = 0
            self._pending_remainder = np.empty(0, dtype=np.float32)
            self._reset_speech_locked()

    def _reset_speech_locked(self) -> None:
        self._speech_frames.clear()
        self._speech_samples = 0
        self._silence_samples = 0
        self._in_speech = False
        self._last_speech_wall_time = None

    def _push_pre_roll_locked(self, frame: np.ndarray) -> None:
        self._pre_roll.append(frame)
        self._pre_roll_samples += frame.size
        max_pre = self._pre_roll_max_samples
        while self._pre_roll and self._pre_roll_samples > max_pre:
            dropped = self._pre_roll.popleft()
            self._pre_roll_samples -= dropped.size

    def _emit_if_long_enough_locked(self) -> np.ndarray | None:
        if not self._speech_frames:
            self._reset_speech_locked()
            return None
        if self._speech_samples < self._min_speech_samples:
            self._reset_speech_locked()
            return None
        utterance = np.ascontiguousarray(np.concatenate(self._speech_frames), dtype=np.float32)
        self._reset_speech_locked()
        return utterance

    def _split_at_lowest_energy_locked(self, now: float) -> np.ndarray:
        """Split a long continuous utterance at the quietest micro-pause in its tail window."""
        audio = np.concatenate(self._speech_frames)
        total = audio.size
        window_len = min(total // 2, int(round(self.sample_rate * self.split_search_window_sec)))
        step = self.frame_samples

        if window_len >= step * 2:
            search_start = max(step, total - window_len)
            best_idx = total - step
            best_rms = float("inf")
            for start in range(search_start, total - step + 1, step):
                rms = _frame_rms(audio[start : start + step])
                if rms < best_rms:
                    best_rms = rms
                    best_idx = start + step // 2
        else:
            best_idx = total

        head = np.ascontiguousarray(audio[:best_idx], dtype=np.float32)
        overlap = int(round(self.sample_rate * self.split_overlap_sec))
        tail_start = max(0, best_idx - overlap)
        tail = np.ascontiguousarray(audio[tail_start:], dtype=np.float32)

        self._speech_frames = [tail] if tail.size > 0 else []
        self._speech_samples = tail.size
        self._silence_samples = 0
        self._in_speech = tail.size > 0
        self._last_speech_wall_time = now if self._in_speech else None
        return head

    def push(self, chunk: np.ndarray, now: float | None = None) -> list[np.ndarray]:
        """Ingest a 16 kHz mono float32 chunk and return any completed utterances."""
        if chunk is None or chunk.size == 0:
            return []

        ts = time.monotonic() if now is None else float(now)
        samples = np.asarray(chunk, dtype=np.float32).reshape(-1)
        emitted: list[np.ndarray] = []

        with self._lock:
            if self._pending_remainder.size > 0:
                samples = np.concatenate([self._pending_remainder, samples])
                self._pending_remainder = np.empty(0, dtype=np.float32)

            frame_size = self.frame_samples
            usable = (samples.size // frame_size) * frame_size
            if usable < samples.size:
                self._pending_remainder = samples[usable:].copy()

            for offset in range(0, usable, frame_size):
                frame = samples[offset : offset + frame_size]
                rms = _frame_rms(frame)
                is_voice = rms >= self.energy_threshold

                if not self._in_speech:
                    if is_voice:
                        self._in_speech = True
                        self._speech_frames = list(self._pre_roll)
                        self._speech_samples = sum(f.size for f in self._speech_frames)
                        self._pre_roll.clear()
                        self._pre_roll_samples = 0
                        self._speech_frames.append(frame)
                        self._speech_samples += frame.size
                        self._silence_samples = 0
                        self._last_speech_wall_time = ts
                    else:
                        self._push_pre_roll_locked(frame)
                else:
                    self._speech_frames.append(frame)
                    self._speech_samples += frame.size

                    if is_voice:
                        self._silence_samples = 0
                        self._last_speech_wall_time = ts
                    else:
                        self._silence_samples += frame.size
                        if self._silence_samples >= self._silence_max_samples:
                            utt = self._emit_if_long_enough_locked()
                            if utt is not None:
                                emitted.append(utt)
                            continue

                    if self._speech_samples >= self._max_chunk_samples:
                        emitted.append(self._split_at_lowest_energy_locked(ts))

        return emitted

    def check_timeout(self, now: float | None = None) -> np.ndarray | None:
        """Flush speech if silence timeout elapsed without new voice energy."""
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            if not self._in_speech or self._last_speech_wall_time is None:
                return None
            if (ts - self._last_speech_wall_time) >= self.silence_duration_sec:
                return self._emit_if_long_enough_locked()
            return None

    def flush(self) -> np.ndarray | None:
        """Force-emit any buffered speech (e.g. on stop or EOF)."""
        with self._lock:
            if self._in_speech and self._pending_remainder.size > 0:
                self._speech_frames.append(self._pending_remainder)
                self._speech_samples += self._pending_remainder.size
            self._pending_remainder = np.empty(0, dtype=np.float32)
            return self._emit_if_long_enough_locked()
