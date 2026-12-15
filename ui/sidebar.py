"""Sidebar navigation component for CAP AI."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from ui import (
    APP_NAME,
    APP_SUBTITLE,
    APP_VERSION,
    apply_neon_glow,
    get_icon,
)


class Sidebar(QFrame):
    """Left navigation sidebar with branding, New Chat, and page links."""

    new_chat_requested = Signal()
    page_selected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(256)
        self._nav_buttons: dict[str, QPushButton] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 22, 18, 18)
        layout.setSpacing(14)

        # Brand header with logo and title
        brand_row = QHBoxLayout()
        brand_row.setSpacing(12)

        logo_label = QLabel()
        logo_pixmap = get_icon("cap_ai_logo.svg").pixmap(QSize(42, 42))
        logo_label.setPixmap(logo_pixmap)
        logo_label.setFixedSize(44, 44)
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        apply_neon_glow(logo_label, "#00E5FF", blur_radius=20, alpha=110)

        brand_text_col = QVBoxLayout()
        brand_text_col.setSpacing(1)
        title_label = QLabel(APP_NAME)
        title_label.setObjectName("BrandTitle")
        subtitle_label = QLabel(APP_SUBTITLE)
        subtitle_label.setObjectName("BrandSubtitle")
        subtitle_label.setWordWrap(True)
        brand_text_col.addWidget(title_label)
        brand_text_col.addWidget(subtitle_label)

        brand_row.addWidget(logo_label)
        brand_row.addLayout(brand_text_col, 1)
        layout.addLayout(brand_row)

        layout.addSpacing(8)

        # Primary New Chat button
        self.new_chat_btn = QPushButton("  New Chat")
        self.new_chat_btn.setObjectName("NewChatBtn")
        self.new_chat_btn.setIcon(get_icon("new_chat.svg"))
        self.new_chat_btn.setIconSize(QSize(18, 18))
        self.new_chat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_chat_btn.clicked.connect(self.new_chat_requested.emit)
        apply_neon_glow(self.new_chat_btn, "#00E5FF", blur_radius=22, alpha=85)
        layout.addWidget(self.new_chat_btn)

        layout.addSpacing(6)

        nav_label = QLabel("NAVIGATION")
        nav_label.setObjectName("SectionHeader")
        layout.addWidget(nav_label)

        # Exclusive button group for main pages
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)

        nav_items = [
            ("home", "  Home", "home.svg"),
            ("history", "  Chat History", "history.svg"),
            ("settings", "  Settings", "settings.svg"),
            ("about", "  About", "about.svg"),
        ]

        for key, label_text, icon_name in nav_items:
            btn = QPushButton(label_text)
            btn.setObjectName("SidebarNavBtn")
            btn.setIcon(get_icon(icon_name))
            btn.setIconSize(QSize(18, 18))
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, k=key: self.page_selected.emit(k))
            self._nav_group.addButton(btn)
            self._nav_buttons[key] = btn
            layout.addWidget(btn)

        self._nav_buttons["home"].setChecked(True)

        layout.addStretch(1)

        # Footer phase card
        footer_card = QFrame()
        footer_card.setObjectName("SidebarFooterCard")
        footer_layout = QVBoxLayout(footer_card)
        footer_layout.setContentsMargins(14, 12, 14, 12)
        footer_layout.setSpacing(4)

        phase_label = QLabel("PHASE 1 • UI EDITION")
        phase_label.setStyleSheet("color: #00E5FF; font-size: 11px; font-weight: 700;")
        desc_label = QLabel(f"Local Desktop Interface v{APP_VERSION}")
        desc_label.setStyleSheet("color: #64748B; font-size: 12px;")
        desc_label.setWordWrap(True)

        footer_layout.addWidget(phase_label)
        footer_layout.addWidget(desc_label)
        layout.addWidget(footer_card)

    def set_active_page(self, page_key: str) -> None:
        """Highlight the navigation button matching the given page key."""
        button = self._nav_buttons.get(page_key)
        if button is not None:
            button.setChecked(True)
