"""Real end-to-end test: spoken WAV -> Faster-Whisper INT8 -> NLLB-200 600M INT8 -> SRT/TXT."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import AppConfig
from app.pipeline import CaptionEvent, LiveCaptionPipeline, export_to_srt, export_to_txt


def _synthesize_spoken_wav(out_path: Path, text: str) -> None:
    if shutil.which("espeak-ng") is None:
        raise RuntimeError("espeak-ng diperlukan untuk test E2E audio.")
    raw_wav = out_path.with_suffix(".raw.wav")
    subprocess.run(
        ["espeak-ng", "-s", "145", "-w", str(raw_wav), text],
        check=True,
    )
    with wave.open(str(raw_wav), "rb") as src:
        params = src.getparams()
        frames = src.readframes(src.getnframes())
    raw_wav.unlink(missing_ok=True)

    # Pad 0.8s silence before and after so VAD commits cleanly
    pad_samples = int(params.framerate * 0.8) * params.nchannels
    pad_bytes = np.zeros(pad_samples, dtype=np.int16).tobytes()
    with wave.open(str(out_path), "wb") as dst:
        dst.setparams(params)
        dst.writeframes(pad_bytes + frames + pad_bytes)


def test_pipeline_end_to_end_wav_to_indonesian(tmp_path: Path) -> None:
    wav_path = tmp_path / "speech_sample.wav"
    _synthesize_spoken_wav(
        wav_path,
        "Hello everyone, welcome to the live stream. Today we are playing a new game.",
    )

    events: list[CaptionEvent] = []
    errors: list[str] = []
    done = threading.Event()

    pipeline = LiveCaptionPipeline(
        on_caption=events.append,
        on_error=errors.append,
        on_finished=done.set,
    )
    cfg = AppConfig(
        source_lang="en",
        target_lang="ind_Latn",
        whisper_model="tiny",
        cpu_threads=max(2, min(4, os.cpu_count() or 4)),
        nllb_beam_size=2,
        silence_duration_sec=0.45,
        min_speech_sec=0.50,
    )

    pipeline.start_wav_file(wav_path, cfg, realtime=False)
    finished = done.wait(timeout=180.0)
    pipeline.stop()

    assert finished, "Pipeline timed out before completing WAV processing."
    assert not errors, f"Pipeline reported errors: {errors}"
    assert len(events) >= 1, "Expected at least one CaptionEvent from spoken WAV."

    print("\n=== E2E LiveCaptionPipeline Result ===")
    for ev in events:
        print(
            f"[{ev.timestamp}] {ev.src_nllb}->{ev.tgt_nllb} "
            f"(ASR {ev.asr_ms:.0f}ms | NLLB {ev.nllb_ms:.0f}ms)\n"
            f"  SRC: {ev.source_text}\n"
            f"  TGT: {ev.translated_text}"
        )

    combined_src = " ".join(ev.source_text.lower() for ev in events)
    combined_tgt = " ".join(ev.translated_text.lower() for ev in events)
    assert any(w in combined_src for w in ("hello", "welcome", "stream", "game")), combined_src
    assert any(w in combined_tgt for w in ("halo", "selamat", "siaran", "permainan", "bermain", "main", "semua")), combined_tgt

    srt = export_to_srt(events, include_original=True)
    txt = export_to_txt(events, include_original=True)
    assert "-->" in srt
    assert events[0].translated_text in srt
    assert "Asli:" in txt and "Terj:" in txt
