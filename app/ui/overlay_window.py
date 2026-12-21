"""Frameless transparent always-on-top click-through subtitle overlay."""

from __future__ import annotations

import ctypes
import html
import sys
from collections import deque

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QLabel,
    QSizeGrip,
    QVBoxLayout,
    QWidget,
)

from app.config import AppConfig

# Win32 styles for click-through overlay
_GWL_EXSTYLE = -20
_WS_EX_LAYERED = 0x00080000
_WS_EX_TRANSPARENT = 0x00000020
_HWND_TOPMOST = -1
_SWP_NOMOVE = 0x0002
_SWP_NOSIZE = 0x0001
_SWP_NOACTIVATE = 0x0010


def _apply_win32_click_through(hwnd: int, locked: bool) -> None:
    """Toggle WS_EX_TRANSPARENT on Windows so clicks pass straight through to the video."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        user32 = ctypes.windll.user32
        ex_style = user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
        if locked:
            new_style = ex_style | _WS_EX_LAYERED | _WS_EX_TRANSPARENT
        else:
            new_style = ex_style & ~_WS_EX_TRANSPARENT
        user32.SetWindowLongW(hwnd, _GWL_EXSTYLE, new_style)
        user32.SetWindowPos(
            hwnd,
            _HWND_TOPMOST,
            0,
            0,
            0,
            0,
            _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE,
        )
    except Exception:
        pass


class CaptionOverlayWindow(QWidget):
    """Floating subtitle overlay that sits cleanly above YouTube, Twitch, Netflix, or VLC."""

    geometry_changed = Signal(int, int, int, int)

    def __init__(self, cfg: AppConfig | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cfg = cfg.copy() if cfg is not None else AppConfig()
        self._entries: deque[tuple[str, str]] = deque(maxlen=self._cfg.max_lines)
        self._drag_offset: QPoint | None = None
        self._locked = bool(self._cfg.overlay_locked)

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMinimumSize(320, 84)
        self.setWindowTitle("NLLB-200 Live Caption Overlay")

        self._build_ui()

        self._clear_timer = QTimer(self)
        self._clear_timer.setSingleShot(True)
        self._clear_timer.timeout.connect(self.clear_captions)

        self.apply_config(self._cfg, restore_geometry=True)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 6, 14, 8)
        root.setSpacing(4)

        self._drag_bar = QLabel(
            "Geser atau ubah ukuran  ·  Kunci untuk tembus klik"
        )
        self._drag_bar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._drag_bar.setStyleSheet(
            "background-color: rgba(20, 20, 22, 225);"
            "color: #E4E4E7;"
            "border: 1px solid rgba(244, 244, 245, 70);"
            "font-size: 11px;"
            "font-weight: 500;"
            "border-radius: 4px;"
            "padding: 2px 10px;"
        )
        root.addWidget(self._drag_bar, 0, Qt.AlignmentFlag.AlignHCenter)

        self._caption_label = QLabel("")
        self._caption_label.setWordWrap(True)
        self._caption_label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
        self._caption_label.setTextFormat(Qt.TextFormat.RichText)
        self._caption_label.setStyleSheet("background: transparent; border: none;")

        shadow = QGraphicsDropShadowEffect(self._caption_label)
        shadow.setBlurRadius(8)
        shadow.setOffset(0, 2)
        shadow.setColor(QColor(0, 0, 0, 230))
        self._caption_label.setGraphicsEffect(shadow)

        root.addWidget(self._caption_label, 1)

        self._size_grip = QSizeGrip(self)
        self._size_grip.setFixedSize(14, 14)
        self._size_grip.setStyleSheet("background: transparent;")
        self._size_grip.raise_()

    def _apply_window_flags(self, locked: bool) -> None:
        was_visible = self.isVisible()
        saved_geo = self.geometry()
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        if locked:
            flags |= (
                Qt.WindowType.WindowTransparentForInput
                | Qt.WindowType.WindowDoesNotAcceptFocus
            )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, locked)
        self.setGeometry(saved_geo)
        if was_visible:
            self.show()
        hwnd = int(self.winId())
        _apply_win32_click_through(hwnd, locked)

    def set_locked(self, locked: bool) -> None:
        """Switch between interactive drag/resize mode and click-through viewing mode."""
        self._locked = bool(locked)
        self._cfg.overlay_locked = self._locked
        self._drag_bar.setVisible(not self._locked)
        self._size_grip.setVisible(not self._locked)
        self._apply_window_flags(self._locked)
        self._render_text()
        self.update()

    @property
    def is_locked(self) -> bool:
        return self._locked

    def apply_config(self, cfg: AppConfig, restore_geometry: bool = False) -> None:
        """Apply visual styling and optional saved geometry immediately."""
        self._cfg = cfg.copy()
        if self._entries.maxlen != self._cfg.max_lines:
            recent = list(self._entries)[-self._cfg.max_lines :]
            self._entries = deque(recent, maxlen=self._cfg.max_lines)

        if restore_geometry:
            self.resize(self._cfg.overlay_width, self._cfg.overlay_height)
            if self._cfg.overlay_x >= 0 and self._cfg.overlay_y >= 0 and self._is_on_screen(
                self._cfg.overlay_x, self._cfg.overlay_y
            ):
                self.move(self._cfg.overlay_x, self._cfg.overlay_y)
            else:
                self.position_bottom_center()

        self.set_locked(self._cfg.overlay_locked)
        self._render_text()
        self.update()

    def _is_on_screen(self, x: int, y: int) -> bool:
        for screen in QGuiApplication.screens():
            if screen.availableGeometry().contains(x + 40, y + 20):
                return True
        return False

    def position_bottom_center(self) -> None:
        """Move overlay neatly to bottom-center of the primary screen."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        w = min(self._cfg.overlay_width, max(320, avail.width() - 80))
        h = min(self._cfg.overlay_height, max(84, avail.height() // 3))
        self.resize(w, h)
        x = avail.x() + (avail.width() - w) // 2
        y = avail.y() + avail.height() - h - 56
        self.move(x, y)
        self.geometry_changed.emit(x, y, w, h)

    def push_caption(self, source_text: str, translated_text: str) -> None:
        """Append a live caption entry and reset auto-clear timer."""
        src = (source_text or "").strip()
        tgt = (translated_text or src).strip()
        if not tgt:
            return
        self._entries.append((src, tgt))
        self._render_text()
        self.update()

        if self._cfg.auto_clear_sec > 0:
            self._clear_timer.start(int(self._cfg.auto_clear_sec * 1000))
        else:
            self._clear_timer.stop()

    def clear_captions(self) -> None:
        """Clear displayed captions while leaving overlay ready."""
        self._clear_timer.stop()
        self._entries.clear()
        self._render_text()
        self.update()

    def current_text(self) -> str:
        """Return plain translated text currently shown (useful for tests)."""
        return "\n".join(tgt for _, tgt in self._entries)

    def _render_text(self) -> None:
        if not self._entries:
            if not self._locked:
                self._caption_label.setText(
                    "<div style='color:#D4D4D8; font-size:14px; font-weight:500;'>"
                    "Area subtitle siap. Klik <b>Mulai Live Caption</b> atau <b>Preview</b>."
                    "</div>"
                )
            else:
                self._caption_label.setText("")
            return

        src_size = max(10, int(round(self._cfg.font_size * 0.56)))
        tgt_size = self._cfg.font_size
        src_color = html.escape(self._cfg.source_text_color)
        tgt_color = html.escape(self._cfg.text_color)

        blocks: list[str] = []
        for src, tgt in self._entries:
            part = ""
            if self._cfg.show_original and src and src != tgt:
                part += (
                    f"<div style='color:{src_color}; font-size:{src_size}px; "
                    f"font-weight:500; margin-bottom:1px;'>{html.escape(src)}</div>"
                )
            part += (
                f"<div style='color:{tgt_color}; font-size:{tgt_size}px; "
                f"font-weight:700; line-height:1.15;'>{html.escape(tgt)}</div>"
            )
            blocks.append(f"<div style='margin-top:2px;'>{part}</div>")

        self._caption_label.setText("".join(blocks))

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        show_bg = bool(self._entries) or not self._locked
        if not show_bg:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0)
        path = QPainterPath()
        path.addRoundedRect(rect, 8.0, 8.0)

        alpha = int(round((self._cfg.bg_opacity / 100.0) * 255.0))
        if not self._entries and not self._locked:
            alpha = max(alpha, 125)
        painter.fillPath(path, QColor(11, 11, 12, alpha))

        if not self._locked:
            pen = QPen(QColor(244, 244, 245, 140), 1.25, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawPath(path)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if not self._locked and event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if not self._locked and self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            new_pos = event.globalPosition().toPoint() - self._drag_offset
            self.move(new_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_offset is not None:
            self._drag_offset = None
            geo = self.geometry()
            self.geometry_changed.emit(geo.x(), geo.y(), geo.width(), geo.height())
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._size_grip.move(self.width() - self._size_grip.width() - 4, self.height() - self._size_grip.height() - 4)
        self._size_grip.raise_()
        if not self._locked:
            geo = self.geometry()
            self.geometry_changed.emit(geo.x(), geo.y(), geo.width(), geo.height())
