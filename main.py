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
    palette.setColor(QPalette.ColorRole.Window, QColor("#0B0B0C"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#F4F4F5"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#0E0E10"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#141416"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#18181B"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#F4F4F5"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#F4F4F5"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#18181B"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#F4F4F5"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#F4F4F5"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#0B0B0C"))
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
