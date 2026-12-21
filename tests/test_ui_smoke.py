"""Offscreen PySide6 smoke test for MainWindow, CaptionOverlayWindow, and AppConfig persistence."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from app.config import AppConfig, load_config, save_config
from app.ui.main_window import MainWindow
from app.ui.styles import DARK_STYLESHEET


def test_ui_smoke_and_config_persistence(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_STYLESHEET)

    cfg_path = tmp_path / "settings.json"
    initial = AppConfig(target_lang="ind_Latn", font_size=26, bg_opacity=68, overlay_locked=False)
    save_config(initial, cfg_path)

    # Corrupt unknown key tolerance
    reloaded = load_config(cfg_path)
    assert reloaded.target_lang == "ind_Latn"
    assert reloaded.font_size == 26

    win = MainWindow(reloaded, config_path=cfg_path)
    win.show()
    app.processEvents()

    # Overlay visibility toggle
    win.set_overlay_visible(False)
    assert not win.overlay.isVisible()
    win.set_overlay_visible(True)
    assert win.overlay.isVisible()

    # Lock / unlock click-through mode
    win.set_overlay_locked(True)
    assert win.overlay.is_locked is True
    win.set_overlay_locked(False)
    assert win.overlay.is_locked is False

    # Push caption & update appearance live
    win.overlay.push_caption("Hello world", "Halo dunia")
    assert "Halo dunia" in win.overlay.current_text()
    win.font_size_slider.setValue(30)
    win.opacity_slider.setValue(80)
    app.processEvents()

    # Persist and reload updated config
    win.close()
    app.processEvents()

    after = load_config(cfg_path)
    assert after.font_size == 30
    assert after.bg_opacity == 80
    assert after.overlay_visible is True
    assert after.overlay_locked is False
