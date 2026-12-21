"""Monochrome studio QSS stylesheet for NLLB-200 Live Caption."""

DARK_STYLESHEET = """
QWidget {
    background-color: #0B0B0C;
    color: #F4F4F5;
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 13px;
}

QMainWindow {
    background-color: #0B0B0C;
}

QFrame#Hairline {
    background-color: #242427;
    max-height: 1px;
    min-height: 1px;
    border: none;
}

QFrame#SignalStrip {
    background-color: #111113;
    border-top: 1px solid #242427;
    border-bottom: 1px solid #242427;
    border-left: none;
    border-right: none;
    border-radius: 0px;
}

QFrame#EmptyStatePanel {
    background-color: #0E0E10;
    border: 1px solid #242427;
    border-radius: 8px;
}

QFrame#ErrorBanner {
    background-color: #231214;
    border: 1px solid #7F1D1D;
    border-radius: 6px;
}

QLabel#ErrorText {
    color: #FCA5A5;
    background: transparent;
    font-size: 12px;
}

QPushButton#ErrorDismissBtn {
    background-color: #3B181C;
    color: #FEE2E2;
    border: 1px solid #991B1B;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 500;
    min-height: 18px;
}

QPushButton#ErrorDismissBtn:hover {
    background-color: #502026;
    border-color: #FCA5A5;
}

QPushButton#ErrorDismissBtn:focus {
    border: 1px solid #FAFAFA;
}

QLabel#AppTitle {
    font-size: 17px;
    font-weight: 700;
    color: #F4F4F5;
    background: transparent;
}

QLabel#EngineSpec {
    font-size: 12px;
    font-weight: 400;
    color: #94949C;
    background: transparent;
}

QLabel#StatusDot {
    min-width: 8px;
    max-width: 8px;
    min-height: 8px;
    max-height: 8px;
    border-radius: 4px;
    background-color: #52525B;
}

QLabel#StatusDot[state="idle"] {
    background-color: #52525B;
}

QLabel#StatusDot[state="loading"] {
    background-color: #A1A1AA;
}

QLabel#StatusDot[state="live"] {
    background-color: #FAFAFA;
}

QLabel#StatusDot[state="error"] {
    background-color: #EF4444;
}

QLabel#StatusText {
    font-size: 12px;
    font-weight: 500;
    color: #E4E4E7;
    background: transparent;
}

QLabel#FieldLabel {
    font-size: 12px;
    font-weight: 600;
    color: #A1A1AA;
    background: transparent;
}

QLabel#GroupTitle {
    font-size: 13px;
    font-weight: 700;
    color: #F4F4F5;
    background: transparent;
}

QLabel#HintText {
    font-size: 12px;
    color: #94949C;
    background: transparent;
}

QLabel#EmptyTitle {
    font-size: 15px;
    font-weight: 600;
    color: #F4F4F5;
    background: transparent;
}

QLabel#EmptyBody {
    font-size: 13px;
    color: #A1A1AA;
    background: transparent;
}

QLabel#MonoValue, QLabel#MetaText {
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    color: #A1A1AA;
    background: transparent;
}

QLabel#QuickResult {
    font-size: 12px;
    color: #D4D4D8;
    background: transparent;
}

QPushButton {
    background-color: #161618;
    color: #E4E4E7;
    border: 1px solid #2E2E32;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 500;
    min-height: 20px;
}

QPushButton:hover {
    background-color: #1F1F23;
    border-color: #52525B;
    color: #FAFAFA;
}

QPushButton:pressed {
    background-color: #0E0E10;
}

QPushButton:focus {
    border: 1px solid #FAFAFA;
}

QPushButton:disabled {
    color: #6E6E76;
    background-color: #111113;
    border-color: #1E1E22;
}

QPushButton#StartBtn {
    background-color: #F4F4F5;
    color: #0B0B0C;
    border: 1px solid #F4F4F5;
    border-radius: 6px;
    padding: 8px 18px;
    font-size: 13px;
    font-weight: 700;
}

QPushButton#StartBtn:hover {
    background-color: #FFFFFF;
    border-color: #FFFFFF;
}

QPushButton#StartBtn:pressed {
    background-color: #D4D4D8;
    border-color: #D4D4D8;
}

QPushButton#StartBtn:focus {
    border: 2px solid #A1A1AA;
}

QPushButton#StartBtn[running="true"] {
    background-color: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #B91C1C;
}

QPushButton#StartBtn[running="true"]:hover {
    background-color: #991B1B;
    border-color: #991B1B;
}

QPushButton#StartBtn[running="true"]:focus {
    border: 2px solid #FCA5A5;
}

QPushButton#AccentBtn {
    background-color: #27272A;
    color: #FAFAFA;
    border: 1px solid #52525B;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 600;
}

QPushButton#AccentBtn:hover {
    background-color: #3F3F46;
    border-color: #A1A1AA;
}

QPushButton#AccentBtn:pressed {
    background-color: #18181B;
}

QPushButton#AccentBtn:focus {
    border: 1px solid #FAFAFA;
}

QPushButton#AccentBtn:disabled {
    color: #6E6E76;
    background-color: #141416;
    border-color: #242427;
}

QPushButton#ToggleBtn {
    font-weight: 600;
}

QPushButton#ToggleBtn:checked {
    background-color: #27272A;
    border: 1px solid #D4D4D8;
    color: #FAFAFA;
}

QPushButton#ToggleBtn:checked:hover {
    background-color: #323236;
    border-color: #FAFAFA;
}

QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {
    background-color: #0E0E10;
    color: #F4F4F5;
    border: 1px solid #2A2A2E;
    border-radius: 6px;
    padding: 6px 10px;
    min-height: 20px;
}

QComboBox {
    padding-right: 26px;
}

QComboBox:hover, QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover {
    border-color: #52525B;
}

QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #FAFAFA;
}

QComboBox QAbstractItemView {
    background-color: #141416;
    color: #F4F4F5;
    border: 1px solid #3F3F46;
    selection-background-color: #F4F4F5;
    selection-color: #0B0B0C;
    outline: 0;
}

QTextBrowser, QPlainTextEdit {
    background-color: #0E0E10;
    color: #F4F4F5;
    border: 1px solid #242427;
    border-radius: 8px;
    padding: 12px;
}

QScrollArea {
    background: transparent;
    border: none;
}

QScrollArea > QWidget > QWidget {
    background: transparent;
}

QScrollBar:vertical {
    background: #0E0E10;
    width: 8px;
    margin: 2px 0;
    border: none;
}

QScrollBar::handle:vertical {
    background: #3F3F46;
    min-height: 24px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #52525B;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
    height: 0px;
}

QTabWidget::pane {
    background-color: #0B0B0C;
    border: none;
    border-top: 1px solid #242427;
    top: -1px;
}

QTabBar::tab {
    background: transparent;
    color: #94949C;
    border: none;
    border-bottom: 2px solid transparent;
    padding: 10px 16px;
    margin-right: 6px;
    font-weight: 600;
}

QTabBar::tab:selected {
    color: #FAFAFA;
    border-bottom: 2px solid #FAFAFA;
}

QTabBar::tab:hover:!selected {
    color: #E4E4E7;
}

QTabBar::tab:focus {
    color: #FAFAFA;
}

QProgressBar#VuMeter {
    background-color: #18181B;
    border: 1px solid #2A2A2E;
    border-radius: 3px;
    height: 6px;
    text-align: center;
}

QProgressBar#VuMeter::chunk {
    background-color: #E4E4E7;
    border-radius: 2px;
}

QSlider {
    background: transparent;
    border: none;
    min-height: 20px;
}

QSlider::groove:horizontal {
    height: 4px;
    background: #27272A;
    border: none;
    border-radius: 2px;
}

QSlider::sub-page:horizontal {
    background: #E4E4E7;
    border: none;
    border-radius: 2px;
}

QSlider::add-page:horizontal {
    background: #27272A;
    border: none;
    border-radius: 2px;
}

QSlider::handle:horizontal {
    width: 14px;
    height: 14px;
    margin: -5px 0;
    background: #FAFAFA;
    border: 2px solid #0B0B0C;
    border-radius: 7px;
}

QSlider::handle:horizontal:hover {
    background: #FFFFFF;
}

QSlider:focus::handle:horizontal {
    border: 2px solid #A1A1AA;
}

QCheckBox {
    spacing: 8px;
    background: transparent;
    color: #E4E4E7;
}

QCheckBox:focus {
    color: #FFFFFF;
}
"""
