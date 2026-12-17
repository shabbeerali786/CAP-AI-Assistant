"""Main application window for CAP AI with system tray, settings persistence, and startup integration."""

from datetime import datetime
from pathlib import Path

from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QHBoxLayout,
    QMainWindow,
    QMenu,
    QStackedWidget,
    QSystemTrayIcon,
    QWidget,
)

from modules.app_paths import AppSettings, load_settings, save_settings
from modules.file_search import get_default_approved_folders
from modules.startup_manager import is_startup_enabled, set_startup_enabled
from ui import APP_NAME, get_app_window_icon
from ui.chat_panel import ChatHistoryPage, ChatPanel
from ui.info_panel import InfoPanel
from ui.settings_page import AboutPage, SettingsPage
from ui.sidebar import Sidebar


class MainWindow(QMainWindow):
    """Top-level desktop window uniting Sidebar, center pages, InfoPanel, and System Tray."""

    def __init__(
        self,
        settings_path: Path | None = None,
        started_in_background: bool = False,
        enable_tray: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(get_app_window_icon())
        self.setMinimumSize(980, 640)

        self._settings_path = settings_path
        self._started_in_background = started_in_background
        self._enable_tray = enable_tray
        self._force_quit = False
        self._chat_sessions: list[dict] = []
        self._page_indices: dict[str, int] = {}
        self._default_approved_folders: list[Path] = get_default_approved_folders()
        self._user_approved_folders: list[Path] = []
        self._settings = load_settings(self._settings_path)

        self.tray_icon: QSystemTrayIcon | None = None
        self.tray_wake_action: QAction | None = None

        self._build_ui()
        self._connect_signals()
        self._setup_tray()
        self._apply_loaded_settings()

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("RootContainer")
        self.setCentralWidget(root)

        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Left sidebar
        self.sidebar = Sidebar()

        # Center stacked pages
        self.stack = QStackedWidget()
        self.chat_panel = ChatPanel(approved_folders_provider=self.get_approved_folders)
        self.history_page = ChatHistoryPage()
        self.settings_page = SettingsPage()
        self.about_page = AboutPage()

        pages = [
            ("home", self.chat_panel),
            ("history", self.history_page),
            ("settings", self.settings_page),
            ("about", self.about_page),
        ]
        for key, widget in pages:
            self._page_indices[key] = self.stack.addWidget(widget)

        # Right telemetry/info panel
        self.info_panel = InfoPanel()

        main_layout.addWidget(self.sidebar)
        main_layout.addWidget(self.stack, 1)
        main_layout.addWidget(self.info_panel)

    def _connect_signals(self) -> None:
        self.sidebar.page_selected.connect(self.switch_page)
        self.sidebar.new_chat_requested.connect(self.start_new_chat)
        self.history_page.new_chat_requested.connect(self.start_new_chat)
        self.history_page.session_selected.connect(self.load_history_session)

        self.settings_page.clock_format_changed.connect(self._on_clock_format_changed)
        self.settings_page.approved_folders_changed.connect(self._on_approved_folders_changed)
        self.settings_page.wake_word_toggled.connect(self._on_wake_word_toggled)
        self.settings_page.startup_toggled.connect(self._on_startup_toggled)

        self.chat_panel.speak_replies_toggled.connect(self._on_speak_replies_toggled)
        self.chat_panel.voice_assistant.wake_status_changed.connect(self._on_wake_status_changed)

    def _setup_tray(self) -> None:
        if not self._enable_tray or not QSystemTrayIcon.isSystemTrayAvailable():
            return

        tray = QSystemTrayIcon(get_app_window_icon(), self)
        tray.setToolTip("CAP AI — Personal Computer Assistant")

        menu = QMenu(self)
        show_action = QAction("Show CAP AI", self)
        show_action.triggered.connect(self.show_from_tray)

        wake_action = QAction('Enable "Hey CAP" Wake Word', self)
        wake_action.setCheckable(True)
        wake_action.toggled.connect(self._on_tray_wake_toggled)

        exit_action = QAction("Exit CAP AI", self)
        exit_action.triggered.connect(self.exit_application)

        menu.addAction(show_action)
        menu.addAction(wake_action)
        menu.addSeparator()
        menu.addAction(exit_action)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()

        self.tray_icon = tray
        self.tray_wake_action = wake_action

    def _apply_loaded_settings(self) -> None:
        startup_active = is_startup_enabled()
        self.settings_page.apply_settings(self._settings, startup_active)

        self.info_panel.set_24_hour_clock(self._settings.use_24h_clock)

        self.chat_panel.speak_replies_checkbox.blockSignals(True)
        self.chat_panel.speak_replies_checkbox.setChecked(self._settings.speak_replies)
        self.chat_panel.speak_replies_checkbox.blockSignals(False)
        self.chat_panel.voice_assistant.set_voice_output_enabled(self._settings.speak_replies)

        self._user_approved_folders = []
        for folder_str in self._settings.approved_folders:
            p = Path(folder_str)
            try:
                resolved = p.resolve(strict=True)
                if resolved.is_dir() and resolved not in self._user_approved_folders:
                    self._user_approved_folders.append(resolved)
            except OSError:
                continue

        if self.tray_wake_action is not None:
            self.tray_wake_action.blockSignals(True)
            self.tray_wake_action.setChecked(self._settings.wake_word_enabled)
            self.tray_wake_action.blockSignals(False)

        if self._settings.wake_word_enabled:
            self.chat_panel.voice_assistant.set_wake_word_enabled(True)

    def _persist_current_settings(self) -> None:
        self._settings = AppSettings(
            use_24h_clock=self.settings_page.clock_24h_checkbox.isChecked(),
            speak_replies=self.chat_panel.speak_replies_checkbox.isChecked(),
            wake_word_enabled=self.settings_page.wake_word_checkbox.isChecked(),
            start_with_windows=self.settings_page.startup_checkbox.isChecked(),
            approved_folders=[str(p) for p in self._user_approved_folders],
        )
        save_settings(self._settings, self._settings_path)

    def _on_clock_format_changed(self, enabled: bool) -> None:
        self.info_panel.set_24_hour_clock(enabled)
        self._persist_current_settings()

    def _on_speak_replies_toggled(self, _enabled: bool) -> None:
        self._persist_current_settings()

    def _on_wake_word_toggled(self, enabled: bool) -> None:
        if self.tray_wake_action is not None:
            self.tray_wake_action.blockSignals(True)
            self.tray_wake_action.setChecked(enabled)
            self.tray_wake_action.blockSignals(False)
        self.chat_panel.voice_assistant.set_wake_word_enabled(enabled)
        self._persist_current_settings()

    def _on_tray_wake_toggled(self, enabled: bool) -> None:
        self.settings_page.wake_word_checkbox.setChecked(enabled)

    def _on_wake_status_changed(self, status_text: str) -> None:
        self.info_panel.set_wake_status(status_text)
        if self.tray_icon is not None:
            self.tray_icon.setToolTip(f"CAP AI — Wake Word: {status_text}")

    def _on_startup_toggled(self, enabled: bool) -> None:
        ok, message = set_startup_enabled(enabled)
        self.settings_page.set_startup_feedback(message, ok)
        if not ok:
            self.settings_page.startup_checkbox.blockSignals(True)
            self.settings_page.startup_checkbox.setChecked(not enabled)
            self.settings_page.startup_checkbox.blockSignals(False)
        self._persist_current_settings()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.show_from_tray()

    def show_from_tray(self) -> None:
        """Restore and raise CAP AI from the background/system tray."""
        self.showMaximized()
        self.raise_()
        self.activateWindow()

    def exit_application(self) -> None:
        """Fully shut down CAP AI, including tray and background wake-word listening."""
        self._force_quit = True
        self.close()

    def get_approved_folders(self) -> list[Path]:
        """Return default user directories, screenshot dir, and user-approved project folders."""
        combined: list[Path] = []
        screenshot_dir = getattr(self.chat_panel, "_screenshot_dir", None)
        candidates = list(self._default_approved_folders) + list(self._user_approved_folders)
        if isinstance(screenshot_dir, Path):
            candidates.append(screenshot_dir)
        for folder in candidates:
            if folder not in combined:
                combined.append(folder)
        return combined

    def _on_approved_folders_changed(self, folders: list[Path]) -> None:
        self._user_approved_folders = list(folders)
        self._persist_current_settings()

    def switch_page(self, page_key: str) -> None:
        """Switch the central stacked view and sync sidebar highlight."""
        if page_key not in self._page_indices:
            return
        self.stack.setCurrentIndex(self._page_indices[page_key])
        self.sidebar.set_active_page(page_key)

    def _archive_current_chat(self) -> None:
        """Save the active chat to local in-memory history if the user sent a message."""
        if not self.chat_panel.has_user_messages():
            return

        messages = self.chat_panel.get_messages()
        first_user_msg = next(
            (str(m["text"]) for m in messages if m["is_user"]),
            "Conversation",
        )
        title = first_user_msg[:44] + ("..." if len(first_user_msg) > 44 else "")

        self._chat_sessions.append(
            {
                "title": title,
                "created_at": datetime.now().strftime("%I:%M %p").lstrip("0"),
                "messages": messages,
            }
        )
        self.history_page.refresh_sessions(self._chat_sessions)

    def start_new_chat(self) -> None:
        """Archive any active conversation, reset the chat view, and focus Home."""
        self._archive_current_chat()
        self.chat_panel.clear_chat()
        self.switch_page("home")

    def load_history_session(self, session_index: int) -> None:
        """Load a previously archived local conversation back into ChatPanel."""
        if 0 <= session_index < len(self._chat_sessions):
            session = self._chat_sessions[session_index]
            self.chat_panel.load_messages(session["messages"])
            self.switch_page("home")

    def closeEvent(self, event) -> None:
        """Minimize to tray when wake-word background mode is active unless exiting."""
        tray_ready = self.tray_icon is not None and self.tray_icon.isVisible()
        keep_in_tray = (
            not self._force_quit
            and tray_ready
            and self.chat_panel.voice_assistant.is_wake_word_enabled()
        )
        if keep_in_tray:
            event.ignore()
            self.hide()
            return

        self.chat_panel.shutdown_worker(shutting_down=True)
        if self.tray_icon is not None:
            self.tray_icon.hide()
        super().closeEvent(event)
