"""Tests for anti-aliased audio resampling and streaming VAD segmentation."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.audio_capture import TARGET_SAMPLE_RATE, resample_to_16k_mono
from app.vad_segmenter import StreamingVadSegmenter


def _sine_wave(freq: float, duration_sec: float, rate: int, amp: float = 0.25) -> np.ndarray:
    t = np.arange(int(round(duration_sec * rate)), dtype=np.float64) / float(rate)
    return (amp * np.sin(2.0 * np.pi * freq * t)).astype(np.float32)


def test_resample_48k_stereo_int16() -> None:
    mono_f32 = _sine_wave(440.0, 1.0, 48000, amp=0.5)
    stereo_i16 = np.column_stack([mono_f32, mono_f32]).reshape(-1)
    stereo_i16 = (stereo_i16 * 32767.0).astype(np.int16)

    out = resample_to_16k_mono(stereo_i16, src_rate=48000, channels=2)
    assert out.dtype == np.float32
    assert out.ndim == 1
    assert out.flags["C_CONTIGUOUS"]
    assert abs(out.size - TARGET_SAMPLE_RATE) <= 2
    assert float(np.max(np.abs(out))) <= 1.0


def test_resample_44100_stereo_and_6ch() -> None:
    mono_44k = _sine_wave(300.0, 0.5, 44100, amp=0.4)
    stereo_44k = np.column_stack([mono_44k, mono_44k]).reshape(-1)
    out_44k = resample_to_16k_mono(stereo_44k, src_rate=44100, channels=2)
    assert abs(out_44k.size - 8000) <= 5

    mono_48k = _sine_wave(250.0, 0.5, 48000, amp=0.3)
    six_ch = np.tile(mono_48k[:, None], (1, 6)).reshape(-1)
    out_6ch = resample_to_16k_mono(six_ch, src_rate=48000, channels=6)
    assert abs(out_6ch.size - 8000) <= 5

    # 16 kHz mono passthrough
    mono_16k = _sine_wave(440.0, 0.25, 16000, amp=0.2)
    out_16k = resample_to_16k_mono(mono_16k, src_rate=16000, channels=1)
    assert out_16k.size == mono_16k.size
    assert np.allclose(out_16k, mono_16k, atol=1e-5)


def test_vad_preroll_and_silence_commit() -> None:
    vad = StreamingVadSegmenter(
        energy_threshold=0.015,
        silence_duration_sec=0.40,
        min_speech_sec=0.50,
        max_chunk_sec=4.0,
        pre_roll_sec=0.25,
    )
    silence = np.zeros(16000, dtype=np.float32)  # 1.0s silence
    speech = _sine_wave(300.0, 0.8, 16000, amp=0.2)
    tail_silence = np.zeros(8000, dtype=np.float32)  # 0.5s silence

    assert vad.push(silence, now=0.0) == []
    assert vad.push(speech, now=1.0) == []
    emitted = vad.push(tail_silence, now=1.8)
    assert len(emitted) == 1
    # Should include pre-roll (~0.25s) + speech (0.8s) + trailing silence (~0.40s)
    dur_sec = emitted[0].size / 16000.0
    assert 1.30 <= dur_sec <= 1.60


def test_vad_rejects_short_noise_pop() -> None:
    vad = StreamingVadSegmenter(
        energy_threshold=0.015,
        silence_duration_sec=0.35,
        min_speech_sec=0.60,
        pre_roll_sec=0.10,
    )
    pop = _sine_wave(500.0, 0.15, 16000, amp=0.3)
    silence = np.zeros(8000, dtype=np.float32)
    assert vad.push(pop, now=0.0) == []
    assert vad.push(silence, now=0.2) == []


def test_vad_max_chunk_splits_at_micro_pause() -> None:
    vad = StreamingVadSegmenter(
        energy_threshold=0.015,
        silence_duration_sec=0.50,
        min_speech_sec=0.50,
        max_chunk_sec=3.0,
        pre_roll_sec=0.10,
        split_search_window_sec=0.80,
        split_overlap_sec=0.10,
    )
    part1 = _sine_wave(300.0, 2.5, 16000, amp=0.25)
    micro_pause = np.zeros(1600, dtype=np.float32)  # 0.10s quiet valley inside search window
    part2 = _sine_wave(320.0, 0.6, 16000, amp=0.25)
    stream = np.concatenate([part1, micro_pause, part2])

    emitted: list[np.ndarray] = []
    for i in range(0, stream.size, 1600):
        emitted.extend(vad.push(stream[i : i + 1600], now=i / 16000.0))

    assert len(emitted) == 1
    assert 2.2 <= emitted[0].size / 16000.0 <= 2.9


def test_vad_check_timeout_flushes_wasapi_silence() -> None:
    vad = StreamingVadSegmenter(
        energy_threshold=0.015,
        silence_duration_sec=0.45,
        min_speech_sec=0.50,
        pre_roll_sec=0.10,
    )
    speech = _sine_wave(350.0, 0.8, 16000, amp=0.25)
    assert vad.push(speech, now=10.0) == []
    # Not timed out yet
    assert vad.check_timeout(now=10.2) is None
    # Flush after silence timeout
    flushed = vad.check_timeout(now=10.5)
    assert flushed is not None
    assert flushed.size >= int(0.8 * 16000)
    assert vad.check_timeout(now=12.0) is None
