"""Dark professional theme stylesheet inspired by the Micro Integrated logo."""

from __future__ import annotations

# Brand accents derived from assets/logo.png with WCAG-friendly button contrast
ACCENT_CYAN = "#0EA5E9"
ACCENT_CYAN_HOVER = "#38BDF8"
ACCENT_CYAN_PRIMARY = "#0284C7"
ACCENT_CYAN_PRIMARY_HOVER = "#0369A1"
ACCENT_CYAN_PRIMARY_PRESSED = "#075985"
ACCENT_AMBER = "#D9A426"
ERROR_RED = "#E05260"
SUCCESS_GREEN = "#2ECC71"

BG_DARKEST = "#0F131A"
BG_PANEL = "#161B24"
BG_CARD = "#1E2532"
BG_INPUT = "#121720"
BG_GUIDE_BAR = "#131822"
BORDER_SUBTLE = "#2B3547"
TEXT_PRIMARY = "#F1F5F9"
TEXT_SECONDARY = "#94A3B8"
TEXT_MUTED = "#64748B"

APP_STYLESHEET = f"""
QWidget {{
    background-color: {BG_DARKEST};
    color: {TEXT_PRIMARY};
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}}

QMainWindow {{
    background-color: {BG_DARKEST};
}}

/* Tooltips (dark instead of default bright Windows yellow/white) */
QToolTip {{
    background-color: #1F2937;
    color: #F8FAFC;
    border: 1px solid {ACCENT_CYAN};
    border-radius: 4px;
    padding: 5px 8px;
    font-size: 12px;
}}

/* Top header bar */
QFrame#TopBar {{
    background-color: {BG_PANEL};
    border-bottom: 1px solid {BORDER_SUBTLE};
}}

QFrame#LogoBadge {{
    background-color: #FFFFFF;
    border-radius: 8px;
    border: 1px solid #CBD5E1;
}}

QLabel#AppTitle {{
    background-color: transparent;
    color: #FFFFFF;
    font-size: 18px;
    font-weight: 700;
    letter-spacing: 0.2px;
}}

QLabel#AppSubtitle {{
    background-color: transparent;
    color: {TEXT_SECONDARY};
    font-size: 11px;
}}

/* Controls guide strip under navbar */
QFrame#GuideStrip {{
    background-color: {BG_GUIDE_BAR};
    border-bottom: 1px solid {BORDER_SUBTLE};
}}

QLabel#KeyBadge {{
    background-color: #1F2937;
    color: #38BDF8;
    border: 1px solid #334155;
    border-radius: 4px;
    font-family: "Consolas", "Segoe UI", monospace;
    font-size: 10px;
    font-weight: 600;
    padding: 2px 6px;
}}

QLabel#GuideText {{
    background-color: transparent;
    color: #CBD5E1;
    font-size: 11px;
    padding-right: 10px;
}}

/* Side panels */
QFrame#LeftPanel {{
    background-color: {BG_PANEL};
    border-right: 1px solid {BORDER_SUBTLE};
}}

QFrame#OutputPanel {{
    background-color: {BG_PANEL};
    border-left: 1px solid {BORDER_SUBTLE};
}}

QFrame#PanelGroup {{
    background-color: {BG_CARD};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 8px;
}}

QLabel#PanelSectionTitle {{
    background-color: transparent;
    color: #7DD3FC;
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.9px;
    padding-bottom: 2px;
}}

QLabel#ActiveFileLabel {{
    background-color: {BG_INPUT};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 6px;
    padding: 7px 9px;
    font-size: 12px;
}}

/* Standard action buttons */
QPushButton {{
    background-color: #252E3E;
    color: {TEXT_PRIMARY};
    border: 1px solid #364257;
    border-radius: 6px;
    padding: 8px 11px;
    font-weight: 500;
    text-align: left;
}}

QPushButton:hover {{
    background-color: #2E3A4E;
    border-color: {ACCENT_CYAN};
    color: #FFFFFF;
}}

QPushButton:pressed {{
    background-color: #1F2734;
}}

QPushButton:disabled {{
    background-color: #171D27;
    color: {TEXT_MUTED};
    border-color: #222B39;
}}

/* Primary accent buttons (Upload Point Cloud, Render) - high-contrast WHITE text */
QPushButton#PrimaryButton {{
    background-color: {ACCENT_CYAN_PRIMARY};
    color: #FFFFFF;
    border: 1px solid #38BDF8;
    border-radius: 6px;
    padding: 9px 12px;
    font-weight: 600;
    text-align: left;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {ACCENT_CYAN_PRIMARY_HOVER};
    border-color: #7DD3FC;
    color: #FFFFFF;
}}

QPushButton#PrimaryButton:pressed {{
    background-color: {ACCENT_CYAN_PRIMARY_PRESSED};
    color: #FFFFFF;
}}

QPushButton#PrimaryButton:disabled {{
    background-color: #1A2836;
    color: #5E7B91;
    border-color: #24384B;
}}

/* Secondary amber button (Send to Server) */
QPushButton#AccentOutlineButton {{
    background-color: #262115;
    color: #FCD34D;
    border: 1px solid #B4831D;
    font-weight: 600;
}}

QPushButton#AccentOutlineButton:hover {{
    background-color: #362D18;
    border-color: #FBBF24;
    color: #FEF3C7;
}}

QPushButton#AccentOutlineButton:disabled {{
    background-color: #171D27;
    color: {TEXT_MUTED};
    border-color: #222B39;
}}

/* Compact & navbar buttons */
QPushButton#CompactButton {{
    padding: 5px 6px;
    font-size: 12px;
    text-align: center;
}}

QPushButton#GuideButton {{
    background-color: #1E293B;
    color: #E0F2FE;
    border: 1px solid #0284C7;
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 600;
    text-align: center;
}}

QPushButton#GuideButton:hover {{
    background-color: #0284C7;
    color: #FFFFFF;
}}

QPushButton#CancelButton {{
    background-color: #3A1F24;
    color: #FDA4AF;
    border: 1px solid #991B1B;
    padding: 3px 10px;
    font-size: 12px;
    text-align: center;
}}

QPushButton#CancelButton:hover {{
    background-color: #4C252C;
    border-color: {ERROR_RED};
    color: #FFFFFF;
}}

/* Output panel cards & labels */
QScrollArea {{
    border: none;
    background-color: transparent;
}}

QWidget#OutputContent,
QWidget#LeftPanelContent {{
    background-color: {BG_PANEL};
}}

QFrame#MetricCard {{
    background-color: {BG_CARD};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 6px;
}}

QFrame#WarningCard {{
    background-color: #332712;
    border: 1px solid {ACCENT_AMBER};
    border-radius: 6px;
}}

QLabel#MetricKey {{
    background-color: transparent;
    color: {TEXT_SECONDARY};
    font-size: 11px;
}}

QLabel#MetricValue {{
    background-color: transparent;
    color: {TEXT_PRIMARY};
    font-size: 13px;
    font-weight: 500;
}}

QLabel#WarningText {{
    background-color: transparent;
    color: #FCD34D;
    font-size: 12px;
    font-weight: 500;
}}

/* Viewport container */
QFrame#ViewportContainer {{
    background-color: {BG_DARKEST};
    border: none;
}}

QLabel#ViewportPlaceholder {{
    background-color: transparent;
    color: {TEXT_SECONDARY};
    font-size: 14px;
}}

/* Bottom status bar */
QStatusBar {{
    background-color: {BG_PANEL};
    border-top: 1px solid {BORDER_SUBTLE};
    color: {TEXT_SECONDARY};
    font-size: 12px;
    padding: 2px 8px;
}}

QStatusBar::item {{
    border: none;
}}

QLabel#StatusMetric {{
    background-color: transparent;
    color: {TEXT_PRIMARY};
    padding: 0px 8px;
    font-size: 12px;
}}

QProgressBar {{
    background-color: {BG_INPUT};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 4px;
    height: 14px;
    text-align: center;
    color: #FFFFFF;
    font-size: 10px;
}}

QProgressBar::chunk {{
    background-color: {ACCENT_CYAN};
    border-radius: 3px;
}}

/* Sleek dark scrollbar */
QScrollBar:vertical {{
    background: {BG_PANEL};
    width: 8px;
    margin: 0px;
    border: none;
}}

QScrollBar::handle:vertical {{
    background: #334155;
    min-height: 28px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical:hover {{
    background: #475569;
}}

QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {{
    background: none;
}}

/* Compact Phase 5 controls */
QPushButton#ToggleButton {{
    padding: 5px 8px;
    font-size: 12px;
    text-align: center;
}}

QPushButton#ToggleButton:checked {{
    background-color: #0E4160;
    color: #FFFFFF;
    border: 1px solid {ACCENT_CYAN};
    font-weight: 600;
}}

QComboBox, QSpinBox, QDoubleSpinBox {{
    background-color: {BG_INPUT};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 5px;
    padding: 4px 7px;
    font-size: 12px;
}}

QComboBox QAbstractItemView {{
    background-color: {BG_CARD};
    color: {TEXT_PRIMARY};
    selection-background-color: {ACCENT_CYAN_PRIMARY};
    selection-color: #FFFFFF;
    border: 1px solid {BORDER_SUBTLE};
}}

QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    color: {TEXT_MUTED};
    border-color: #222B39;
}}

QCheckBox {{
    background-color: transparent;
    color: {TEXT_PRIMARY};
    font-size: 12px;
    spacing: 7px;
}}

QCheckBox:disabled {{
    color: {TEXT_MUTED};
}}

QSlider::groove:horizontal {{
    height: 4px;
    background: {BORDER_SUBTLE};
    border-radius: 2px;
}}

QSlider::handle:horizontal {{
    width: 12px;
    margin: -4px 0;
    background: {ACCENT_CYAN};
    border-radius: 6px;
}}

QSlider::sub-page:horizontal {{
    background: {ACCENT_CYAN};
    border-radius: 2px;
}}

QLabel#ToolReadout {{
    background-color: {BG_INPUT};
    color: #FDE68A;
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 5px;
    padding: 6px 8px;
    font-size: 11px;
}}
"""
