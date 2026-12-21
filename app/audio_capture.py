"""Windows WASAPI loopback audio capture and WAV file streaming source."""

from __future__ import annotations

import logging
import sys
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

logger = logging.getLogger(__name__)

TARGET_SAMPLE_RATE = 16000
DEFAULT_LOOPBACK_ID = "default_loopback"

AudioChunkCallback = Callable[[np.ndarray, float], None]


@dataclass
class AudioDevice:
    """Represents a WASAPI loopback or input device."""

    id: str
    name: str
    index: int
    is_loopback: bool
    channels: int
    sample_rate: int
    is_default: bool = False


def compute_rms(samples: np.ndarray) -> float:
    """Compute root-mean-square amplitude of a float32 audio array."""
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))


def _design_lowpass_kernel(src_rate: int, dst_rate: int, num_taps: int = 31) -> np.ndarray:
    """Design a normalized Hamming-windowed sinc low-pass filter kernel."""
    cutoff = 0.45 * float(dst_rate) / float(src_rate)
    half = num_taps // 2
    n = np.arange(-half, half + 1, dtype=np.float64)
    h = np.sinc(2.0 * cutoff * n)
    window = np.hamming(num_taps)
    kernel = h * window
    kernel_sum = kernel.sum()
    if kernel_sum != 0.0:
        kernel /= kernel_sum
    return kernel.astype(np.float64)


def resample_to_16k_mono(audio: np.ndarray, src_rate: int, channels: int = 1) -> np.ndarray:
    """Convert PCM/float audio of arbitrary channels and rate into contiguous 16 kHz mono float32."""
    if audio.size == 0:
        return np.empty(0, dtype=np.float32)

    arr = np.asarray(audio)
    if arr.dtype == np.int16:
        data = arr.astype(np.float32) / 32768.0
    elif arr.dtype == np.int32:
        data = arr.astype(np.float32) / 2147483648.0
    elif arr.dtype == np.uint8:
        data = (arr.astype(np.float32) - 128.0) / 128.0
    else:
        data = arr.astype(np.float32, copy=False)

    if data.ndim == 2:
        mono = data.mean(axis=1, dtype=np.float32)
    elif channels > 1:
        usable = (data.size // channels) * channels
        if usable == 0:
            return np.empty(0, dtype=np.float32)
        mono = data[:usable].reshape(-1, channels).mean(axis=1, dtype=np.float32)
    else:
        mono = data.reshape(-1)

    if src_rate <= 0 or src_rate == TARGET_SAMPLE_RATE or mono.size == 0:
        return np.ascontiguousarray(np.clip(mono, -1.0, 1.0), dtype=np.float32)

    work = mono.astype(np.float64, copy=False)
    if src_rate > TARGET_SAMPLE_RATE:
        kernel = _design_lowpass_kernel(src_rate, TARGET_SAMPLE_RATE, num_taps=31)
        if work.size >= kernel.size:
            work = np.convolve(work, kernel, mode="same")

    dst_len = max(1, int(round(work.size * float(TARGET_SAMPLE_RATE) / float(src_rate))))
    src_positions = np.arange(work.size, dtype=np.float64)
    dst_positions = np.linspace(0.0, float(work.size - 1), num=dst_len, dtype=np.float64)
    resampled = np.interp(dst_positions, src_positions, work)
    return np.ascontiguousarray(np.clip(resampled, -1.0, 1.0), dtype=np.float32)


def _find_default_loopback_info(p, pyaudio_mod) -> dict | None:
    """Resolve the WASAPI loopback device corresponding to Windows default speakers."""
    wasapi_info = p.get_host_api_info_by_type(pyaudio_mod.paWASAPI)
    default_out_idx = wasapi_info.get("defaultOutputDevice", -1)
    if default_out_idx is None or default_out_idx < 0:
        return None
    default_speakers = p.get_device_info_by_index(default_out_idx)
    if default_speakers.get("isLoopbackDevice", False):
        return default_speakers

    target_name = default_speakers.get("name", "")
    loopbacks = list(p.get_loopback_device_info_generator())
    for lb in loopbacks:
        if target_name and target_name in lb.get("name", ""):
            return lb
    return loopbacks[0] if loopbacks else None


def is_wasapi_available() -> bool:
    """Check whether Windows WASAPI loopback capture via PyAudioWPatch is available."""
    if sys.platform != "win32":
        return False
    try:
        import pyaudiowpatch  # noqa: F401

        return True
    except ImportError:
        return False


def list_audio_devices() -> list[AudioDevice]:
    """List Windows WASAPI loopback and microphone devices; returns [] if unavailable."""
    try:
        import pyaudiowpatch as pyaudio
    except ImportError:
        return []

    devices: list[AudioDevice] = []
    p = None
    try:
        p = pyaudio.PyAudio()
        try:
            wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
        except OSError:
            return []

        wasapi_index = wasapi_info["index"]
        default_lb = _find_default_loopback_info(p, pyaudio)
        if default_lb is not None:
            devices.append(
                AudioDevice(
                    id=DEFAULT_LOOPBACK_ID,
                    name=f"Audio Sistem Default (WASAPI Loopback) - {default_lb['name']}",
                    index=int(default_lb["index"]),
                    is_loopback=True,
                    channels=max(1, int(default_lb["maxInputChannels"])),
                    sample_rate=max(8000, int(default_lb["defaultSampleRate"])),
                    is_default=True,
                )
            )

        for lb in p.get_loopback_device_info_generator():
            idx = int(lb["index"])
            if int(lb["maxInputChannels"]) <= 0:
                continue
            devices.append(
                AudioDevice(
                    id=f"index:{idx}",
                    name=f"[Loopback] {lb['name']}",
                    index=idx,
                    is_loopback=True,
                    channels=max(1, int(lb["maxInputChannels"])),
                    sample_rate=max(8000, int(lb["defaultSampleRate"])),
                    is_default=bool(default_lb and idx == int(default_lb["index"])),
                )
            )

        default_in_idx = wasapi_info.get("defaultInputDevice", -1)
        for i in range(p.get_device_count()):
            info = p.get_device_info_by_index(i)
            if info.get("hostApi") != wasapi_index:
                continue
            if info.get("isLoopbackDevice", False):
                continue
            if int(info.get("maxInputChannels", 0)) <= 0:
                continue
            devices.append(
                AudioDevice(
                    id=f"index:{i}",
                    name=f"[Mic] {info['name']}",
                    index=i,
                    is_loopback=False,
                    channels=max(1, int(info["maxInputChannels"])),
                    sample_rate=max(8000, int(info["defaultSampleRate"])),
                    is_default=(i == default_in_idx),
                )
            )
    except Exception as exc:
        logger.warning("Gagal enumerasi perangkat audio WASAPI: %s", exc)
    finally:
        if p is not None:
            try:
                p.terminate()
            except Exception:
                pass
    return devices


class WasapiAudioCapture:
    """Captures audio from a Windows WASAPI loopback or microphone device."""

    def __init__(
        self,
        device_id: str,
        on_chunk: AudioChunkCallback,
        chunk_duration_sec: float = 0.1,
    ) -> None:
        self.device_id = device_id or DEFAULT_LOOPBACK_ID
        self.on_chunk = on_chunk
        self.chunk_duration_sec = chunk_duration_sec
        self._pyaudio = None
        self._stream = None
        self._lock = threading.Lock()
        self._running = False
        self.active_device_name = ""

    def _resolve_device_info(self, p, pyaudio_mod) -> dict:
        if self.device_id == DEFAULT_LOOPBACK_ID:
            info = _find_default_loopback_info(p, pyaudio_mod)
            if info is None:
                raise RuntimeError(
                    "Perangkat WASAPI Loopback default tidak ditemukan. "
                    "Pastikan speaker/headset aktif di Windows."
                )
            return info

        if self.device_id.startswith("index:"):
            idx = int(self.device_id.split(":", 1)[1])
            return p.get_device_info_by_index(idx)

        raise ValueError(f"ID perangkat audio tidak valid: {self.device_id}")

    def start(self) -> str:
        """Open WASAPI stream and begin forwarding 16 kHz mono float32 chunks."""
        try:
            import pyaudiowpatch as pyaudio
        except ImportError as exc:
            raise RuntimeError(
                "PyAudioWPatch belum terpasang. Library ini diperlukan untuk menangkap "
                "audio sistem (WASAPI Loopback) di Windows."
            ) from exc

        with self._lock:
            if self._running:
                return self.active_device_name

            p = pyaudio.PyAudio()
            try:
                dev = self._resolve_device_info(p, pyaudio)
                dev_index = int(dev["index"])
                channels = max(1, int(dev["maxInputChannels"]))
                sample_rate = max(8000, int(dev["defaultSampleRate"]))
                frames_per_buffer = max(256, int(sample_rate * self.chunk_duration_sec))
                self.active_device_name = str(dev.get("name", f"Device {dev_index}"))

                stream = None
                chosen_fmt = pyaudio.paInt16
                np_dtype = np.int16
                for fmt, dtype in ((pyaudio.paInt16, np.int16), (pyaudio.paFloat32, np.float32)):
                    try:
                        def _make_callback(dtype_val):
                            def _callback(in_data, frame_count, time_info, status):
                                if self._running and in_data:
                                    try:
                                        buf = np.frombuffer(in_data, dtype=dtype_val)
                                        mono_16k = resample_to_16k_mono(buf, sample_rate, channels)
                                        if mono_16k.size > 0:
                                            self.on_chunk(mono_16k, compute_rms(mono_16k))
                                    except Exception:
                                        logger.exception("Kesalahan di callback audio WASAPI")
                                return (None, pyaudio.paContinue)

                            return _callback

                        stream = p.open(
                            format=fmt,
                            channels=channels,
                            rate=sample_rate,
                            frames_per_buffer=frames_per_buffer,
                            input=True,
                            input_device_index=dev_index,
                            stream_callback=_make_callback(dtype),
                        )
                        chosen_fmt = fmt
                        np_dtype = dtype
                        break
                    except OSError:
                        if stream is not None:
                            try:
                                stream.close()
                            except Exception:
                                pass
                            stream = None
                if stream is None:
                    raise RuntimeError(
                        f"Tidak bisa membuka stream audio untuk '{self.active_device_name}'."
                    )

                logger.info(
                    "WASAPI aktif: %s (%d Hz, %d ch, fmt=%s, dtype=%s)",
                    self.active_device_name,
                    sample_rate,
                    channels,
                    chosen_fmt,
                    np_dtype.__name__,
                )
                self._pyaudio = p
                self._stream = stream
                self._running = True
                stream.start_stream()
                return self.active_device_name
            except Exception:
                try:
                    p.terminate()
                except Exception:
                    pass
                raise

    def stop(self) -> None:
        """Stop stream cleanly and release PortAudio resources."""
        with self._lock:
            self._running = False
            stream = self._stream
            p = self._pyaudio
            self._stream = None
            self._pyaudio = None

        if stream is not None:
            try:
                if stream.is_active():
                    stream.stop_stream()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        if p is not None:
            try:
                p.terminate()
            except Exception:
                pass


def load_wav_as_16k_mono(wav_path: str | Path) -> np.ndarray:
    """Read an 8/16/32-bit PCM WAV file and convert it to 16 kHz mono float32."""
    path = Path(wav_path)
    with wave.open(str(path), "rb") as wf:
        channels = wf.getnchannels()
        sample_width = wf.getsampwidth()
        sample_rate = wf.getframerate()
        raw_frames = wf.readframes(wf.getnframes())

    if sample_width == 1:
        samples = np.frombuffer(raw_frames, dtype=np.uint8)
    elif sample_width == 2:
        samples = np.frombuffer(raw_frames, dtype=np.int16)
    elif sample_width == 4:
        samples = np.frombuffer(raw_frames, dtype=np.int32)
    else:
        raise ValueError(f"Format WAV {sample_width * 8}-bit belum didukung.")

    return resample_to_16k_mono(samples, sample_rate, channels)


class FileAudioSource:
    """Streams a WAV file in 100ms chunks using the same callback interface as WASAPI capture."""

    def __init__(
        self,
        wav_path: str | Path,
        on_chunk: AudioChunkCallback,
        on_eof: Callable[[], None] | None = None,
        realtime: bool = True,
        chunk_duration_sec: float = 0.1,
    ) -> None:
        self.wav_path = Path(wav_path)
        self.on_chunk = on_chunk
        self.on_eof = on_eof
        self.realtime = realtime
        self.chunk_duration_sec = max(0.02, chunk_duration_sec)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> str:
        """Load the WAV file and start streaming in a background thread."""
        audio_16k = load_wav_as_16k_mono(self.wav_path)
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            args=(audio_16k,),
            name="FileAudioSource",
            daemon=True,
        )
        self._thread.start()
        return self.wav_path.name

    def _run(self, audio_16k: np.ndarray) -> None:
        chunk_len = max(160, int(TARGET_SAMPLE_RATE * self.chunk_duration_sec))
        pos = 0
        total = audio_16k.size
        while pos < total and not self._stop_event.is_set():
            chunk = audio_16k[pos : pos + chunk_len]
            pos += chunk_len
            self.on_chunk(chunk, compute_rms(chunk))
            if self.realtime:
                self._stop_event.wait(self.chunk_duration_sec)

        # Trailing silence to commit last utterance
        if not self._stop_event.is_set():
            silence_chunk = np.zeros(int(TARGET_SAMPLE_RATE * 0.6), dtype=np.float32)
            self.on_chunk(silence_chunk, 0.0)
            if self.on_eof is not None:
                self.on_eof()

    def stop(self) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._thread = None
