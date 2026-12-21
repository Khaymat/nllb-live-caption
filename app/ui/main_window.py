"""Main control window for NLLB-200 Live Caption."""

from __future__ import annotations

import html
import os
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSlider,
    QSpinBox,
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
    ("#FDE047", "Kuning (#FDE047)"),
    ("#67E8F9", "Cyan (#67E8F9)"),
    ("#86EFAC", "Hijau Muda (#86EFAC)"),
]


def _make_app_icon() -> QIcon:
    """Create a crisp programmatic icon so no external asset files are required."""
    size = 64
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setBrush(QColor("#0F172A"))
    painter.setPen(QColor("#38BDF8"))
    painter.drawRoundedRect(4, 4, size - 8, size - 8, 14, 14)

    font = painter.font()
    font.setBold(True)
    font.setPointSize(20)
    painter.setFont(font)
    painter.setPen(QColor("#38BDF8"))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "CC")
    painter.end()
    return QIcon(pixmap)


class PipelineBridge(QObject):
    """Marshals background worker callbacks cleanly onto the Qt GUI thread."""

    caption_received = Signal(object)
    status_changed = Signal(str)
    level_changed = Signal(float)
    error_occurred = Signal(str)
    latency_dropped = Signal(int)
    pipeline_finished = Signal()
    quick_test_done = Signal(str, str, str, str, float, bool)
    quick_test_error = Signal(str)


class MainWindow(QMainWindow):
    """Primary desktop control panel paired with a floating CaptionOverlayWindow."""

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
        self.resize(900, 720)
        self.setMinimumSize(780, 620)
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
        self.refresh_audio_devices()

        if self.cfg.overlay_visible:
            self.overlay.show()
        else:
            self.overlay.hide()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # Header
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = QLabel("NLLB-200 Live Caption")
        title_lbl.setObjectName("AppTitle")
        title_col.addWidget(title_lbl)

        badge_row = QHBoxLayout()
        badge = QLabel("nllb-200-distilled-600M • INT8 CPU")
        badge.setObjectName("SubtitleBadge")
        badge_row.addWidget(badge)
        badge_row.addStretch(1)
        title_col.addLayout(badge_row)
        header.addLayout(title_col, 1)

        right_col = QVBoxLayout()
        right_col.setSpacing(6)
        self.status_pill = QLabel("Siap")
        self.status_pill.setObjectName("StatusPill")
        self.status_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right_col.addWidget(self.status_pill)

        vu_row = QHBoxLayout()
        vu_lbl = QLabel("Audio")
        vu_lbl.setStyleSheet("color: #94A3B8; font-size: 11px;")
        self.vu_meter = QProgressBar()
        self.vu_meter.setObjectName("VuMeter")
        self.vu_meter.setRange(0, 100)
        self.vu_meter.setValue(0)
        self.vu_meter.setTextVisible(False)
        self.vu_meter.setFixedWidth(180)
        vu_row.addWidget(vu_lbl)
        vu_row.addWidget(self.vu_meter)
        right_col.addLayout(vu_row)
        header.addLayout(right_col)
        root.addLayout(header)

        # Primary Action Bar
        action_bar = QHBoxLayout()
        action_bar.setSpacing(8)
        self.start_btn = QPushButton("▶  Mulai Live Caption")
        self.start_btn.setObjectName("StartBtn")
        self.start_btn.setProperty("running", "false")
        action_bar.addWidget(self.start_btn, 2)

        self.overlay_toggle_btn = QPushButton("Sembunyikan Overlay")
        self.overlay_toggle_btn.setObjectName("ToggleBtn")
        self.overlay_toggle_btn.setCheckable(True)
        action_bar.addWidget(self.overlay_toggle_btn, 1)

        self.lock_toggle_btn = QPushButton("Kunci Overlay (Tembus Klik)")
        self.lock_toggle_btn.setObjectName("ToggleBtn")
        self.lock_toggle_btn.setCheckable(True)
        action_bar.addWidget(self.lock_toggle_btn, 1)

        self.wav_test_btn = QPushButton("Uji File .wav")
        action_bar.addWidget(self.wav_test_btn)

        self.tray_btn = QPushButton("Ke Tray")
        action_bar.addWidget(self.tray_btn)
        root.addLayout(action_bar)

        # Language & Device Selector Card
        selector_card = QFrame()
        selector_card.setObjectName("Card")
        grid = QGridLayout(selector_card)
        grid.setContentsMargins(14, 12, 14, 12)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)

        lbl_src = QLabel("BAHASA SUMBER (AUDIO)")
        lbl_src.setObjectName("SectionLabel")
        self.source_lang_combo = QComboBox()
        for code, label in WHISPER_SOURCE_LANGUAGES:
            self.source_lang_combo.addItem(f"{label} [{code}]", code)

        lbl_tgt = QLabel("BAHASA TARGET (NLLB-200)")
        lbl_tgt.setObjectName("SectionLabel")
        self.target_lang_combo = self._create_nllb_combo()

        lbl_dev = QLabel("PERANGKAT AUDIO (WASAPI LOOPBACK)")
        lbl_dev.setObjectName("SectionLabel")
        dev_row = QHBoxLayout()
        dev_row.setSpacing(6)
        self.audio_device_combo = QComboBox()
        self.refresh_dev_btn = QPushButton("Refresh")
        self.refresh_dev_btn.setFixedWidth(84)
        dev_row.addWidget(self.audio_device_combo, 1)
        dev_row.addWidget(self.refresh_dev_btn)

        lbl_model = QLabel("MODEL WHISPER (SPEECH-TO-TEXT CPU)")
        lbl_model.setObjectName("SectionLabel")
        self.whisper_model_combo = QComboBox()
        for key, desc in WHISPER_MODEL_OPTIONS:
            self.whisper_model_combo.addItem(desc, key)

        grid.addWidget(lbl_src, 0, 0)
        grid.addWidget(lbl_tgt, 0, 1)
        grid.addWidget(self.source_lang_combo, 1, 0)
        grid.addWidget(self.target_lang_combo, 1, 1)
        grid.addWidget(lbl_dev, 2, 0)
        grid.addWidget(lbl_model, 2, 1)
        grid.addLayout(dev_row, 3, 0)
        grid.addWidget(self.whisper_model_combo, 3, 1)
        root.addWidget(selector_card)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_transcript_tab(), "Transkrip & Uji NLLB")
        self.tabs.addTab(self._build_overlay_tab(), "Tampilan Overlay")
        self.tabs.addTab(self._build_performance_tab(), "Performa CPU & Model")
        root.addWidget(self.tabs, 1)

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
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        self.transcript_view = QTextBrowser()
        self.transcript_view.setOpenExternalLinks(False)
        self.transcript_view.setPlaceholderText(
            "Transkrip dan terjemahan live akan muncul di sini saat streaming berjalan..."
        )
        layout.addWidget(self.transcript_view, 1)

        btn_row = QHBoxLayout()
        self.copy_btn = QPushButton("Salin Transkrip")
        self.save_srt_btn = QPushButton("Simpan .srt")
        self.save_txt_btn = QPushButton("Simpan .txt")
        self.clear_btn = QPushButton("Bersihkan")
        btn_row.addWidget(self.copy_btn)
        btn_row.addWidget(self.save_srt_btn)
        btn_row.addWidget(self.save_txt_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(self.clear_btn)
        layout.addLayout(btn_row)

        # Quick NLLB-200 Test Card
        test_card = QFrame()
        test_card.setObjectName("Card")
        t_layout = QVBoxLayout(test_card)
        t_layout.setContentsMargins(12, 10, 12, 10)
        t_layout.setSpacing(8)

        t_header = QLabel("TES CEPAT NLLB-200 DISTILLED 600M (TANPA AUDIO)")
        t_header.setObjectName("SectionLabel")
        t_layout.addWidget(t_header)

        input_row = QHBoxLayout()
        self.quick_src_combo = self._create_nllb_combo()
        self.quick_src_combo.setFixedWidth(250)
        self.quick_input = QLineEdit()
        self.quick_input.setPlaceholderText("Ketik kalimat untuk diuji, mis: Hello everyone, welcome back!")
        self.quick_run_btn = QPushButton("Terjemahkan & Tampilkan di Overlay")
        self.quick_run_btn.setObjectName("AccentBtn")
        input_row.addWidget(self.quick_src_combo)
        input_row.addWidget(self.quick_input, 1)
        input_row.addWidget(self.quick_run_btn)
        t_layout.addLayout(input_row)

        self.quick_result_label = QLabel("Hasil tes cepat akan muncul di sini dan langsung tampil di overlay.")
        self.quick_result_label.setWordWrap(True)
        self.quick_result_label.setStyleSheet("color: #CBD5E1; background: transparent;")
        t_layout.addWidget(self.quick_result_label)

        layout.addWidget(test_card)
        return tab

    def _build_overlay_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(12)

        # Font size
        font_row = QHBoxLayout()
        self.font_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.font_size_slider.setRange(14, 48)
        self.font_size_val = QLabel("24 px")
        self.font_size_val.setFixedWidth(56)
        font_row.addWidget(self.font_size_slider, 1)
        font_row.addWidget(self.font_size_val)
        form.addRow("Ukuran Font:", font_row)

        # Background opacity
        op_row = QHBoxLayout()
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 95)
        self.opacity_val = QLabel("72%")
        self.opacity_val.setFixedWidth(56)
        op_row.addWidget(self.opacity_slider, 1)
        op_row.addWidget(self.opacity_val)
        form.addRow("Opasitas Latar:", op_row)

        # Text color
        self.text_color_combo = QComboBox()
        for hex_color, label in TEXT_COLOR_OPTIONS:
            self.text_color_combo.addItem(label, hex_color)
        form.addRow("Warna Teks Terjemahan:", self.text_color_combo)

        # Max lines
        self.max_lines_spin = QSpinBox()
        self.max_lines_spin.setRange(1, 4)
        form.addRow("Jumlah Baris Maks:", self.max_lines_spin)

        # Show original
        self.show_original_check = QCheckBox("Tampilkan teks bahasa asli di atas terjemahan")
        form.addRow("", self.show_original_check)

        # Auto clear
        self.auto_clear_spin = QDoubleSpinBox()
        self.auto_clear_spin.setRange(0.0, 20.0)
        self.auto_clear_spin.setSingleStep(1.0)
        self.auto_clear_spin.setSuffix(" detik (0 = tidak hilang)")
        form.addRow("Auto-Hilang Saat Hening:", self.auto_clear_spin)

        layout.addLayout(form)

        preview_row = QHBoxLayout()
        self.preview_overlay_btn = QPushButton("Preview Teks di Overlay")
        self.preview_overlay_btn.setObjectName("AccentBtn")
        self.reset_pos_btn = QPushButton("Reset Posisi Overlay")
        preview_row.addWidget(self.preview_overlay_btn)
        preview_row.addWidget(self.reset_pos_btn)
        preview_row.addStretch(1)
        layout.addLayout(preview_row)

        hint = QLabel(
            "Tips: Saat overlay tidak dikunci, geser ke posisi nyaman di atas video atau ubah ukurannya dari sudut kanan bawah. "
            "Setelah pas, klik 'Kunci Overlay (Tembus Klik)' agar klik mouse tetap menembus ke YouTube / Twitch / Netflix."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #94A3B8; background: transparent;")
        layout.addWidget(hint)
        layout.addStretch(1)
        return tab

    def _build_performance_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(12)

        # CPU threads
        cpu_count = max(1, os.cpu_count() or 4)
        th_row = QHBoxLayout()
        self.cpu_threads_slider = QSlider(Qt.Orientation.Horizontal)
        self.cpu_threads_slider.setRange(1, cpu_count)
        self.cpu_threads_val = QLabel("2 thread")
        self.cpu_threads_val.setFixedWidth(74)
        th_row.addWidget(self.cpu_threads_slider, 1)
        th_row.addWidget(self.cpu_threads_val)
        form.addRow(f"Thread CPU (maks {cpu_count}):", th_row)

        # NLLB beam size
        self.nllb_beam_combo = QComboBox()
        self.nllb_beam_combo.addItem("1 - Tercepat (Greedy)", 1)
        self.nllb_beam_combo.addItem("2 - Seimbang (Rekomendasi CPU)", 2)
        self.nllb_beam_combo.addItem("3 - Lebih akurat", 3)
        self.nllb_beam_combo.addItem("4 - Paling akurat (lebih lambat)", 4)
        form.addRow("Beam Size NLLB-200:", self.nllb_beam_combo)

        # Silence duration
        self.silence_spin = QDoubleSpinBox()
        self.silence_spin.setRange(0.25, 1.50)
        self.silence_spin.setSingleStep(0.05)
        self.silence_spin.setSuffix(" detik")
        form.addRow("Jeda Hening Potong Kalimat:", self.silence_spin)

        # Max chunk
        self.max_chunk_spin = QDoubleSpinBox()
        self.max_chunk_spin.setRange(2.0, 8.0)
        self.max_chunk_spin.setSingleStep(0.5)
        self.max_chunk_spin.setSuffix(" detik")
        form.addRow("Durasi Maks Potongan:", self.max_chunk_spin)

        # Energy threshold
        self.energy_spin = QDoubleSpinBox()
        self.energy_spin.setDecimals(3)
        self.energy_spin.setRange(0.003, 0.040)
        self.energy_spin.setSingleStep(0.001)
        form.addRow("Sensitivitas Audio (RMS):", self.energy_spin)

        # NLLB Repo ID
        self.nllb_repo_edit = QLineEdit()
        self.nllb_repo_edit.setPlaceholderText("mijuanlo/nllb-200-distilled-600M-ct2-int8")
        form.addRow("Repo HuggingFace NLLB-200:", self.nllb_repo_edit)

        # Local path override
        local_row = QHBoxLayout()
        self.nllb_local_edit = QLineEdit()
        self.nllb_local_edit.setPlaceholderText("(Opsional) Folder model NLLB-200 CT2 INT8 lokal...")
        self.browse_local_btn = QPushButton("Browse...")
        local_row.addWidget(self.nllb_local_edit, 1)
        local_row.addWidget(self.browse_local_btn)
        form.addRow("Folder Model Lokal:", local_row)

        layout.addLayout(form)

        note = QLabel(
            "Catatan CPU: Perubahan bahasa, beam size, jeda hening, durasi maks, dan sensitivitas audio "
            "berlaku langsung saat live. Perubahan model Whisper, thread CPU, atau repo NLLB berlaku "
            "saat menekan Hentikan lalu Mulai kembali."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #94A3B8; background: transparent;")
        layout.addWidget(note)
        layout.addStretch(1)
        return tab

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
        # Actions
        self.start_btn.clicked.connect(self.toggle_live_caption)
        self.overlay_toggle_btn.clicked.connect(self._on_overlay_toggle_clicked)
        self.lock_toggle_btn.clicked.connect(self._on_lock_toggle_clicked)
        self.wav_test_btn.clicked.connect(self._on_wav_test_clicked)
        self.tray_btn.clicked.connect(self._hide_to_tray)
        self.refresh_dev_btn.clicked.connect(self.refresh_audio_devices)

        # Config selectors
        self.source_lang_combo.currentIndexChanged.connect(self._on_settings_changed)
        self.target_lang_combo.currentIndexChanged.connect(self._on_settings_changed)
        self.target_lang_combo.lineEdit().editingFinished.connect(self._on_target_lang_edited)
        self.audio_device_combo.currentIndexChanged.connect(self._on_settings_changed)
        self.whisper_model_combo.currentIndexChanged.connect(self._on_settings_changed)

        # Transcript & quick test
        self.copy_btn.clicked.connect(self._copy_transcript)
        self.save_srt_btn.clicked.connect(self._save_srt)
        self.save_txt_btn.clicked.connect(self._save_txt)
        self.clear_btn.clicked.connect(self._clear_transcript)
        self.quick_run_btn.clicked.connect(self._run_quick_test)
        self.quick_input.returnPressed.connect(self._run_quick_test)

        # Overlay tab
        self.font_size_slider.valueChanged.connect(self._on_overlay_settings_changed)
        self.opacity_slider.valueChanged.connect(self._on_overlay_settings_changed)
        self.text_color_combo.currentIndexChanged.connect(self._on_overlay_settings_changed)
        self.max_lines_spin.valueChanged.connect(self._on_overlay_settings_changed)
        self.show_original_check.toggled.connect(self._on_overlay_settings_changed)
        self.auto_clear_spin.valueChanged.connect(self._on_overlay_settings_changed)
        self.preview_overlay_btn.clicked.connect(self._preview_overlay)
        self.reset_pos_btn.clicked.connect(self._reset_overlay_position)

        # Performance tab
        self.cpu_threads_slider.valueChanged.connect(self._on_settings_changed)
        self.nllb_beam_combo.currentIndexChanged.connect(self._on_settings_changed)
        self.silence_spin.valueChanged.connect(self._on_settings_changed)
        self.max_chunk_spin.valueChanged.connect(self._on_settings_changed)
        self.energy_spin.valueChanged.connect(self._on_settings_changed)
        self.nllb_repo_edit.editingFinished.connect(self._on_settings_changed)
        self.nllb_local_edit.editingFinished.connect(self._on_settings_changed)
        self.browse_local_btn.clicked.connect(self._browse_local_model)

        # Tray
        self.tray_show_action.triggered.connect(self._restore_from_tray)
        self.tray_start_action.triggered.connect(self.toggle_live_caption)
        self.tray_overlay_action.triggered.connect(lambda: self.set_overlay_visible(not self.cfg.overlay_visible))
        self.tray_lock_action.triggered.connect(lambda: self.set_overlay_locked(not self.cfg.overlay_locked))
        self.tray_quit_action.triggered.connect(self.close)
        self.tray_icon.activated.connect(self._on_tray_activated)

        # Pipeline bridge
        self.bridge.caption_received.connect(self._on_caption_event)
        self.bridge.status_changed.connect(self._on_status_changed)
        self.bridge.level_changed.connect(self._on_level_changed)
        self.bridge.error_occurred.connect(self._on_pipeline_error)
        self.bridge.latency_dropped.connect(self._on_latency_dropped)
        self.bridge.pipeline_finished.connect(self._on_pipeline_finished)
        self.bridge.quick_test_done.connect(self._on_quick_test_done)
        self.bridge.quick_test_error.connect(self._on_quick_test_error)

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
            "Buka Kunci Overlay" if self.cfg.overlay_locked else "Kunci Overlay (Tembus Klik)"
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
                    "WASAPI tidak tersedia di OS ini (gunakan 'Uji File .wav')",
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
        self.start_btn.setText("■  Hentikan Live Caption" if running else "▶  Mulai Live Caption")
        self.start_btn.style().unpolish(self.start_btn)
        self.start_btn.style().polish(self.start_btn)
        self.wav_test_btn.setEnabled(not running)

    def toggle_live_caption(self) -> None:
        if self.pipeline.is_running:
            self.status_pill.setText("Menghentikan...")
            self.pipeline.stop()
            self._set_running_ui(False)
            self.status_pill.setText("Siap")
            return

        self._collect_config_from_ui()
        save_config(self.cfg, self.config_path)
        if not self.cfg.overlay_visible:
            self.set_overlay_visible(True)
        self._set_running_ui(True)
        self.status_pill.setText("Memulai...")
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
        self._collect_config_from_ui()
        save_config(self.cfg, self.config_path)
        if not self.cfg.overlay_visible:
            self.set_overlay_visible(True)
        self._set_running_ui(True)
        self.status_pill.setText(f"Memuat file {Path(path).name}...")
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
        self._collect_config_from_ui()
        src_code = self._resolve_nllb_combo_code(self.quick_src_combo, "eng_Latn")
        tgt_code = self.cfg.target_lang
        cfg_copy = self.cfg.copy()

        self.quick_run_btn.setEnabled(False)
        self.quick_result_label.setText("Menjalankan NLLB-200 distilled 600M...")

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
            f"[{get_nllb_label(src_code)} → {get_nllb_label(tgt_code)} • {elapsed_ms:.0f} ms{cache_note}]\n{tgt_text}"
        )
        self.status_pill.setText(f"Siap • Tes NLLB {elapsed_ms:.0f}ms")
        if not self.cfg.overlay_visible:
            self.set_overlay_visible(True)
        self.overlay.push_caption(src_text, tgt_text)

    def _on_quick_test_error(self, message: str) -> None:
        self.quick_run_btn.setEnabled(True)
        self.quick_result_label.setText(f"Gagal: {message}")
        self.status_pill.setText("Error")
        QMessageBox.warning(self, "Tes NLLB-200 Gagal", message)

    def _on_caption_event(self, ev: CaptionEvent) -> None:
        self._events.append(ev)
        self.overlay.push_caption(ev.source_text, ev.translated_text)

        meta = f"[{ev.timestamp}] {ev.src_nllb} → {ev.tgt_nllb} (ASR {ev.asr_ms:.0f}ms | NLLB {ev.nllb_ms:.0f}ms)"
        block = (
            f"<div style='margin-bottom:10px;'>"
            f"<div style='color:#64748B; font-size:11px;'>{html.escape(meta)}</div>"
            f"<div style='color:#94A3B8; font-size:12px;'>{html.escape(ev.source_text)}</div>"
            f"<div style='color:#F8FAFC; font-size:14px; font-weight:600;'>{html.escape(ev.translated_text)}</div>"
            f"</div>"
        )
        self.transcript_view.append(block)
        cursor = self.transcript_view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.transcript_view.setTextCursor(cursor)

    def _on_status_changed(self, text: str) -> None:
        self.status_pill.setText(text)

    def _on_level_changed(self, rms: float) -> None:
        scaled = int(max(0, min(100, round(rms * 500.0))))
        self.vu_meter.setValue(scaled)

    def _on_latency_dropped(self, total_dropped: int) -> None:
        self.status_pill.setText(f"Live • Antrean penuh, {total_dropped} segmen lama dilewati")

    def _on_pipeline_error(self, message: str) -> None:
        self._set_running_ui(False)
        QMessageBox.warning(self, "Error Live Caption", message)

    def _on_pipeline_finished(self) -> None:
        self._set_running_ui(False)
        self.vu_meter.setValue(0)

    def _copy_transcript(self) -> None:
        text = export_to_txt(self._events, include_original=True)
        if text:
            QApplication.clipboard().setText(text)
            self.status_pill.setText("Transkrip disalin ke clipboard.")

    def _save_srt(self) -> None:
        if not self._events:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Simpan Subtitle SRT", "live_caption.srt", "SubRip (*.srt)")
        if path:
            Path(path).write_text(export_to_srt(self._events, include_original=False), encoding="utf-8")
            self.status_pill.setText(f"Disimpan: {Path(path).name}")

    def _save_txt(self) -> None:
        if not self._events:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Simpan Transkrip TXT", "live_caption.txt", "Text (*.txt)")
        if path:
            Path(path).write_text(export_to_txt(self._events, include_original=True), encoding="utf-8")
            self.status_pill.setText(f"Disimpan: {Path(path).name}")

    def _clear_transcript(self) -> None:
        self._events.clear()
        self.transcript_view.clear()
        self.overlay.clear_captions()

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
