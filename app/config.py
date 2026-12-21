"""Application configuration and JSON persistence."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "settings.json"


def default_cpu_threads() -> int:
    """Choose a balanced default thread count for CPU inference alongside video playback."""
    return max(2, min(6, (os.cpu_count() or 4) // 2))


@dataclass
class AppConfig:
    """Persistent user settings for NLLB-200 Live Caption."""

    # Language & model settings
    source_lang: str = "auto"
    source_nllb_fallback: str = "eng_Latn"
    target_lang: str = "ind_Latn"
    whisper_model: str = "base"
    nllb_repo_id: str = "mijuanlo/nllb-200-distilled-600M-ct2-int8"
    nllb_local_path: str = ""

    # Audio & VAD settings
    audio_device_id: str = "default_loopback"
    energy_threshold: float = 0.010
    silence_duration_sec: float = 0.45
    min_speech_sec: float = 0.55
    max_chunk_sec: float = 4.0

    # CPU / inference settings
    cpu_threads: int = 0
    whisper_beam_size: int = 1
    nllb_beam_size: int = 2
    max_queue_size: int = 2

    # Overlay settings
    overlay_visible: bool = True
    overlay_locked: bool = False
    overlay_x: int = -1
    overlay_y: int = -1
    overlay_width: int = 920
    overlay_height: int = 170
    font_size: int = 24
    bg_opacity: int = 72
    text_color: str = "#FFFFFF"
    source_text_color: str = "#CBD5E1"
    show_original: bool = True
    max_lines: int = 2
    auto_clear_sec: float = 7.0

    def __post_init__(self) -> None:
        if self.cpu_threads <= 0:
            self.cpu_threads = default_cpu_threads()
        self.energy_threshold = max(0.001, min(0.20, float(self.energy_threshold)))
        self.silence_duration_sec = max(0.20, min(3.0, float(self.silence_duration_sec)))
        self.min_speech_sec = max(0.20, min(2.0, float(self.min_speech_sec)))
        self.max_chunk_sec = max(1.5, min(12.0, float(self.max_chunk_sec)))
        self.whisper_beam_size = max(1, min(5, int(self.whisper_beam_size)))
        self.nllb_beam_size = max(1, min(5, int(self.nllb_beam_size)))
        self.max_queue_size = max(1, min(10, int(self.max_queue_size)))
        self.overlay_width = max(320, int(self.overlay_width))
        self.overlay_height = max(80, int(self.overlay_height))
        self.font_size = max(12, min(60, int(self.font_size)))
        self.bg_opacity = max(0, min(95, int(self.bg_opacity)))
        self.max_lines = max(1, min(6, int(self.max_lines)))
        self.auto_clear_sec = max(0.0, min(60.0, float(self.auto_clear_sec)))

    def copy(self) -> "AppConfig":
        return AppConfig(**asdict(self))


def load_config(path: str | Path | None = None) -> AppConfig:
    """Load AppConfig from JSON, ignoring unknown keys and falling back to defaults."""
    cfg_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if not cfg_path.exists():
        return AppConfig()
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return AppConfig()
        valid_keys = {f.name for f in fields(AppConfig)}
        filtered = {k: v for k, v in raw.items() if k in valid_keys}
        return AppConfig(**filtered)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return AppConfig()


def save_config(cfg: AppConfig, path: str | Path | None = None) -> Path:
    """Persist AppConfig to JSON atomically."""
    cfg_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = cfg_path.with_suffix(cfg_path.suffix + ".tmp")
    tmp_path.write_text(
        json.dumps(asdict(cfg), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    tmp_path.replace(cfg_path)
    return cfg_path
