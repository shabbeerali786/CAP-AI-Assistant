"""Shared constants, styling, and helper utilities for the CAP AI UI package."""

from pathlib import Path
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QWidget

from modules.app_paths import get_resource_path

APP_NAME = "CAP AI"
APP_SUBTITLE = "Computer Assistance Platform"
APP_VERSION = "1.0.0"
SYSTEM_NAME = "Windows"
THEME_NAME = "Futuristic Dark (Cyan & Electric Blue)"

WELCOME_MESSAGE = "Hello! I am CAP AI, your personal computer assistant."
DEFAULT_REPLY = "CAP AI interface is ready. More capabilities will be added soon."

BASE_DIR = get_resource_path(".")
ICONS_DIR = get_resource_path("assets/icons")


def get_icon(filename: str) -> QIcon:
    """Return a QIcon loaded from the bundled assets/icons directory."""
    icon_file = get_resource_path(Path("assets/icons") / filename)
    if icon_file.exists():
        return QIcon(str(icon_file))
    return QIcon()


def get_app_window_icon() -> QIcon:
    """Return the multi-resolution Windows .ico icon with SVG fallback."""
    ico = get_icon("cap_ai.ico")
    if not ico.isNull():
        return ico
    return get_icon("cap_ai_logo.svg")


def apply_neon_glow(
    widget: QWidget,
    color_hex: str = "#00E5FF",
    blur_radius: int = 24,
    alpha: int = 90,
) -> QGraphicsDropShadowEffect:
    """Attach a subtle neon glow drop-shadow effect to a widget."""
    glow = QGraphicsDropShadowEffect(widget)
    color = QColor(color_hex)
    color.setAlpha(alpha)
    glow.setColor(color)
    glow.setBlurRadius(blur_radius)
    glow.setOffset(0, 0)
    widget.setGraphicsEffect(glow)
    return glow


def get_app_stylesheet() -> str:
    """Return the global QSS stylesheet for CAP AI."""
    return """
    QMainWindow, QWidget#RootContainer {
        background-color: #060913;
        color: #E2E8F0;
        font-family: "Segoe UI", "Inter", Arial, sans-serif;
        font-size: 14px;
    }

    /* ---------- Sidebar ---------- */
    QFrame#Sidebar {
        background-color: #0A1020;
        border-right: 1px solid #16233B;
    }

    QLabel#BrandTitle {
        color: #F8FAFC;
        font-size: 20px;
        font-weight: 700;
        letter-spacing: 1px;
    }

    QLabel#BrandSubtitle {
        color: #38BDF8;
        font-size: 11px;
        font-weight: 500;
    }

    QPushButton#NewChatBtn {
        background: qlineargradient(
            x1: 0, y1: 0, x2: 1, y2: 1,
            stop: 0 #00E5FF, stop: 1 #2979FF
        );
        color: #050811;
        border: none;
        border-radius: 12px;
        padding: 12px 16px;
        font-size: 14px;
        font-weight: 700;
        text-align: left;
    }

    QPushButton#NewChatBtn:hover {
        background: qlineargradient(
            x1: 0, y1: 0, x2: 1, y2: 1,
            stop: 0 #33ECFF, stop: 1 #448AFF
        );
    }

    QPushButton#NewChatBtn:pressed {
        background: #00B8D4;
    }

    QPushButton#SidebarNavBtn {
        background-color: transparent;
        color: #94A3B8;
        border: 1px solid transparent;
        border-radius: 10px;
        padding: 11px 14px;
        font-size: 14px;
        font-weight: 500;
        text-align: left;
    }

    QPushButton#SidebarNavBtn:hover {
        background-color: #111C33;
        color: #E2E8F0;
        border: 1px solid #1E3A5F;
    }

    QPushButton#SidebarNavBtn:checked {
        background-color: #0F203D;
        color: #00E5FF;
        border: 1px solid #00B8FF;
        font-weight: 600;
    }

    QFrame#SidebarFooterCard {
        background-color: #0E172B;
        border: 1px solid #1A2B49;
        border-radius: 12px;
    }

    /* ---------- Header & Cards ---------- */
    QFrame#TopHeader {
        background-color: #0A1020;
        border: 1px solid #16233B;
        border-radius: 16px;
    }

    QLabel#PageTitle {
        color: #F8FAFC;
        font-size: 18px;
        font-weight: 700;
    }

    QLabel#PageSubtitle {
        color: #64748B;
        font-size: 12px;
    }

    QFrame#GlassCard {
        background-color: #0B1224;
        border: 1px solid #182847;
        border-radius: 16px;
    }

    QFrame#HeroCard {
        background: qlineargradient(
            x1: 0, y1: 0, x2: 1, y2: 1,
            stop: 0 #0B152C, stop: 1 #081020
        );
        border: 1px solid #16375E;
        border-radius: 18px;
    }

    QLabel#WelcomeTitle {
        color: #F8FAFC;
        font-size: 18px;
        font-weight: 600;
    }

    QLabel#WelcomeHint {
        color: #7DD3FC;
        font-size: 13px;
    }

    /* ---------- Chat Area ---------- */
    QScrollArea#ChatScrollArea {
        background-color: transparent;
        border: none;
    }

    QWidget#ChatMessagesContainer {
        background-color: transparent;
    }

    QFrame#UserBubble {
        background: qlineargradient(
            x1: 0, y1: 0, x2: 1, y2: 1,
            stop: 0 #163A70, stop: 1 #1D4ED8
        );
        border: 1px solid #3B82F6;
        border-radius: 16px;
    }

    QFrame#AssistantBubble {
        background-color: #0E182E;
        border: 1px solid #164E63;
        border-radius: 16px;
    }

    QLabel#BubbleSenderUser {
        color: #93C5FD;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.5px;
    }

    QLabel#BubbleSenderAssistant {
        color: #00E5FF;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.5px;
    }

    QLabel#BubbleTime {
        color: #64748B;
        font-size: 11px;
    }

    QLabel#BubbleText {
        color: #F1F5F9;
        font-size: 14px;
        line-height: 1.4;
    }

    QFrame#InputBar {
        background-color: #0B1326;
        border: 1px solid #1E3A5F;
        border-radius: 16px;
    }

    QLineEdit#ChatInput {
        background-color: transparent;
        color: #F8FAFC;
        border: none;
        padding: 8px 6px;
        font-size: 14px;
    }

    QPushButton#SendBtn {
        background: qlineargradient(
            x1: 0, y1: 0, x2: 1, y2: 1,
            stop: 0 #00E5FF, stop: 1 #2979FF
        );
        color: #050811;
        border: none;
        border-radius: 11px;
        padding: 10px 18px;
        font-size: 13px;
        font-weight: 700;
    }

    QPushButton#SendBtn:hover {
        background: qlineargradient(
            x1: 0, y1: 0, x2: 1, y2: 1,
            stop: 0 #4DF0FF, stop: 1 #448AFF
        );
    }

    QPushButton#SendBtn:pressed {
        background: #00B8D4;
    }

    QPushButton#ClearChatBtn {
        background-color: #101B33;
        color: #CBD5E1;
        border: 1px solid #1E3154;
        border-radius: 10px;
        padding: 8px 14px;
        font-size: 13px;
        font-weight: 600;
    }

    QPushButton#ClearChatBtn:hover {
        background-color: #162544;
        color: #00E5FF;
        border: 1px solid #00B8FF;
    }

    QPushButton#MicBtn {
        background-color: #10203D;
        color: #38BDF8;
        border: 1px solid #1E3A5F;
        border-radius: 11px;
        padding: 9px;
    }

    QPushButton#MicBtn:hover {
        background-color: #162B52;
        border: 1px solid #00E5FF;
    }

    QPushButton#MicBtn:checked {
        background-color: #083344;
        border: 2px solid #00E5FF;
    }

    QPushButton#MicBtn:disabled {
        background-color: #0C1324;
        color: #475569;
        border: 1px dashed #22304D;
    }

    QPushButton#StopSpeakBtn {
        background-color: #101B33;
        color: #7DD3FC;
        border: 1px solid #1E3A5F;
        border-radius: 10px;
        padding: 8px 14px;
        font-size: 13px;
        font-weight: 600;
    }

    QPushButton#StopSpeakBtn:hover:enabled {
        background-color: #162544;
        color: #00E5FF;
        border: 1px solid #00E5FF;
    }

    QPushButton#StopSpeakBtn:disabled {
        background-color: #0B1222;
        color: #475569;
        border: 1px solid #16233B;
    }

    QFrame#VoiceStatusBar {
        background-color: #09172E;
        border: 1px solid #00B8FF;
        border-radius: 12px;
    }

    /* ---------- Right Info Panel ---------- */
    QFrame#InfoPanel {
        background-color: #0A1020;
        border-left: 1px solid #16233B;
    }

    QLabel#SectionHeader {
        color: #7DD3FC;
        font-size: 12px;
        font-weight: 700;
        letter-spacing: 1px;
    }

    QFrame#InfoCard {
        background-color: #0E172C;
        border: 1px solid #182A4A;
        border-radius: 14px;
    }

    QLabel#InfoLabel {
        color: #64748B;
        font-size: 12px;
        font-weight: 600;
    }

    QLabel#InfoValue {
        color: #F1F5F9;
        font-size: 14px;
        font-weight: 600;
    }

    QLabel#ClockTime {
        color: #00E5FF;
        font-size: 22px;
        font-weight: 700;
    }

    QLabel#ClockDate {
        color: #94A3B8;
        font-size: 12px;
    }

    QFrame#CapabilityItem {
        background-color: #0A1120;
        border: 1px dashed #1D2D4D;
        border-radius: 10px;
    }

    QLabel#CapabilityTitle {
        color: #64748B;
        font-size: 13px;
        font-weight: 500;
    }

    QLabel#InactiveBadge {
        background-color: #111C33;
        color: #475569;
        border: 1px solid #1E2D4A;
        border-radius: 8px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 600;
    }

    QLabel#ActiveCapabilityBadge {
        background-color: #082F49;
        color: #00E5FF;
        border: 1px solid #00B8FF;
        border-radius: 8px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 700;
    }

    /* ---------- File Search Results & Progress ---------- */
    QListWidget#SearchResultsList {
        background-color: #081021;
        border: 1px solid #173054;
        border-radius: 10px;
        padding: 4px;
        color: #E2E8F0;
        outline: none;
    }

    QListWidget#SearchResultsList::item {
        background-color: #0C162C;
        border: 1px solid #16294A;
        border-radius: 8px;
        padding: 8px 10px;
        margin: 3px 2px;
        color: #E2E8F0;
    }

    QListWidget#SearchResultsList::item:hover {
        background-color: #122140;
        border: 1px solid #38BDF8;
    }

    QListWidget#SearchResultsList::item:selected {
        background-color: #0F294A;
        border: 1px solid #00E5FF;
        color: #FFFFFF;
    }

    QPushButton#OpenResultBtn {
        background: qlineargradient(
            x1: 0, y1: 0, x2: 1, y2: 1,
            stop: 0 #00E5FF, stop: 1 #2979FF
        );
        color: #050811;
        border: none;
        border-radius: 9px;
        padding: 7px 14px;
        font-size: 12px;
        font-weight: 700;
    }

    QPushButton#OpenResultBtn:hover {
        background: qlineargradient(
            x1: 0, y1: 0, x2: 1, y2: 1,
            stop: 0 #4DF0FF, stop: 1 #448AFF
        );
    }

    QPushButton#OpenResultBtn:disabled {
        background: #13203B;
        color: #475569;
    }

    QProgressBar#SearchProgressBar {
        background-color: #081021;
        border: 1px solid #16325C;
        border-radius: 5px;
        height: 8px;
        text-align: center;
    }

    QProgressBar#SearchProgressBar::chunk {
        background: qlineargradient(
            x1: 0, y1: 0, x2: 1, y2: 0,
            stop: 0 #00E5FF, stop: 1 #2979FF
        );
        border-radius: 4px;
    }

    /* ---------- Settings, History & About ---------- */
    QFrame#SettingRowCard {
        background-color: #0D162B;
        border: 1px solid #182A4A;
        border-radius: 14px;
    }

    QFrame#SettingRowCard:hover {
        border: 1px solid #254B7A;
    }

    QCheckBox#NeonToggle {
        color: #CBD5E1;
        font-size: 13px;
        font-weight: 500;
        spacing: 8px;
    }

    QCheckBox#NeonToggle::indicator {
        width: 18px;
        height: 18px;
        border-radius: 5px;
        border: 1px solid #2563EB;
        background-color: #081020;
    }

    QCheckBox#NeonToggle::indicator:checked {
        background-color: #00E5FF;
        border: 1px solid #00E5FF;
    }

    QPushButton#SecondaryBtn {
        background-color: #10203D;
        color: #38BDF8;
        border: 1px solid #1D4ED8;
        border-radius: 10px;
        padding: 8px 14px;
        font-size: 13px;
        font-weight: 600;
    }

    QPushButton#SecondaryBtn:hover {
        background-color: #172E56;
        border: 1px solid #00E5FF;
        color: #00E5FF;
    }

    /* ---------- AI Confirmation & Header Controls ---------- */
    QFrame#ActionConfirmCard {
        background-color: #081226;
        border: 1px solid #1E40AF;
        border-radius: 10px;
    }

    QPushButton#ConfirmActionBtn {
        background: qlineargradient(
            x1: 0, y1: 0, x2: 1, y2: 1,
            stop: 0 #00E5FF, stop: 1 #2979FF
        );
        color: #050811;
        border: none;
        border-radius: 8px;
        padding: 6px 14px;
        font-size: 12px;
        font-weight: 700;
    }

    QPushButton#ConfirmActionBtn:hover {
        background: qlineargradient(
            x1: 0, y1: 0, x2: 1, y2: 1,
            stop: 0 #4DF0FF, stop: 1 #448AFF
        );
    }

    QPushButton#ConfirmActionBtn:disabled {
        background: #13203B;
        color: #475569;
    }

    QPushButton#CancelActionBtn {
        background-color: #101B33;
        color: #94A3B8;
        border: 1px solid #1E3154;
        border-radius: 8px;
        padding: 6px 14px;
        font-size: 12px;
        font-weight: 600;
    }

    QPushButton#CancelActionBtn:hover {
        border: 1px solid #64748B;
        color: #E2E8F0;
    }

    QPushButton#CancelActionBtn:disabled {
        color: #475569;
    }

    /* ---------- Scrollbars ---------- */
    QScrollBar:vertical {
        background: transparent;
        width: 8px;
        margin: 4px 0;
    }

    QScrollBar::handle:vertical {
        background: #1E3256;
        border-radius: 4px;
        min-height: 24px;
    }

    QScrollBar::handle:vertical:hover {
        background: #00B8FF;
    }

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
        height: 0px;
    }
    """
