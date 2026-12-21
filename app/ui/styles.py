"""Modern dark studio QSS stylesheet for NLLB-200 Live Caption."""

DARK_STYLESHEET = """
QWidget {
    background-color: #0F172A;
    color: #F1F5F9;
    font-family: "Segoe UI", "Inter", "Noto Sans", sans-serif;
    font-size: 13px;
}

QMainWindow {
    background-color: #0F172A;
}

QFrame#Card {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-radius: 12px;
}

QLabel#AppTitle {
    font-size: 20px;
    font-weight: 700;
    color: #F8FAFC;
    background: transparent;
}

QLabel#SubtitleBadge {
    font-size: 11px;
    font-weight: 600;
    color: #38BDF8;
    background-color: rgba(56, 189, 248, 0.14);
    border: 1px solid rgba(56, 189, 248, 0.35);
    border-radius: 10px;
    padding: 3px 10px;
}

QLabel#StatusPill {
    font-size: 12px;
    font-weight: 600;
    color: #E2E8F0;
    background-color: #0F172A;
    border: 1px solid #334155;
    border-radius: 12px;
    padding: 5px 12px;
}

QLabel#SectionLabel {
    font-size: 11px;
    font-weight: 700;
    color: #94A3B8;
    text-transform: uppercase;
    letter-spacing: 0.6px;
    background: transparent;
}

QPushButton {
    background-color: #1E293B;
    color: #F1F5F9;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #273549;
    border-color: #475569;
}

QPushButton:pressed {
    background-color: #0F172A;
}

QPushButton:disabled {
    color: #64748B;
    background-color: #162032;
    border-color: #1E293B;
}

QPushButton#StartBtn {
    background-color: #22C55E;
    color: #052E16;
    border: none;
    border-radius: 10px;
    padding: 10px 20px;
    font-size: 14px;
    font-weight: 700;
}

QPushButton#StartBtn:hover {
    background-color: #4ADE80;
}

QPushButton#StartBtn[running="true"] {
    background-color: #EF4444;
    color: #FFFFFF;
}

QPushButton#StartBtn[running="true"]:hover {
    background-color: #F87171;
}

QPushButton#AccentBtn {
    background-color: #0284C7;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 8px 16px;
    font-weight: 600;
}

QPushButton#AccentBtn:hover {
    background-color: #0EA5E9;
}

QPushButton#ToggleBtn:checked {
    background-color: rgba(56, 189, 248, 0.2);
    border-color: #38BDF8;
    color: #7DD3FC;
}

QComboBox, QLineEdit, QSpinBox {
    background-color: #0F172A;
    color: #F8FAFC;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 20px;
}

QComboBox:hover, QLineEdit:hover, QSpinBox:hover {
    border-color: #475569;
}

QComboBox:focus, QLineEdit:focus, QSpinBox:focus {
    border-color: #38BDF8;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #1E293B;
    color: #F8FAFC;
    border: 1px solid #475569;
    selection-background-color: #0284C7;
    selection-color: #FFFFFF;
}

QTextBrowser, QPlainTextEdit {
    background-color: #0B1120;
    color: #F1F5F9;
    border: 1px solid #334155;
    border-radius: 10px;
    padding: 10px;
}

QTabWidget::pane {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-radius: 12px;
    top: -1px;
}

QTabBar::tab {
    background-color: #0F172A;
    color: #94A3B8;
    border: 1px solid #334155;
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 8px 18px;
    margin-right: 4px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #1E293B;
    color: #38BDF8;
    border-color: #334155;
}

QTabBar::tab:hover:!selected {
    color: #E2E8F0;
}

QProgressBar#VuMeter {
    background-color: #0F172A;
    border: 1px solid #334155;
    border-radius: 5px;
    height: 10px;
    text-align: center;
}

QProgressBar#VuMeter::chunk {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #22C55E,
        stop: 0.7 #38BDF8,
        stop: 1 #F59E0B
    );
    border-radius: 4px;
}

QSlider::groove:horizontal {
    height: 6px;
    background: #0F172A;
    border: 1px solid #334155;
    border-radius: 3px;
}

QSlider::sub-page:horizontal {
    background: #38BDF8;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    width: 16px;
    height: 16px;
    margin: -6px 0;
    background: #F8FAFC;
    border: 2px solid #0284C7;
    border-radius: 8px;
}

QCheckBox {
    spacing: 8px;
    background: transparent;
}

QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border-radius: 5px;
    border: 1px solid #475569;
    background-color: #0F172A;
}

QCheckBox::indicator:checked {
    background-color: #38BDF8;
    border-color: #38BDF8;
}
"""
