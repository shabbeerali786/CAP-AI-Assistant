"""Settings and About pages for CAP AI."""

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from modules.app_paths import AppSettings
from ui import (
    APP_NAME,
    APP_SUBTITLE,
    APP_VERSION,
    SYSTEM_NAME,
    THEME_NAME,
    apply_neon_glow,
    get_icon,
)


def _create_info_row_card(label_text: str, value_text: str) -> QFrame:
    """Create a rounded key/value card used in Settings and About pages."""
    card = QFrame()
    card.setObjectName("SettingRowCard")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(18, 14, 18, 14)
    layout.setSpacing(4)

    key_label = QLabel(label_text)
    key_label.setObjectName("InfoLabel")

    val_label = QLabel(value_text)
    val_label.setObjectName("InfoValue")
    val_label.setWordWrap(True)

    layout.addWidget(key_label)
    layout.addWidget(val_label)
    return card


class SettingsPage(QWidget):
    """Settings view displaying assistant details, preferences, and approved search folders."""

    clock_format_changed = Signal(bool)
    approved_folders_changed = Signal(list)
    wake_word_toggled = Signal(bool)
    startup_toggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._project_folders: list[Path] = []
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)

        header = QFrame()
        header.setObjectName("TopHeader")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(18, 12, 18, 12)
        header_layout.setSpacing(2)

        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Platform configuration and Phase 1 UI details")
        subtitle.setObjectName("PageSubtitle")
        header_layout.addWidget(title)
        header_layout.addWidget(subtitle)
        root.addWidget(header)

        scroll = QScrollArea()
        scroll.setObjectName("ChatScrollArea")
        scroll.setWidgetResizable(True)

        content = QWidget()
        content.setObjectName("ChatMessagesContainer")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(2, 4, 6, 4)
        content_layout.setSpacing(12)

        content_layout.addWidget(_create_info_row_card("Assistant Name", f"{APP_NAME} ({APP_SUBTITLE})"))
        content_layout.addWidget(_create_info_row_card("Theme", THEME_NAME))
        content_layout.addWidget(_create_info_row_card("Version", APP_VERSION))

        # Local-only UI preference toggle
        pref_card = QFrame()
        pref_card.setObjectName("SettingRowCard")
        pref_layout = QVBoxLayout(pref_card)
        pref_layout.setContentsMargins(18, 14, 18, 14)
        pref_layout.setSpacing(8)

        pref_title = QLabel("Display Preferences")
        pref_title.setObjectName("InfoLabel")
        self.clock_24h_checkbox = QCheckBox("Use 24-Hour Clock in Right Panel")
        self.clock_24h_checkbox.setObjectName("NeonToggle")
        self.clock_24h_checkbox.toggled.connect(self.clock_format_changed.emit)

        pref_layout.addWidget(pref_title)
        pref_layout.addWidget(self.clock_24h_checkbox)
        content_layout.addWidget(pref_card)

        # Wake-Word & Windows Startup Preferences (Phase 7)
        voice_startup_card = QFrame()
        voice_startup_card.setObjectName("SettingRowCard")
        vs_layout = QVBoxLayout(voice_startup_card)
        vs_layout.setContentsMargins(18, 14, 18, 14)
        vs_layout.setSpacing(8)

        vs_title = QLabel("Voice Wake Word & Windows Startup")
        vs_title.setObjectName("InfoLabel")

        self.wake_word_checkbox = QCheckBox('Enable Offline "Hey CAP" Wake-Word Listening')
        self.wake_word_checkbox.setObjectName("NeonToggle")
        self.wake_word_checkbox.toggled.connect(self.wake_word_toggled.emit)

        wake_note = QLabel(
            'When enabled, CAP AI listens locally only for "Hey CAP" before activating command recognition.'
        )
        wake_note.setStyleSheet("color: #94A3B8; font-size: 12px;")
        wake_note.setWordWrap(True)

        self.startup_checkbox = QCheckBox("Start CAP AI with Windows (Minimized in Background)")
        self.startup_checkbox.setObjectName("NeonToggle")
        self.startup_checkbox.toggled.connect(self.startup_toggled.emit)

        self.startup_feedback_label = QLabel("")
        self.startup_feedback_label.setStyleSheet("color: #7DD3FC; font-size: 12px;")
        self.startup_feedback_label.setWordWrap(True)
        self.startup_feedback_label.hide()

        vs_layout.addWidget(vs_title)
        vs_layout.addWidget(self.wake_word_checkbox)
        vs_layout.addWidget(wake_note)
        vs_layout.addWidget(self.startup_checkbox)
        vs_layout.addWidget(self.startup_feedback_label)
        content_layout.addWidget(voice_startup_card)

        # Approved Project Folders for Phase 2 Smart File Search
        folders_card = QFrame()
        folders_card.setObjectName("SettingRowCard")
        folders_layout = QVBoxLayout(folders_card)
        folders_layout.setContentsMargins(18, 14, 18, 14)
        folders_layout.setSpacing(10)

        folders_title = QLabel("Approved Search Locations")
        folders_title.setObjectName("InfoLabel")
        folders_desc = QLabel(
            "Default folders: Desktop, Documents, and Downloads. "
            "Add user-approved project folders below to include them in searches."
        )
        folders_desc.setStyleSheet("color: #94A3B8; font-size: 12px;")
        folders_desc.setWordWrap(True)

        self.project_folders_list = QListWidget()
        self.project_folders_list.setObjectName("SearchResultsList")
        self.project_folders_list.setFixedHeight(96)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.add_folder_btn = QPushButton("Add Project Folder")
        self.add_folder_btn.setObjectName("SecondaryBtn")
        self.add_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_folder_btn.clicked.connect(self._browse_project_folder)

        self.remove_folder_btn = QPushButton("Remove Selected")
        self.remove_folder_btn.setObjectName("ClearChatBtn")
        self.remove_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_folder_btn.clicked.connect(self._remove_selected_folder)

        btn_row.addWidget(self.add_folder_btn)
        btn_row.addWidget(self.remove_folder_btn)
        btn_row.addStretch(1)

        folders_layout.addWidget(folders_title)
        folders_layout.addWidget(folders_desc)
        folders_layout.addWidget(self.project_folders_list)
        folders_layout.addLayout(btn_row)
        content_layout.addWidget(folders_card)

        # Command-Intent & Automation Summary
        cmd_summary = (
            "Mode: 100% Offline Local Command-Intent Engine\n"
            "Capabilities: Smart File Search, Allowlisted App Control, "
            "Advanced Laptop Automation (Brightness, Media, CPU/RAM, Screenshot, "
            "Wi-Fi/Bluetooth toggles, Lock/Sleep with confirmation), and Offline Voice."
        )
        content_layout.addWidget(_create_info_row_card("Command Engine", cmd_summary))

        # About information inside Settings
        about_text = (
            f"{APP_NAME} is a futuristic Windows desktop assistant platform built with "
            "Python 3.14 and PySide6, focused exclusively on local Smart File Search, "
            "Application Control, Laptop Automation, and Offline Voice Commands."
        )
        content_layout.addWidget(_create_info_row_card("About Information", about_text))
        content_layout.addStretch(1)

        scroll.setWidget(content)
        root.addWidget(scroll, 1)

    def apply_settings(self, settings: AppSettings, startup_active: bool) -> None:
        """Hydrate Settings controls from persisted AppSettings without emitting change signals."""
        for cb, val in (
            (self.clock_24h_checkbox, settings.use_24h_clock),
            (self.wake_word_checkbox, settings.wake_word_enabled),
            (self.startup_checkbox, startup_active),
        ):
            cb.blockSignals(True)
            cb.setChecked(val)
            cb.blockSignals(False)

        self._project_folders.clear()
        self.project_folders_list.clear()
        for folder_str in settings.approved_folders:
            folder_path = Path(folder_str)
            try:
                resolved = folder_path.resolve(strict=True)
            except OSError:
                continue
            if resolved.is_dir() and resolved not in self._project_folders:
                self._project_folders.append(resolved)
                self.project_folders_list.addItem(str(resolved))

    def set_startup_feedback(self, message: str, is_ok: bool) -> None:
        """Show confirmation or error feedback after updating Windows startup."""
        color = "#00E5FF" if is_ok else "#F87171"
        self.startup_feedback_label.setStyleSheet(f"color: {color}; font-size: 12px;")
        self.startup_feedback_label.setText(message)
        self.startup_feedback_label.show()

    def add_project_folder(self, folder_path: Path) -> bool:
        """Add an existing directory to the user-approved project folders list."""
        try:
            resolved = folder_path.resolve(strict=True)
        except OSError:
            return False
        if not resolved.is_dir() or resolved in self._project_folders:
            return False
        self._project_folders.append(resolved)
        self.project_folders_list.addItem(str(resolved))
        self.approved_folders_changed.emit(list(self._project_folders))
        return True

    def _browse_project_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "Select Approved Project Folder")
        if selected:
            self.add_project_folder(Path(selected))

    def _remove_selected_folder(self) -> None:
        row = self.project_folders_list.currentRow()
        if row < 0:
            return
        self.project_folders_list.takeItem(row)
        del self._project_folders[row]
        self.approved_folders_changed.emit(list(self._project_folders))


class AboutPage(QWidget):
    """Dedicated About view triggered from the sidebar About button."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)

        header = QFrame()
        header.setObjectName("TopHeader")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(18, 12, 18, 12)
        header_layout.setSpacing(2)

        title = QLabel("About CAP AI")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Computer Assistance Platform • Phase 1 Architecture")
        subtitle.setObjectName("PageSubtitle")
        header_layout.addWidget(title)
        header_layout.addWidget(subtitle)
        root.addWidget(header)

        hero_card = QFrame()
        hero_card.setObjectName("HeroCard")
        apply_neon_glow(hero_card, "#00E5FF", blur_radius=24, alpha=45)
        hero_layout = QHBoxLayout(hero_card)
        hero_layout.setContentsMargins(22, 20, 22, 20)
        hero_layout.setSpacing(18)

        logo = QLabel()
        logo.setPixmap(get_icon("cap_ai_logo.svg").pixmap(QSize(64, 64)))
        logo.setFixedSize(68, 68)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)

        text_col = QVBoxLayout()
        text_col.setSpacing(6)
        name_lbl = QLabel(f"{APP_NAME} — {APP_SUBTITLE}")
        name_lbl.setStyleSheet("color: #F8FAFC; font-size: 18px; font-weight: 700;")
        desc_lbl = QLabel(
            "Phase 1 delivers a clean, responsive, futuristic dark PySide6 desktop "
            "interface designed for future voice, AI reasoning, and system automation modules."
        )
        desc_lbl.setStyleSheet("color: #CBD5E1; font-size: 13px;")
        desc_lbl.setWordWrap(True)

        text_col.addWidget(name_lbl)
        text_col.addWidget(desc_lbl)
        hero_layout.addWidget(logo)
        hero_layout.addLayout(text_col, 1)
        root.addWidget(hero_card)

        root.addWidget(_create_info_row_card("Application Version", f"{APP_VERSION} (Phase 1)"))
        root.addWidget(_create_info_row_card("Target Platform", SYSTEM_NAME))
        root.addWidget(_create_info_row_card("UI Stack", "Python 3.14 • PySide6 • QSS Styling"))
        root.addStretch(1)
