"""Main application window for CAP AI."""

from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import QHBoxLayout, QMainWindow, QStackedWidget, QWidget

from modules.file_search import get_default_approved_folders
from ui import APP_NAME, get_icon
from ui.chat_panel import ChatHistoryPage, ChatPanel
from ui.info_panel import InfoPanel
from ui.settings_page import AboutPage, SettingsPage
from ui.sidebar import Sidebar


class MainWindow(QMainWindow):
    """Top-level maximized desktop window uniting Sidebar, center pages, and InfoPanel."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(get_icon("cap_ai_logo.svg"))
        self.setMinimumSize(980, 640)

        self._chat_sessions: list[dict] = []
        self._page_indices: dict[str, int] = {}
        self._default_approved_folders: list[Path] = get_default_approved_folders()
        self._user_approved_folders: list[Path] = []

        self._build_ui()
        self._connect_signals()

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
        self.settings_page.clock_format_changed.connect(self.info_panel.set_24_hour_clock)
        self.settings_page.approved_folders_changed.connect(self._on_approved_folders_changed)

    def get_approved_folders(self) -> list[Path]:
        """Return default user directories plus any user-approved project folders."""
        combined: list[Path] = []
        for folder in self._default_approved_folders + self._user_approved_folders:
            if folder not in combined:
                combined.append(folder)
        return combined

    def _on_approved_folders_changed(self, folders: list[Path]) -> None:
        self._user_approved_folders = list(folders)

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
        """Ensure any background search worker finishes cleanly before closing."""
        self.chat_panel.shutdown_worker()
        super().closeEvent(event)
