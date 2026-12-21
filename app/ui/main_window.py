"""Main control window for NLLB-200 Live Caption."""

from __future__ import annotations

import html
import os
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QKeyEvent, QPainter, QPen, QPixmap, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.audio_capture import list_audio_devices
from app.config import AppConfig, DEFAULT_CONFIG_PATH, save_config
from app.languages import (
    NLLB_LANGUAGES,
    WHISPER_SOURCE_LANGUAGES,
    get_nllb_label,
    sorted_nllb_items,
)
from app.pipeline import CaptionEvent, LiveCaptionPipeline, export_to_srt, export_to_txt
from app.ui.overlay_window import CaptionOverlayWindow

WHISPER_MODEL_OPTIONS: list[tuple[str, str]] = [
    ("tiny", "tiny - Tercepat (~75 MB, CPU ringan)"),
    ("base", "base - Rekomendasi (~145 MB, seimbang)"),
    ("small", "small - Akurat (~480 MB, butuh CPU lebih kuat)"),
    ("tiny.en", "tiny.en - Khusus English (super cepat)"),
    ("base.en", "base.en - Khusus English (seimbang)"),
    ("distil-small.en", "distil-small.en - Khusus English (cepat & akurat)"),
    ("medium", "medium - Sangat akurat (~1.5 GB, lambat di CPU)"),
]

TEXT_COLOR_OPTIONS: list[tuple[str, str]] = [
    ("#FFFFFF", "Putih (#FFFFFF)"),
    ("#E4E4E7", "Abu Terang (#E4E4E7)"),
    ("#FDE047", "Kuning (#FDE047)"),
    ("#67E8F9", "Cyan (#67E8F9)"),
]


def _make_app_icon() -> QIcon:
    """Create a monochrome CC keycap icon without external asset files."""
    size = 64
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setBrush(QColor("#0B0B0C"))
    pen = QPen(QColor("#FAFAFA"))
    pen.setWidth(2)
    painter.setPen(pen)
    painter.drawRoundedRect(4, 4, size - 8, size - 8, 10, 10)

    font = painter.font()
    font.setBold(True)
    font.setPixelSize(26)
    painter.setFont(font)
    painter.setPen(QColor("#FAFAFA"))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "CC")
    painter.end()
    return QIcon(pixmap)


def _make_hairline() -> QFrame:
    line = QFrame()
    line.setObjectName("Hairline")
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFrameShadow(QFrame.Shadow.Plain)
    return line


class PipelineBridge(QObject):
    """Marshals background worker callbacks onto the Qt GUI thread."""

    caption_received = Signal(object)
    status_changed = Signal(str)
    level_changed = Signal(float)
    error_occurred = Signal(str)
    latency_dropped = Signal(int)
    pipeline_finished = Signal()
    quick_test_done = Signal(str, str, str, str, float, bool)
    quick_test_error = Signal(str)


class MainWindow(QMainWindow):
    """Desktop control panel paired with a floating CaptionOverlayWindow."""

    def __init__(
        self,
        cfg: AppConfig,
        config_path: str | Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.cfg = cfg.copy()
        self.config_path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
        self._events: list[CaptionEvent] = []
        self._quitting = False
        self._syncing_controls = False

        self.setWindowTitle("NLLB-200 Live Caption")
        self.resize(940, 720)
        self.setMinimumSize(820, 640)
        self._app_icon = _make_app_icon()
        self.setWindowIcon(self._app_icon)

        self.bridge = PipelineBridge(self)
        self.overlay = CaptionOverlayWindow(self.cfg)
        self.overlay.geometry_changed.connect(self._on_overlay_geometry_changed)

        self.pipeline = LiveCaptionPipeline(
            on_caption=self.bridge.caption_received.emit,
            on_status=self.bridge.status_changed.emit,
            on_level=self.bridge.level_changed.emit,
            on_error=self.bridge.error_occurred.emit,
            on_latency_drop=self.bridge.latency_dropped.emit,
            on_finished=self.bridge.pipeline_finished.emit,
        )

        self._build_ui()
        self._build_tray()
        self._connect_signals()
        self._load_config_into_ui()
        self._update_transcript_actions()
        self.refresh_audio_devices()

        if self.cfg.overlay_visible:
            self.overlay.show()
        else:
            self.overlay.hide()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header_wrap = QWidget()
        header_layout = QHBoxLayout(header_wrap)
        header_layout.setContentsMargins(18, 14, 18, 12)
        header_layout.setSpacing(14)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(self._app_icon.pixmap(30, 30))
        icon_lbl.setFixedSize(30, 30)
        icon_lbl.setStyleSheet("background: transparent;")
        brand_row.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        title_lbl = QLabel("NLLB-200 Live Caption")
        title_lbl.setObjectName("AppTitle")
        spec_lbl = QLabel("Faster-Whisper · NLLB-200 INT8")
        spec_lbl.setObjectName("EngineSpec")
        title_col.addWidget(title_lbl)
        title_col.addWidget(spec_lbl)
        brand_row.addLayout(title_col)
        header_layout.addLayout(brand_row, 1)

        right_col = QVBoxLayout()
        right_col.setSpacing(6)
        status_row = QHBoxLayout()
        status_row.setSpacing(6)
        status_row.addStretch(1)
        self.status_dot = QLabel()
        self.status_dot.setObjectName("StatusDot")
        self.status_dot.setProperty("state", "idle")
        self.status_pill = QLabel("Siap")
        self.status_pill.setObjectName("StatusText")
        status_row.addWidget(self.status_dot)
        status_row.addWidget(self.status_pill)
        right_col.addLayout(status_row)

        vu_row = QHBoxLayout()
        vu_row.setSpacing(8)
        vu_row.addStretch(1)
        vu_lbl = QLabel("Audio")
        vu_lbl.setObjectName("HintText")
        self.vu_meter = QProgressBar()
        self.vu_meter.setObjectName("VuMeter")
        self.vu_meter.setRange(0, 100)
        self.vu_meter.setValue(0)
        self.vu_meter.setTextVisible(False)
        self.vu_meter.setFixedWidth(160)
        vu_row.addWidget(vu_lbl)
        vu_row.addWidget(self.vu_meter)
        right_col.addLayout(vu_row)
        header_layout.addLayout(right_col)
        root.addWidget(header_wrap)

        self.error_banner = QFrame()
        self.error_banner.setObjectName("ErrorBanner")
        err_layout = QHBoxLayout(self.error_banner)
        err_layout.setContentsMargins(12, 8, 10, 8)
        err_layout.setSpacing(10)
        self.error_banner_label = QLabel("")
        self.error_banner_label.setObjectName("ErrorText")
        self.error_banner_label.setWordWrap(True)
        self.error_dismiss_btn = QPushButton("Tutup")
        self.error_dismiss_btn.setObjectName("ErrorDismissBtn")
        self.error_dismiss_btn.setFixedWidth(68)
        err_layout.addWidget(self.error_banner_label, 1)
        err_layout.addWidget(self.error_dismiss_btn)
        self.error_banner.setVisible(False)

        banner_wrap = QWidget()
        banner_wrap_layout = QVBoxLayout(banner_wrap)
        banner_wrap_layout.setContentsMargins(18, 0, 18, 10)
        banner_wrap_layout.setSpacing(0)
        banner_wrap_layout.addWidget(self.error_banner)
        self._error_banner_wrap = banner_wrap
        self._error_banner_wrap.setVisible(False)
        root.addWidget(self._error_banner_wrap)

        action_wrap = QWidget()
        action_bar = QHBoxLayout(action_wrap)
        action_bar.setContentsMargins(18, 0, 18, 14)
        action_bar.setSpacing(8)
        self.start_btn = QPushButton("Mulai Live Caption")
        self.start_btn.setObjectName("StartBtn")
        self.start_btn.setProperty("running", "false")
        self.start_btn.setMinimumWidth(168)
        action_bar.addWidget(self.start_btn)

        self.overlay_toggle_btn = QPushButton("Sembunyikan Overlay")
        self.overlay_toggle_btn.setObjectName("ToggleBtn")
        self.overlay_toggle_btn.setCheckable(True)
        self.overlay_toggle_btn.setMinimumWidth(176)
        action_bar.addWidget(self.overlay_toggle_btn)

        self.lock_toggle_btn = QPushButton("Kunci Overlay")
        self.lock_toggle_btn.setObjectName("ToggleBtn")
        self.lock_toggle_btn.setCheckable(True)
        self.lock_toggle_btn.setMinimumWidth(148)
        action_bar.addWidget(self.lock_toggle_btn)

        action_bar.addStretch(1)

        self.wav_test_btn = QPushButton("Uji .wav")
        action_bar.addWidget(self.wav_test_btn)

        self.tray_btn = QPushButton("Ke Tray")
        action_bar.addWidget(self.tray_btn)
        root.addWidget(action_wrap)

        signal_strip = QFrame()
        signal_strip.setObjectName("SignalStrip")
        strip_layout = QHBoxLayout(signal_strip)
        strip_layout.setContentsMargins(18, 12, 18, 12)
        strip_layout.setSpacing(14)

        src_col = QVBoxLayout()
        src_col.setSpacing(5)
        lbl_src = QLabel("Bahasa sumber")
        lbl_src.setObjectName("FieldLabel")
        self.source_lang_combo = QComboBox()
        for code, label in WHISPER_SOURCE_LANGUAGES:
            self.source_lang_combo.addItem(f"{label} [{code}]", code)
        src_col.addWidget(lbl_src)
        src_col.addWidget(self.source_lang_combo)
        strip_layout.addLayout(src_col, 2)

        tgt_col = QVBoxLayout()
        tgt_col.setSpacing(5)
        lbl_tgt = QLabel("Bahasa target")
        lbl_tgt.setObjectName("FieldLabel")
        self.target_lang_combo = self._create_nllb_combo()
        tgt_col.addWidget(lbl_tgt)
        tgt_col.addWidget(self.target_lang_combo)
        strip_layout.addLayout(tgt_col, 2)

        dev_col = QVBoxLayout()
        dev_col.setSpacing(5)
        lbl_dev = QLabel("Perangkat audio")
        lbl_dev.setObjectName("FieldLabel")
        dev_row = QHBoxLayout()
        dev_row.setSpacing(6)
        self.audio_device_combo = QComboBox()
        self.refresh_dev_btn = QPushButton("Muat Ulang")
        self.refresh_dev_btn.setMinimumWidth(98)
        dev_row.addWidget(self.audio_device_combo, 1)
        dev_row.addWidget(self.refresh_dev_btn)
        dev_col.addWidget(lbl_dev)
        dev_col.addLayout(dev_row)
        strip_layout.addLayout(dev_col, 4)
        root.addWidget(signal_strip)

        tabs_wrap = QWidget()
        tabs_layout = QVBoxLayout(tabs_wrap)
        tabs_layout.setContentsMargins(18, 4, 18, 16)
        tabs_layout.setSpacing(0)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_transcript_tab(), "Transkrip")
        self.tabs.addTab(self._build_overlay_tab(), "Overlay")
        self.tabs.addTab(self._build_performance_tab(), "Performa && Model")
        tabs_layout.addWidget(self.tabs, 1)
        root.addWidget(tabs_wrap, 1)

    def _create_nllb_combo(self) -> QComboBox:
        combo = QComboBox()
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        for code, label in sorted_nllb_items():
            combo.addItem(f"{label} | {code}", code)
        completer = QCompleter(combo.model(), combo)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        combo.setCompleter(completer)
        return combo

    def _build_transcript_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 14, 0, 0)
        layout.setSpacing(12)

        self.transcript_stack = QStackedWidget()

        empty_panel = QFrame()
        empty_panel.setObjectName("EmptyStatePanel")
        empty_layout = QVBoxLayout(empty_panel)
        empty_layout.setContentsMargins(24, 24, 24, 24)
        empty_layout.setSpacing(6)
        empty_layout.addStretch(1)
        empty_title = QLabel("Belum ada transkrip")
        empty_title.setObjectName("EmptyTitle")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_body = QLabel(
            "Putar audio sistem lalu klik Mulai Live Caption, atau uji langsung dengan file .wav."
        )
        empty_body.setObjectName("EmptyBody")
        empty_body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_body.setWordWrap(True)
        empty_layout.addWidget(empty_title)
        empty_layout.addWidget(empty_body)
        empty_layout.addStretch(1)

        self.transcript_view = QTextBrowser()
        self.transcript_view.setOpenExternalLinks(False)

        self.transcript_stack.addWidget(empty_panel)
        self.transcript_stack.addWidget(self.transcript_view)
        layout.addWidget(self.transcript_stack, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.transcript_count_label = QLabel("0 baris")
        self.transcript_count_label.setObjectName("MetaText")
        self.copy_btn = QPushButton("Salin")
        self.save_srt_btn = QPushButton("Simpan .srt")
        self.save_txt_btn = QPushButton("Simpan .txt")
        self.clear_btn = QPushButton("Bersihkan")
        btn_row.addWidget(self.transcript_count_label)
        btn_row.addStretch(1)
        btn_row.addWidget(self.copy_btn)
        btn_row.addWidget(self.save_srt_btn)
        btn_row.addWidget(self.save_txt_btn)
        btn_row.addWidget(self.clear_btn)
        layout.addLayout(btn_row)

        layout.addWidget(_make_hairline())

        t_header = QLabel("Uji terjemahan teks")
        t_header.setObjectName("GroupTitle")
        layout.addWidget(t_header)

        input_row = QHBoxLayout()
        input_row.setSpacing(8)
        self.quick_src_combo = self._create_nllb_combo()
        self.quick_src_combo.setFixedWidth(220)
        self.quick_input = QLineEdit()
        self.quick_input.setPlaceholderText("Ketik kalimat uji, misalnya: Hello everyone, welcome back")
        self.quick_run_btn = QPushButton("Terjemahkan")
        self.quick_run_btn.setObjectName("AccentBtn")
        input_row.addWidget(self.quick_src_combo)
        input_row.addWidget(self.quick_input, 1)
        input_row.addWidget(self.quick_run_btn)
        layout.addLayout(input_row)

        self.quick_result_label = QLabel(
            "Hasil terjemahan tampil di sini dan dikirim ke overlay."
        )
        self.quick_result_label.setObjectName("QuickResult")
        self.quick_result_label.setWordWrap(True)
        layout.addWidget(self.quick_result_label)
        return tab

    def _build_overlay_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 18, 0, 0)
        layout.setSpacing(16)

        form = QFormLayout()
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(14)

        font_row = QHBoxLayout()
        font_row.setSpacing(12)
        self.font_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.font_size_slider.setRange(14, 48)
        self.font_size_val = QLabel("24 px")
        self.font_size_val.setObjectName("MonoValue")
        self.font_size_val.setFixedWidth(60)
        self.font_size_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        font_row.addWidget(self.font_size_slider, 1)
        font_row.addWidget(self.font_size_val)
        form.addRow("Ukuran font", font_row)

        op_row = QHBoxLayout()
        op_row.setSpacing(12)
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 95)
        self.opacity_val = QLabel("72%")
        self.opacity_val.setObjectName("MonoValue")
        self.opacity_val.setFixedWidth(60)
        self.opacity_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        op_row.addWidget(self.opacity_slider, 1)
        op_row.addWidget(self.opacity_val)
        form.addRow("Opasitas latar", op_row)

        self.text_color_combo = QComboBox()
        for hex_color, label in TEXT_COLOR_OPTIONS:
            self.text_color_combo.addItem(label, hex_color)
        form.addRow("Warna teks terjemahan", self.text_color_combo)

        self.max_lines_spin = QSpinBox()
        self.max_lines_spin.setRange(1, 4)
        form.addRow("Jumlah baris maks", self.max_lines_spin)

        self.show_original_check = QCheckBox("Tampilkan teks bahasa asli di atas terjemahan")
        form.addRow("", self.show_original_check)

        self.auto_clear_spin = QDoubleSpinBox()
        self.auto_clear_spin.setRange(0.0, 20.0)
        self.auto_clear_spin.setSingleStep(1.0)
        self.auto_clear_spin.setSuffix(" detik (0 = tetap tampil)")
        form.addRow("Hapus otomatis saat hening", self.auto_clear_spin)

        layout.addLayout(form)
        layout.addWidget(_make_hairline())

        preview_row = QHBoxLayout()
        preview_row.setSpacing(8)
        self.preview_overlay_btn = QPushButton("Tampilkan Preview")
        self.preview_overlay_btn.setObjectName("AccentBtn")
        self.reset_pos_btn = QPushButton("Reset Posisi")
        preview_row.addWidget(self.preview_overlay_btn)
        preview_row.addWidget(self.reset_pos_btn)
        preview_row.addStretch(1)
        layout.addLayout(preview_row)

        hint = QLabel(
            "Saat tidak dikunci, geser overlay ke posisi yang nyaman atau ubah ukurannya dari "
            "sudut kanan bawah. Klik Kunci Overlay agar klik mouse menembus ke pemutar video."
        )
        hint.setObjectName("HintText")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch(1)
        return tab

    def _build_performance_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 14, 10, 8)
        layout.setSpacing(10)

        model_title = QLabel("Model & CPU")
        model_title.setObjectName("GroupTitle")
        layout.addWidget(model_title)

        model_form = QFormLayout()
        model_form.setHorizontalSpacing(20)
        model_form.setVerticalSpacing(8)

        self.whisper_model_combo = QComboBox()
        for key, desc in WHISPER_MODEL_OPTIONS:
            self.whisper_model_combo.addItem(desc, key)
        model_form.addRow("Model Whisper", self.whisper_model_combo)

        cpu_count = max(1, os.cpu_count() or 4)
        th_row = QHBoxLayout()
        th_row.setSpacing(12)
        self.cpu_threads_slider = QSlider(Qt.Orientation.Horizontal)
        self.cpu_threads_slider.setRange(1, cpu_count)
        self.cpu_threads_val = QLabel("2 thread")
        self.cpu_threads_val.setObjectName("MonoValue")
        self.cpu_threads_val.setFixedWidth(78)
        self.cpu_threads_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        th_row.addWidget(self.cpu_threads_slider, 1)
        th_row.addWidget(self.cpu_threads_val)
        model_form.addRow(f"Thread CPU (maks {cpu_count})", th_row)

        self.nllb_beam_combo = QComboBox()
        self.nllb_beam_combo.addItem("1 - Tercepat (Greedy)", 1)
        self.nllb_beam_combo.addItem("2 - Seimbang (Rekomendasi CPU)", 2)
        self.nllb_beam_combo.addItem("3 - Lebih akurat", 3)
        self.nllb_beam_combo.addItem("4 - Paling akurat (lebih lambat)", 4)
        model_form.addRow("Beam size NLLB-200", self.nllb_beam_combo)

        self.nllb_repo_edit = QLineEdit()
        self.nllb_repo_edit.setPlaceholderText("mijuanlo/nllb-200-distilled-600M-ct2-int8")
        model_form.addRow("Repo HuggingFace", self.nllb_repo_edit)

        local_row = QHBoxLayout()
        local_row.setSpacing(8)
        self.nllb_local_edit = QLineEdit()
        self.nllb_local_edit.setPlaceholderText("Opsional: folder model NLLB-200 CT2 INT8 lokal")
        self.browse_local_btn = QPushButton("Pilih...")
        local_row.addWidget(self.nllb_local_edit, 1)
        local_row.addWidget(self.browse_local_btn)
        model_form.addRow("Folder model lokal", local_row)

        layout.addLayout(model_form)
        layout.addWidget(_make_hairline())

        vad_title = QLabel("Deteksi suara (VAD)")
        vad_title.setObjectName("GroupTitle")
        layout.addWidget(vad_title)

        vad_form = QFormLayout()
        vad_form.setHorizontalSpacing(20)
        vad_form.setVerticalSpacing(8)

        self.silence_spin = QDoubleSpinBox()
        self.silence_spin.setRange(0.25, 1.50)
        self.silence_spin.setSingleStep(0.05)
        self.silence_spin.setSuffix(" detik")
        vad_form.addRow("Jeda hening", self.silence_spin)

        self.max_chunk_spin = QDoubleSpinBox()
        self.max_chunk_spin.setRange(2.0, 8.0)
        self.max_chunk_spin.setSingleStep(0.5)
        self.max_chunk_spin.setSuffix(" detik")
        vad_form.addRow("Durasi maks potongan", self.max_chunk_spin)

        self.energy_spin = QDoubleSpinBox()
        self.energy_spin.setDecimals(3)
        self.energy_spin.setRange(0.003, 0.040)
        self.energy_spin.setSingleStep(0.001)
        vad_form.addRow("Sensitivitas audio (RMS)", self.energy_spin)

        layout.addLayout(vad_form)

        note = QLabel(
            "Perubahan bahasa, beam size, dan parameter VAD berlaku langsung saat live. "
            "Perubahan model Whisper, thread CPU, atau sumber model NLLB berlaku setelah "
            "Hentikan lalu Mulai kembali."
        )
        note.setObjectName("HintText")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)

        scroll.setWidget(content)
        return scroll

    def _build_tray(self) -> None:
        self.tray_icon = QSystemTrayIcon(self._app_icon, self)
        self.tray_icon.setToolTip("NLLB-200 Live Caption")

        menu = QMenu(self)
        self.tray_show_action = QAction("Tampilkan Kontrol", self)
        self.tray_start_action = QAction("Mulai / Hentikan", self)
        self.tray_overlay_action = QAction("Tampilkan / Sembunyikan Overlay", self)
        self.tray_lock_action = QAction("Kunci / Buka Kunci Overlay", self)
        self.tray_quit_action = QAction("Keluar", self)

        menu.addAction(self.tray_show_action)
        menu.addSeparator()
        menu.addAction(self.tray_start_action)
        menu.addAction(self.tray_overlay_action)
        menu.addAction(self.tray_lock_action)
        menu.addSeparator()
        menu.addAction(self.tray_quit_action)

        self.tray_icon.setContextMenu(menu)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon.show()

    def _connect_signals(self) -> None:
        self.start_btn.clicked.connect(self.toggle_live_caption)
        self.overlay_toggle_btn.clicked.connect(self._on_overlay_toggle_clicked)
        self.lock_toggle_btn.clicked.connect(self._on_lock_toggle_clicked)
        self.wav_test_btn.clicked.connect(self._on_wav_test_clicked)
        self.tray_btn.clicked.connect(self._hide_to_tray)
        self.refresh_dev_btn.clicked.connect(self.refresh_audio_devices)
        self.error_dismiss_btn.clicked.connect(self._hide_error_banner)

        self.source_lang_combo.currentIndexChanged.connect(self._on_settings_changed)
        self.target_lang_combo.currentIndexChanged.connect(self._on_settings_changed)
        self.target_lang_combo.lineEdit().editingFinished.connect(self._on_target_lang_edited)
        self.audio_device_combo.currentIndexChanged.connect(self._on_settings_changed)
        self.whisper_model_combo.currentIndexChanged.connect(self._on_settings_changed)

        self.copy_btn.clicked.connect(self._copy_transcript)
        self.save_srt_btn.clicked.connect(self._save_srt)
        self.save_txt_btn.clicked.connect(self._save_txt)
        self.clear_btn.clicked.connect(self._clear_transcript)
        self.quick_run_btn.clicked.connect(self._run_quick_test)
        self.quick_input.returnPressed.connect(self._run_quick_test)

        self.font_size_slider.valueChanged.connect(self._on_overlay_settings_changed)
        self.opacity_slider.valueChanged.connect(self._on_overlay_settings_changed)
        self.text_color_combo.currentIndexChanged.connect(self._on_overlay_settings_changed)
        self.max_lines_spin.valueChanged.connect(self._on_overlay_settings_changed)
        self.show_original_check.toggled.connect(self._on_overlay_settings_changed)
        self.auto_clear_spin.valueChanged.connect(self._on_overlay_settings_changed)
        self.preview_overlay_btn.clicked.connect(self._preview_overlay)
        self.reset_pos_btn.clicked.connect(self._reset_overlay_position)

        self.cpu_threads_slider.valueChanged.connect(self._on_settings_changed)
        self.nllb_beam_combo.currentIndexChanged.connect(self._on_settings_changed)
        self.silence_spin.valueChanged.connect(self._on_settings_changed)
        self.max_chunk_spin.valueChanged.connect(self._on_settings_changed)
        self.energy_spin.valueChanged.connect(self._on_settings_changed)
        self.nllb_repo_edit.editingFinished.connect(self._on_settings_changed)
        self.nllb_local_edit.editingFinished.connect(self._on_settings_changed)
        self.browse_local_btn.clicked.connect(self._browse_local_model)

        self.tray_show_action.triggered.connect(self._restore_from_tray)
        self.tray_start_action.triggered.connect(self.toggle_live_caption)
        self.tray_overlay_action.triggered.connect(lambda: self.set_overlay_visible(not self.cfg.overlay_visible))
        self.tray_lock_action.triggered.connect(lambda: self.set_overlay_locked(not self.cfg.overlay_locked))
        self.tray_quit_action.triggered.connect(self.close)
        self.tray_icon.activated.connect(self._on_tray_activated)

        self.bridge.caption_received.connect(self._on_caption_event)
        self.bridge.status_changed.connect(self._on_status_changed)
        self.bridge.level_changed.connect(self._on_level_changed)
        self.bridge.error_occurred.connect(self._on_pipeline_error)
        self.bridge.latency_dropped.connect(self._on_latency_dropped)
        self.bridge.pipeline_finished.connect(self._on_pipeline_finished)
        self.bridge.quick_test_done.connect(self._on_quick_test_done)
        self.bridge.quick_test_error.connect(self._on_quick_test_error)

    def _set_status(self, text: str, state: str = "idle") -> None:
        self.status_pill.setText(text)
        self.status_dot.setProperty("state", state)
        self.status_dot.style().unpolish(self.status_dot)
        self.status_dot.style().polish(self.status_dot)

    def _show_error_banner(self, message: str) -> None:
        self.error_banner_label.setText(message)
        self.error_banner.setVisible(True)
        self._error_banner_wrap.setVisible(True)

    def _hide_error_banner(self) -> None:
        self.error_banner.setVisible(False)
        self._error_banner_wrap.setVisible(False)
        self.error_banner_label.setText("")

    def _update_transcript_actions(self) -> None:
        has_events = bool(self._events)
        self.transcript_stack.setCurrentIndex(1 if has_events else 0)
        self.transcript_count_label.setText(f"{len(self._events)} baris")
        self.copy_btn.setEnabled(has_events)
        self.save_srt_btn.setEnabled(has_events)
        self.save_txt_btn.setEnabled(has_events)
        self.clear_btn.setEnabled(has_events)

    def _select_combo_by_data(self, combo: QComboBox, value: str) -> None:
        idx = combo.findData(value)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    def _load_config_into_ui(self) -> None:
        self._syncing_controls = True
        try:
            self._select_combo_by_data(self.source_lang_combo, self.cfg.source_lang)
            self._select_combo_by_data(self.target_lang_combo, self.cfg.target_lang)
            self._select_combo_by_data(self.quick_src_combo, "eng_Latn")
            self._select_combo_by_data(self.whisper_model_combo, self.cfg.whisper_model)

            self.font_size_slider.setValue(self.cfg.font_size)
            self.font_size_val.setText(f"{self.cfg.font_size} px")
            self.opacity_slider.setValue(self.cfg.bg_opacity)
            self.opacity_val.setText(f"{self.cfg.bg_opacity}%")
            self._select_combo_by_data(self.text_color_combo, self.cfg.text_color)
            self.max_lines_spin.setValue(self.cfg.max_lines)
            self.show_original_check.setChecked(self.cfg.show_original)
            self.auto_clear_spin.setValue(self.cfg.auto_clear_sec)

            self.cpu_threads_slider.setValue(self.cfg.cpu_threads)
            self.cpu_threads_val.setText(f"{self.cfg.cpu_threads} thread")
            self._select_combo_by_data(self.nllb_beam_combo, self.cfg.nllb_beam_size)
            self.silence_spin.setValue(self.cfg.silence_duration_sec)
            self.max_chunk_spin.setValue(self.cfg.max_chunk_sec)
            self.energy_spin.setValue(self.cfg.energy_threshold)
            self.nllb_repo_edit.setText(self.cfg.nllb_repo_id)
            self.nllb_local_edit.setText(self.cfg.nllb_local_path)

            self._update_overlay_buttons()
        finally:
            self._syncing_controls = False

    def _update_overlay_buttons(self) -> None:
        self.overlay_toggle_btn.setChecked(self.cfg.overlay_visible)
        self.overlay_toggle_btn.setText(
            "Sembunyikan Overlay" if self.cfg.overlay_visible else "Tampilkan Overlay"
        )
        self.lock_toggle_btn.setChecked(self.cfg.overlay_locked)
        self.lock_toggle_btn.setText(
            "Buka Kunci Overlay" if self.cfg.overlay_locked else "Kunci Overlay"
        )

    def _resolve_nllb_combo_code(self, combo: QComboBox, fallback: str) -> str:
        text = combo.currentText().strip()
        if text in NLLB_LANGUAGES:
            return text
        if "|" in text:
            candidate = text.rsplit("|", 1)[-1].strip()
            if candidate in NLLB_LANGUAGES:
                return candidate
        data = combo.currentData()
        if isinstance(data, str) and data in NLLB_LANGUAGES:
            return data
        return fallback

    def _on_target_lang_edited(self) -> None:
        code = self._resolve_nllb_combo_code(self.target_lang_combo, self.cfg.target_lang)
        idx = self.target_lang_combo.findData(code)
        if idx >= 0:
            self.target_lang_combo.setCurrentIndex(idx)
        self._on_settings_changed()

    def _collect_config_from_ui(self) -> None:
        src_data = self.source_lang_combo.currentData()
        if isinstance(src_data, str):
            self.cfg.source_lang = src_data
        self.cfg.target_lang = self._resolve_nllb_combo_code(self.target_lang_combo, self.cfg.target_lang)
        dev_data = self.audio_device_combo.currentData()
        if isinstance(dev_data, str) and dev_data:
            self.cfg.audio_device_id = dev_data
        model_data = self.whisper_model_combo.currentData()
        if isinstance(model_data, str):
            self.cfg.whisper_model = model_data

        self.cfg.cpu_threads = self.cpu_threads_slider.value()
        self.cpu_threads_val.setText(f"{self.cfg.cpu_threads} thread")
        beam_data = self.nllb_beam_combo.currentData()
        if isinstance(beam_data, int):
            self.cfg.nllb_beam_size = beam_data
        self.cfg.silence_duration_sec = self.silence_spin.value()
        self.cfg.max_chunk_sec = self.max_chunk_spin.value()
        self.cfg.energy_threshold = self.energy_spin.value()
        self.cfg.nllb_repo_id = self.nllb_repo_edit.text().strip() or "mijuanlo/nllb-200-distilled-600M-ct2-int8"
        self.cfg.nllb_local_path = self.nllb_local_edit.text().strip()

        self.cfg.font_size = self.font_size_slider.value()
        self.font_size_val.setText(f"{self.cfg.font_size} px")
        self.cfg.bg_opacity = self.opacity_slider.value()
        self.opacity_val.setText(f"{self.cfg.bg_opacity}%")
        color_data = self.text_color_combo.currentData()
        if isinstance(color_data, str):
            self.cfg.text_color = color_data
        self.cfg.max_lines = self.max_lines_spin.value()
        self.cfg.show_original = self.show_original_check.isChecked()
        self.cfg.auto_clear_sec = self.auto_clear_spin.value()

    def _on_settings_changed(self) -> None:
        if self._syncing_controls:
            return
        self._collect_config_from_ui()
        self.pipeline.update_config(self.cfg)
        save_config(self.cfg, self.config_path)

    def _on_overlay_settings_changed(self) -> None:
        if self._syncing_controls:
            return
        self._collect_config_from_ui()
        self.overlay.apply_config(self.cfg, restore_geometry=False)
        save_config(self.cfg, self.config_path)

    def _on_overlay_geometry_changed(self, x: int, y: int, w: int, h: int) -> None:
        self.cfg.overlay_x = x
        self.cfg.overlay_y = y
        self.cfg.overlay_width = w
        self.cfg.overlay_height = h

    def refresh_audio_devices(self) -> None:
        self._syncing_controls = True
        try:
            self.audio_device_combo.clear()
            devices = list_audio_devices()
            if not devices:
                self.audio_device_combo.addItem(
                    "WASAPI tidak tersedia di OS ini (gunakan Uji .wav)",
                    "default_loopback",
                )
                return
            for dev in devices:
                self.audio_device_combo.addItem(dev.name, dev.id)
            idx = self.audio_device_combo.findData(self.cfg.audio_device_id)
            self.audio_device_combo.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            self._syncing_controls = False

    def _set_running_ui(self, running: bool) -> None:
        self.start_btn.setProperty("running", "true" if running else "false")
        self.start_btn.setText("Hentikan Live Caption" if running else "Mulai Live Caption")
        self.start_btn.style().unpolish(self.start_btn)
        self.start_btn.style().polish(self.start_btn)
        self.wav_test_btn.setEnabled(not running)

    def toggle_live_caption(self) -> None:
        if self.pipeline.is_running:
            self._set_status("Menghentikan...", "loading")
            self.pipeline.stop()
            self._set_running_ui(False)
            self._set_status("Siap", "idle")
            return

        self._hide_error_banner()
        self._collect_config_from_ui()
        save_config(self.cfg, self.config_path)
        if not self.cfg.overlay_visible:
            self.set_overlay_visible(True)
        self._set_running_ui(True)
        self._set_status("Memulai...", "loading")
        self.pipeline.start_live(self.cfg)

    def _on_wav_test_clicked(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Pilih File Audio WAV untuk Pengujian",
            "",
            "WAV Audio (*.wav)",
        )
        if not path:
            return
        self._hide_error_banner()
        self._collect_config_from_ui()
        save_config(self.cfg, self.config_path)
        if not self.cfg.overlay_visible:
            self.set_overlay_visible(True)
        self._set_running_ui(True)
        self._set_status(f"Memuat file {Path(path).name}...", "loading")
        self.pipeline.start_wav_file(path, self.cfg, realtime=True)

    def set_overlay_visible(self, visible: bool) -> None:
        self.cfg.overlay_visible = bool(visible)
        self.overlay.setVisible(self.cfg.overlay_visible)
        self._update_overlay_buttons()
        save_config(self.cfg, self.config_path)

    def set_overlay_locked(self, locked: bool) -> None:
        self.cfg.overlay_locked = bool(locked)
        self.overlay.set_locked(self.cfg.overlay_locked)
        self._update_overlay_buttons()
        save_config(self.cfg, self.config_path)

    def _on_overlay_toggle_clicked(self, checked: bool) -> None:
        self.set_overlay_visible(checked)

    def _on_lock_toggle_clicked(self, checked: bool) -> None:
        self.set_overlay_locked(checked)

    def _preview_overlay(self) -> None:
        if not self.cfg.overlay_visible:
            self.set_overlay_visible(True)
        self.overlay.push_caption(
            "Hello everyone, welcome back to the live stream!",
            "Halo semuanya, selamat datang kembali di siaran langsung!",
        )

    def _reset_overlay_position(self) -> None:
        self.overlay.position_bottom_center()
        save_config(self.cfg, self.config_path)

    def _browse_local_model(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Pilih Folder Model NLLB-200 CT2 INT8")
        if folder:
            self.nllb_local_edit.setText(folder)
            self._on_settings_changed()

    def _run_quick_test(self) -> None:
        text = self.quick_input.text().strip()
        if not text:
            return
        self._hide_error_banner()
        self._collect_config_from_ui()
        src_code = self._resolve_nllb_combo_code(self.quick_src_combo, "eng_Latn")
        tgt_code = self.cfg.target_lang
        cfg_copy = self.cfg.copy()

        self.quick_run_btn.setEnabled(False)
        self.quick_result_label.setText("Menjalankan NLLB-200 distilled 600M...")
        self._set_status("Memuat NLLB-200...", "loading")

        def _worker() -> None:
            try:
                res = self.pipeline.translate_text_once(
                    text=text,
                    src_nllb=src_code,
                    tgt_nllb=tgt_code,
                    cfg=cfg_copy,
                    status_callback=self.bridge.status_changed.emit,
                )
                self.bridge.quick_test_done.emit(
                    text,
                    res.text,
                    res.src_lang,
                    res.tgt_lang,
                    res.elapsed_ms,
                    res.cached,
                )
            except Exception as exc:
                self.bridge.quick_test_error.emit(str(exc))

        threading.Thread(target=_worker, name="QuickNllbTest", daemon=True).start()

    def _on_quick_test_done(
        self,
        src_text: str,
        tgt_text: str,
        src_code: str,
        tgt_code: str,
        elapsed_ms: float,
        cached: bool,
    ) -> None:
        self.quick_run_btn.setEnabled(True)
        cache_note = " (cache)" if cached else ""
        self.quick_result_label.setText(
            f"[{get_nllb_label(src_code)} → {get_nllb_label(tgt_code)} · {elapsed_ms:.0f} ms{cache_note}]\n{tgt_text}"
        )
        self._set_status(f"Siap · Tes NLLB {elapsed_ms:.0f}ms", "idle")
        if not self.cfg.overlay_visible:
            self.set_overlay_visible(True)
        self.overlay.push_caption(src_text, tgt_text)

    def _on_quick_test_error(self, message: str) -> None:
        self.quick_run_btn.setEnabled(True)
        self.quick_result_label.setText(f"Gagal: {message}")
        self._set_status("Error", "error")
        self._show_error_banner(f"Tes NLLB-200 gagal: {message}")

    def _on_caption_event(self, ev: CaptionEvent) -> None:
        self._events.append(ev)
        self._update_transcript_actions()
        self.overlay.push_caption(ev.source_text, ev.translated_text)

        meta = f"[{ev.timestamp}] {ev.src_nllb} → {ev.tgt_nllb} (ASR {ev.asr_ms:.0f}ms | NLLB {ev.nllb_ms:.0f}ms)"
        block = (
            f"<div style='margin-bottom:12px; padding-bottom:10px; border-bottom:1px solid #1E1E22;'>"
            f"<div style='color:#94949C; font-family:Consolas, monospace; font-size:11px; margin-bottom:2px;'>"
            f"{html.escape(meta)}</div>"
            f"<div style='color:#A1A1AA; font-size:12px; margin-bottom:2px;'>{html.escape(ev.source_text)}</div>"
            f"<div style='color:#F4F4F5; font-size:14px; font-weight:600;'>{html.escape(ev.translated_text)}</div>"
            f"</div>"
        )
        self.transcript_view.append(block)
        cursor = self.transcript_view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.transcript_view.setTextCursor(cursor)

    def _on_status_changed(self, text: str) -> None:
        lower = text.lower()
        if "error" in lower or "gagal" in lower:
            state = "error"
        elif any(word in lower for word in ("memuat", "menyiapkan", "memulai", "menghentikan")):
            state = "loading"
        elif "live" in lower:
            state = "live"
        else:
            state = "idle"
        self._set_status(text, state)

    def _on_level_changed(self, rms: float) -> None:
        scaled = int(max(0, min(100, round(rms * 500.0))))
        self.vu_meter.setValue(scaled)

    def _on_latency_dropped(self, total_dropped: int) -> None:
        self._set_status(f"Live · Antrean penuh, {total_dropped} segmen dilewati", "live")

    def _on_pipeline_error(self, message: str) -> None:
        self._set_running_ui(False)
        self._set_status("Error", "error")
        self._show_error_banner(f"Live caption berhenti: {message}")

    def _on_pipeline_finished(self) -> None:
        self._set_running_ui(False)
        self.vu_meter.setValue(0)
        if self.status_dot.property("state") == "live":
            self._set_status("Siap", "idle")

    def _copy_transcript(self) -> None:
        text = export_to_txt(self._events, include_original=True)
        if text:
            QApplication.clipboard().setText(text)
            self._set_status("Transkrip disalin ke clipboard.", "idle")

    def _save_srt(self) -> None:
        if not self._events:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Simpan Subtitle SRT", "live_caption.srt", "SubRip (*.srt)")
        if path:
            Path(path).write_text(export_to_srt(self._events, include_original=False), encoding="utf-8")
            self._set_status(f"Disimpan: {Path(path).name}", "idle")

    def _save_txt(self) -> None:
        if not self._events:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Simpan Transkrip TXT", "live_caption.txt", "Text (*.txt)")
        if path:
            Path(path).write_text(export_to_txt(self._events, include_original=True), encoding="utf-8")
            self._set_status(f"Disimpan: {Path(path).name}", "idle")

    def _clear_transcript(self) -> None:
        self._events.clear()
        self.transcript_view.clear()
        self.overlay.clear_captions()
        self._update_transcript_actions()

    def _hide_to_tray(self) -> None:
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.hide()
            self.tray_icon.showMessage(
                "NLLB-200 Live Caption",
                "Aplikasi berjalan di system tray. Klik ikon CC untuk membuka kontrol.",
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )

    def _restore_from_tray(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._restore_from_tray()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape and self._error_banner_wrap.isVisible():
            self._hide_error_banner()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._quitting:
            event.accept()
            return
        self._quitting = True
        self.pipeline.stop()
        save_config(self.cfg, self.config_path)
        self.overlay.close()
        self.tray_icon.hide()
        event.accept()
