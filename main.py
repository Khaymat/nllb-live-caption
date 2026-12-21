"""Entry point for NLLB-200 Live Caption desktop application."""

from __future__ import annotations

import logging
import os
import signal
import sys

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from app.config import load_config
from app.ui.main_window import MainWindow
from app.ui.styles import DARK_STYLESHEET


def _configure_dark_palette(app: QApplication) -> None:
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#0F172A"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#F1F5F9"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#0B1120"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#1E293B"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1E293B"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#F1F5F9"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#F1F5F9"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#1E293B"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#F1F5F9"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#0284C7"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    app.setPalette(palette)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    app = QApplication(sys.argv)
    app.setApplicationName("NLLB-200 Live Caption")
    app.setStyle("Fusion")
    _configure_dark_palette(app)
    app.setStyleSheet(DARK_STYLESHEET)

    cfg = load_config()
    window = MainWindow(cfg)
    window.show()

    def _handle_sigint(_sig, _frame) -> None:
        window.close()
        app.quit()

    signal.signal(signal.SIGINT, _handle_sigint)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
