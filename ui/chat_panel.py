"""Main chat interface, animated AI visual, and local chat history view."""

from datetime import datetime
import logging
import math
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from modules.app_launcher import (
    APPROVED_APPS,
    AppLaunchWorker,
    LaunchResult,
)
from modules.command_router import CommandIntent, recognize_command_intent
from modules.file_search import (
    FileSearchResult,
    FileSearchWorker,
    SearchResponse,
    get_default_approved_folders,
    open_approved_file,
)
from modules.laptop_automation import (
    APPROVED_AUTOMATION_ACTIONS,
    AutomationResult,
    AutomationWorker,
)
from modules.system_controls import build_screenshot_path, get_screenshot_output_dir
from modules.speech_recognition import SpeechRecognitionResult
from modules.voice_assistant import VoiceAssistantController

_VOICE_LOGGER = logging.getLogger("cap_ai.voice")
from ui import (
    APP_NAME,
    DEFAULT_REPLY,
    WELCOME_MESSAGE,
    apply_neon_glow,
    get_icon,
)


class AIAssistantVisual(QWidget):
    """Animated futuristic holographic AI orb drawn with QPainter."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(112, 112)
        self._angle = 0.0
        self._pulse = 0.0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance_animation)
        self._timer.start(35)

    def _advance_animation(self) -> None:
        self._angle = (self._angle + 1.4) % 360.0
        self._pulse = (self._pulse + 0.08) % (2.0 * math.pi)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        pulse_scale = 1.0 + 0.06 * math.sin(self._pulse)

        # Ambient cyan/blue radial aura
        aura = QRadialGradient(center, 52.0 * pulse_scale)
        aura.setColorAt(0.0, QColor(0, 229, 255, 85))
        aura.setColorAt(0.55, QColor(41, 121, 255, 35))
        aura.setColorAt(1.0, QColor(6, 9, 19, 0))
        painter.setBrush(aura)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(center, 52.0 * pulse_scale, 52.0 * pulse_scale)

        # Outer rotating cyan arc ring
        outer_pen = QPen(QColor("#00E5FF"), 2.4)
        outer_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(outer_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        outer_rect = QRectF(center.x() - 42, center.y() - 42, 84, 84)
        painter.drawArc(outer_rect, int(self._angle * 16), 115 * 16)
        painter.drawArc(outer_rect, int((self._angle + 180) * 16), 115 * 16)

        # Counter-rotating electric blue inner ring
        inner_pen = QPen(QColor("#38BDF8"), 2.0)
        inner_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(inner_pen)
        inner_rect = QRectF(center.x() - 31, center.y() - 31, 62, 62)
        painter.drawArc(inner_rect, int((-self._angle * 1.4) * 16), 140 * 16)
        painter.drawArc(inner_rect, int((-self._angle * 1.4 + 190) * 16), 95 * 16)

        # Glowing core sphere
        core_radius = 19.0 * pulse_scale
        core_grad = QLinearGradient(
            center.x() - core_radius,
            center.y() - core_radius,
            center.x() + core_radius,
            center.y() + core_radius,
        )
        core_grad.setColorAt(0.0, QColor("#00E5FF"))
        core_grad.setColorAt(1.0, QColor("#2979FF"))
        painter.setPen(QPen(QColor("#BAE6FD"), 1.5))
        painter.setBrush(core_grad)
        painter.drawEllipse(center, core_radius, core_radius)

        # Center highlight dot
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 190))
        painter.drawEllipse(
            QPointF(center.x() - 5, center.y() - 5),
            4.0,
            4.0,
        )


class MessageBubble(QFrame):
    """Single chat message bubble aligned left (assistant) or right (user)."""

    action_confirmed = Signal(object)
    action_cancelled = Signal(object)

    def __init__(
        self,
        sender: str,
        text: str,
        timestamp: str,
        is_user: bool,
        results: list[FileSearchResult] | None = None,
        approved_roots_provider: Callable[[], list[Path]] | None = None,
        pending_action: CommandIntent | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("UserBubble" if is_user else "AssistantBubble")
        self.setMaximumWidth(760)
        self._approved_roots_provider = approved_roots_provider or get_default_approved_folders
        self._pending_action = pending_action
        self.results_list: QListWidget | None = None
        self.open_btn: QPushButton | None = None
        self.status_feedback: QLabel | None = None
        self.confirm_btn: QPushButton | None = None
        self.cancel_btn: QPushButton | None = None
        self.confirm_status_label: QLabel | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(10)

        sender_label = QLabel(sender)
        sender_label.setObjectName("BubbleSenderUser" if is_user else "BubbleSenderAssistant")

        time_label = QLabel(timestamp)
        time_label.setObjectName("BubbleTime")

        header.addWidget(sender_label)
        header.addStretch(1)
        header.addWidget(time_label)

        body_label = QLabel(text)
        body_label.setObjectName("BubbleText")
        body_label.setWordWrap(True)
        body_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        layout.addLayout(header)
        layout.addWidget(body_label)

        if results:
            self._build_results_section(layout, results)

        if pending_action is not None:
            self._build_confirmation_section(layout, pending_action)

        if not is_user:
            apply_neon_glow(self, "#00E5FF", blur_radius=16, alpha=40)

    def _build_confirmation_section(self, layout: QVBoxLayout, action: CommandIntent) -> None:
        confirm_card = QFrame()
        confirm_card.setObjectName("ActionConfirmCard")
        card_layout = QVBoxLayout(confirm_card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(8)

        self.confirm_status_label = QLabel(f"Confirm Action: {action.confirmation_description}")
        self.confirm_status_label.setStyleSheet("color: #7DD3FC; font-size: 12px; font-weight: 600;")
        self.confirm_status_label.setWordWrap(True)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.confirm_btn = QPushButton("Confirm")
        self.confirm_btn.setObjectName("ConfirmActionBtn")
        self.confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.confirm_btn.clicked.connect(self._on_confirm_clicked)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("CancelActionBtn")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self._on_cancel_clicked)

        btn_row.addWidget(self.confirm_btn)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addStretch(1)

        card_layout.addWidget(self.confirm_status_label)
        card_layout.addLayout(btn_row)
        layout.addWidget(confirm_card)

    def _on_confirm_clicked(self) -> None:
        if self.confirm_btn is not None:
            self.confirm_btn.setEnabled(False)
        if self.cancel_btn is not None:
            self.cancel_btn.setEnabled(False)
        if self.confirm_status_label is not None:
            self.confirm_status_label.setStyleSheet("color: #00E5FF; font-size: 12px; font-weight: 600;")
            self.confirm_status_label.setText("Confirmed — running action...")
        if self._pending_action is not None:
            self.action_confirmed.emit(self._pending_action)

    def _on_cancel_clicked(self) -> None:
        if self.confirm_btn is not None:
            self.confirm_btn.setEnabled(False)
        if self.cancel_btn is not None:
            self.cancel_btn.setEnabled(False)
        if self.confirm_status_label is not None:
            self.confirm_status_label.setStyleSheet("color: #94A3B8; font-size: 12px; font-weight: 600;")
            self.confirm_status_label.setText("Action cancelled by user.")
        if self._pending_action is not None:
            self.action_cancelled.emit(self._pending_action)

    def _build_results_section(self, layout: QVBoxLayout, results: list[FileSearchResult]) -> None:
        self.results_list = QListWidget()
        self.results_list.setObjectName("SearchResultsList")
        self.results_list.setMinimumWidth(460)
        visible_rows = min(len(results), 6)
        self.results_list.setFixedHeight(max(72, visible_rows * 58 + 12))

        for item_data in results:
            display_text = f"{item_data.name}  [{item_data.file_type}]\n{item_data.folder}"
            list_item = QListWidgetItem(display_text)
            list_item.setData(Qt.ItemDataRole.UserRole, str(item_data.path))
            list_item.setToolTip(str(item_data.path))
            self.results_list.addItem(list_item)

        action_row = QHBoxLayout()
        action_row.setSpacing(10)

        self.open_btn = QPushButton("Open Selected File")
        self.open_btn.setObjectName("OpenResultBtn")
        self.open_btn.setEnabled(False)
        self.open_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.status_feedback = QLabel("Select a result to open it with its default app.")
        self.status_feedback.setStyleSheet("color: #64748B; font-size: 12px;")
        self.status_feedback.setWordWrap(True)

        action_row.addWidget(self.open_btn)
        action_row.addWidget(self.status_feedback, 1)

        self.results_list.itemSelectionChanged.connect(self._on_selection_changed)
        self.results_list.itemDoubleClicked.connect(lambda _item: self._open_selected())
        self.open_btn.clicked.connect(self._open_selected)

        layout.addWidget(self.results_list)
        layout.addLayout(action_row)

    def _on_selection_changed(self) -> None:
        if self.open_btn is not None and self.results_list is not None:
            has_selection = len(self.results_list.selectedItems()) > 0
            self.open_btn.setEnabled(has_selection)

    def _open_selected(self) -> None:
        if self.results_list is None or self.status_feedback is None:
            return
        selected = self.results_list.selectedItems()
        if not selected:
            return
        target_path = Path(str(selected[0].data(Qt.ItemDataRole.UserRole)))
        roots = self._approved_roots_provider()
        ok, message = open_approved_file(target_path, roots)
        color = "#00E5FF" if ok else "#F87171"
        self.status_feedback.setStyleSheet(f"color: {color}; font-size: 12px; font-weight: 600;")
        self.status_feedback.setText(message)


class ChatPanel(QWidget):
    """Main chat area with AI visual, file search, app control, laptop automation, and voice."""

    message_sent = Signal(str, str)
    chat_cleared = Signal()
    speak_replies_toggled = Signal(bool)

    def __init__(
        self,
        approved_folders_provider: Callable[[], list[Path]] | None = None,
        voice_assistant: VoiceAssistantController | None = None,
        screenshot_dir: Path | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._approved_folders_provider = approved_folders_provider or get_default_approved_folders
        self.voice_assistant = voice_assistant or VoiceAssistantController(parent=self)
        self._screenshot_dir = screenshot_dir or get_screenshot_output_dir()
        self._messages: list[dict] = []
        self._active_worker: FileSearchWorker | None = None
        self._launch_worker: AppLaunchWorker | None = None
        self._automation_worker: AutomationWorker | None = None
        self._pending_voice_result: SpeechRecognitionResult | None = None
        self.last_voice_debug: dict | None = None
        self.voice_debug_history: list[dict] = []
        self._build_ui()
        self._connect_voice_signals()
        self.reset_to_welcome()

    def _build_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(24, 20, 24, 20)
        root_layout.setSpacing(16)

        # Top bar with title and Clear Chat button
        top_header = QFrame()
        top_header.setObjectName("TopHeader")
        header_layout = QHBoxLayout(top_header)
        header_layout.setContentsMargins(18, 12, 18, 12)
        header_layout.setSpacing(12)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        page_title = QLabel("CAP AI Console")
        page_title.setObjectName("PageTitle")
        page_subtitle = QLabel("File Search • App Control • Laptop Automation • Voice")
        page_subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(page_title)
        title_col.addWidget(page_subtitle)

        self.speak_replies_checkbox = QCheckBox("Speak Replies")
        self.speak_replies_checkbox.setObjectName("NeonToggle")
        self.speak_replies_checkbox.setChecked(True)
        self.speak_replies_checkbox.setToolTip("Optionally speak CAP AI replies using Windows TTS")
        self.speak_replies_checkbox.toggled.connect(self._on_speak_toggle)

        self.stop_speaking_btn = QPushButton("Stop Speaking")
        self.stop_speaking_btn.setObjectName("StopSpeakBtn")
        self.stop_speaking_btn.setEnabled(False)
        self.stop_speaking_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_speaking_btn.setToolTip("Stop CAP AI voice playback immediately")
        self.stop_speaking_btn.clicked.connect(self.voice_assistant.stop_speaking)

        self.clear_btn = QPushButton("  Clear Chat")
        self.clear_btn.setObjectName("ClearChatBtn")
        self.clear_btn.setIcon(get_icon("clear.svg"))
        self.clear_btn.setIconSize(QSize(16, 16))
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.setToolTip("Clear visible chat messages")
        self.clear_btn.clicked.connect(self.clear_chat)

        header_layout.addLayout(title_col, 1)
        header_layout.addWidget(self.speak_replies_checkbox)
        header_layout.addWidget(self.stop_speaking_btn)
        header_layout.addWidget(self.clear_btn)
        root_layout.addWidget(top_header)

        # Hero welcome card with animated AI core visual
        hero_card = QFrame()
        hero_card.setObjectName("HeroCard")
        apply_neon_glow(hero_card, "#00B8FF", blur_radius=24, alpha=45)
        hero_layout = QHBoxLayout(hero_card)
        hero_layout.setContentsMargins(20, 14, 20, 14)
        hero_layout.setSpacing(18)

        self.ai_visual = AIAssistantVisual()
        hero_layout.addWidget(self.ai_visual)

        hero_text_col = QVBoxLayout()
        hero_text_col.setSpacing(6)
        hero_badge = QLabel("NEURAL INTERFACE ONLINE")
        hero_badge.setStyleSheet(
            "color: #00E5FF; font-size: 11px; font-weight: 700; letter-spacing: 1.2px;"
        )
        self.welcome_label = QLabel(WELCOME_MESSAGE)
        self.welcome_label.setObjectName("WelcomeTitle")
        self.welcome_label.setWordWrap(True)

        hero_hint = QLabel(
            "Try 'Find my Python files', 'Open Chrome', 'Check battery status', or click the mic for voice commands."
        )
        hero_hint.setObjectName("WelcomeHint")
        hero_hint.setWordWrap(True)

        hero_text_col.addWidget(hero_badge)
        hero_text_col.addWidget(self.welcome_label)
        hero_text_col.addWidget(hero_hint)
        hero_layout.addLayout(hero_text_col, 1)

        root_layout.addWidget(hero_card)

        # Scrollable chat messages list
        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("ChatScrollArea")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.messages_container = QWidget()
        self.messages_container.setObjectName("ChatMessagesContainer")
        self.messages_layout = QVBoxLayout(self.messages_container)
        self.messages_layout.setContentsMargins(4, 6, 8, 6)
        self.messages_layout.setSpacing(12)
        self.messages_layout.addStretch(1)

        self.scroll_area.setWidget(self.messages_container)
        root_layout.addWidget(self.scroll_area, 1)

        # Non-blocking search progress banner (shown during background QThread search)
        self.search_status_frame = QFrame()
        self.search_status_frame.setObjectName("GlassCard")
        status_layout = QVBoxLayout(self.search_status_frame)
        status_layout.setContentsMargins(14, 10, 14, 10)
        status_layout.setSpacing(6)

        self.search_status_label = QLabel("Searching approved folders...")
        self.search_status_label.setStyleSheet("color: #7DD3FC; font-size: 12px; font-weight: 600;")
        self.search_progress_bar = QProgressBar()
        self.search_progress_bar.setObjectName("SearchProgressBar")
        self.search_progress_bar.setRange(0, 0)
        self.search_progress_bar.setTextVisible(False)

        status_layout.addWidget(self.search_status_label)
        status_layout.addWidget(self.search_progress_bar)
        self.search_status_frame.hide()
        root_layout.addWidget(self.search_status_frame)

        # Voice listening / processing status banner
        self.voice_status_frame = QFrame()
        self.voice_status_frame.setObjectName("VoiceStatusBar")
        voice_layout = QHBoxLayout(self.voice_status_frame)
        voice_layout.setContentsMargins(14, 9, 14, 9)
        voice_layout.setSpacing(10)

        self.voice_status_label = QLabel("Listening... Speak into your microphone")
        self.voice_status_label.setStyleSheet("color: #00E5FF; font-size: 13px; font-weight: 600;")

        self.stop_listening_btn = QPushButton("Stop Listening")
        self.stop_listening_btn.setObjectName("SecondaryBtn")
        self.stop_listening_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_listening_btn.clicked.connect(self.voice_assistant.stop_listening)

        voice_layout.addWidget(self.voice_status_label, 1)
        voice_layout.addWidget(self.stop_listening_btn)
        self.voice_status_frame.hide()
        root_layout.addWidget(self.voice_status_frame)

        # Bottom input bar
        input_bar = QFrame()
        input_bar.setObjectName("InputBar")
        apply_neon_glow(input_bar, "#2979FF", blur_radius=20, alpha=45)
        input_layout = QHBoxLayout(input_bar)
        input_layout.setContentsMargins(12, 10, 12, 10)
        input_layout.setSpacing(10)

        self.mic_btn = QPushButton()
        self.mic_btn.setObjectName("MicBtn")
        self.mic_btn.setIcon(get_icon("mic.svg"))
        self.mic_btn.setIconSize(QSize(18, 18))
        self.mic_btn.setFixedSize(40, 40)
        self.mic_btn.setEnabled(True)
        self.mic_btn.setCheckable(True)
        self.mic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mic_btn.setToolTip("Click to speak to CAP AI (click again to stop)")
        self.mic_btn.clicked.connect(self.voice_assistant.toggle_listening)

        self.input_edit = QLineEdit()
        self.input_edit.setObjectName("ChatInput")
        self.input_edit.setPlaceholderText("Message CAP AI... (Press Enter to send)")
        self.input_edit.returnPressed.connect(lambda: self.send_message(source="text"))

        self.send_btn = QPushButton("  Send")
        self.send_btn.setObjectName("SendBtn")
        self.send_btn.setIcon(get_icon("send.svg"))
        self.send_btn.setIconSize(QSize(16, 16))
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.clicked.connect(lambda _checked=False: self.send_message(source="text"))
        apply_neon_glow(self.send_btn, "#00E5FF", blur_radius=18, alpha=80)

        input_layout.addWidget(self.mic_btn)
        input_layout.addWidget(self.input_edit, 1)
        input_layout.addWidget(self.send_btn)

        root_layout.addWidget(input_bar)

    def _clear_message_widgets(self) -> None:
        """Remove all existing bubble rows from the scroll layout."""
        while self.messages_layout.count() > 1:
            item = self.messages_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            elif item.layout() is not None:
                self._clear_child_layout(item.layout())

    def _clear_child_layout(self, child_layout) -> None:
        while child_layout.count():
            sub_item = child_layout.takeAt(0)
            if sub_item.widget() is not None:
                sub_item.widget().deleteLater()

    def _add_bubble(
        self,
        sender: str,
        text: str,
        is_user: bool,
        timestamp: str | None = None,
        results: list[FileSearchResult] | None = None,
        pending_action: CommandIntent | None = None,
    ) -> None:
        """Append a message bubble to the chat stream and scroll to bottom."""
        stamp = timestamp or datetime.now().strftime("%I:%M %p").lstrip("0")
        self._messages.append(
            {
                "sender": sender,
                "text": text,
                "is_user": is_user,
                "timestamp": stamp,
                "results": list(results) if results else [],
            }
        )

        row_layout = QHBoxLayout()
        row_layout.setContentsMargins(0, 0, 0, 0)
        bubble = MessageBubble(
            sender=sender,
            text=text,
            timestamp=stamp,
            is_user=is_user,
            results=results,
            approved_roots_provider=self._approved_folders_provider,
            pending_action=pending_action,
        )
        if pending_action is not None:
            bubble.action_confirmed.connect(self._execute_confirmed_action)

        if is_user:
            row_layout.addStretch(1)
            row_layout.addWidget(bubble)
        else:
            row_layout.addWidget(bubble)
            row_layout.addStretch(1)

        insert_index = max(0, self.messages_layout.count() - 1)
        self.messages_layout.insertLayout(insert_index, row_layout)
        QTimer.singleShot(20, self._scroll_to_bottom)

    def _connect_voice_signals(self) -> None:
        self.voice_assistant.state_changed.connect(self._on_voice_state_changed)
        self.voice_assistant.partial_transcript.connect(self._on_partial_transcript)
        self.voice_assistant.recognition_result_ready.connect(self._on_voice_recognition_result)
        self.voice_assistant.voice_error_with_speech.connect(self._on_voice_error)
        self.voice_assistant.speaking_changed.connect(self._on_speaking_changed)
        self.voice_assistant.wake_word_activated.connect(self._on_wake_word_activated)

    def _on_wake_word_activated(self) -> None:
        self.voice_status_label.setText('Activated by "Hey CAP" — Listening for command...')
        self.stop_listening_btn.show()
        self.voice_status_frame.show()

    def _on_voice_state_changed(self, state: str) -> None:
        if state == "listening":
            self.mic_btn.setChecked(True)
            self.voice_status_label.setText("Listening... Speak into your microphone")
            self.stop_listening_btn.show()
            self.voice_status_frame.show()
        elif state == "processing":
            self.mic_btn.setChecked(True)
            self.voice_status_label.setText("Processing speech...")
            self.stop_listening_btn.hide()
            self.voice_status_frame.show()
        elif state == "speaking":
            self.mic_btn.setChecked(False)
            self.voice_status_label.setText("CAP AI is speaking...")
            self.stop_listening_btn.hide()
            self.voice_status_frame.show()
        else:
            self.mic_btn.setChecked(False)
            self.voice_status_frame.hide()

    def _on_partial_transcript(self, partial: str) -> None:
        if partial:
            self.voice_status_label.setText(f'Listening: "{partial}"')

    def _on_voice_transcript_ready(self, recognized_text: str) -> None:
        self._pending_voice_result = None
        self.input_edit.setText(recognized_text)
        self.send_message(source="voice")

    def _on_voice_recognition_result(self, result: SpeechRecognitionResult) -> None:
        self._pending_voice_result = result
        self.input_edit.setText(result.text)
        self.send_message(source="voice")

    def _on_voice_error(self, error_message: str, spoken_message: str = "") -> None:
        self._add_bubble(APP_NAME, error_message, is_user=False)
        speech_text = spoken_message or "Sorry, I couldn't hear you. Please try again."
        self._maybe_speak(speech_text)

    def _on_speaking_changed(self, is_speaking: bool) -> None:
        self.stop_speaking_btn.setEnabled(is_speaking)

    def _on_speak_toggle(self, enabled: bool) -> None:
        self.voice_assistant.set_voice_output_enabled(enabled)
        self.speak_replies_toggled.emit(enabled)

    def _maybe_speak(self, text: str) -> None:
        if self.speak_replies_checkbox.isChecked():
            self.voice_assistant.speak_response(text)

    @staticmethod
    def _short_error_for_speech(
        visual_text: str,
        fallback: str = "Sorry, that action couldn't be completed.",
    ) -> str:
        """Keep error TTS brief and natural while preserving detailed text in chat."""
        cleaned = " ".join((visual_text or "").split())
        if (
            cleaned
            and len(cleaned) <= 80
            and ":" not in cleaned
            and "(" not in cleaned
        ):
            return cleaned
        return fallback

    def _scroll_to_bottom(self) -> None:
        scrollbar = self.scroll_area.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def shutdown_worker(self, shutting_down: bool = False) -> None:
        """Cancel and wait for active workers; tear down wake-word only on app shutdown."""
        if shutting_down:
            self.voice_assistant.shutdown()
        else:
            self.voice_assistant.stop_active_interaction()
        if self._active_worker is not None:
            self._active_worker.cancel()
            self._active_worker.wait(2000)
            self._active_worker.deleteLater()
            self._active_worker = None
            self.search_status_frame.hide()
        if self._launch_worker is not None:
            self._launch_worker.wait(2000)
            self._launch_worker.deleteLater()
            self._launch_worker = None
            self.search_status_frame.hide()
        if self._automation_worker is not None:
            self._automation_worker.wait(2000)
            self._automation_worker.deleteLater()
            self._automation_worker = None
            self.search_status_frame.hide()
        self.send_btn.setEnabled(True)

    def reset_to_welcome(self) -> None:
        """Reset chat history to the initial CAP AI welcome greeting."""
        self.shutdown_worker()
        self._messages.clear()
        self._clear_message_widgets()
        self._add_bubble(APP_NAME, WELCOME_MESSAGE, is_user=False)

    def clear_chat(self) -> None:
        """Clear the active conversation and show the welcome message again."""
        self.reset_to_welcome()
        self.input_edit.clear()
        self.input_edit.setFocus()
        self.chat_cleared.emit()

    def send_message(self, source: str = "text") -> None:
        """Route user input via safe command-intent recognition (File Search, App Control, Automation)."""
        user_text = self.input_edit.text().strip()
        if not user_text:
            return

        if (
            (self._active_worker is not None and self._active_worker.isRunning())
            or (self._launch_worker is not None and self._launch_worker.isRunning())
            or (self._automation_worker is not None and self._automation_worker.isRunning())
        ):
            return

        command_source = "voice" if source == "voice" else "text"
        voice_meta = self._pending_voice_result if command_source == "voice" else None
        self._pending_voice_result = None
        self.input_edit.clear()

        if voice_meta is not None:
            intent = recognize_command_intent(
                user_text,
                source=command_source,
                confidence=voice_meta.confidence,
                word_confidences=voice_meta.word_confidences,
                alternatives=voice_meta.alternatives,
                grammar_text=voice_meta.grammar_text,
                grammar_confidence=voice_meta.grammar_confidence,
                grammar_min_confidence=voice_meta.grammar_min_confidence,
            )
            debug_entry = {
                "raw_transcript": voice_meta.raw_text or user_text,
                "normalized_transcript": intent.normalized_transcript or user_text,
                "confidence": voice_meta.confidence,
                "alternatives": list(voice_meta.alternatives),
                "grammar_text": voice_meta.grammar_text,
                "grammar_confidence": voice_meta.grammar_confidence,
                "audio_info": voice_meta.audio_info,
                "was_normalized": intent.was_normalized,
                "normalization_reason": intent.normalization_reason,
                "is_ambiguous": intent.is_ambiguous,
                "intent_type": intent.intent_type,
            }
            self.last_voice_debug = debug_entry
            self.voice_debug_history.append(debug_entry)
            if len(self.voice_debug_history) > 25:
                del self.voice_debug_history[:-25]
            _VOICE_LOGGER.debug("Voice routing decision: %s", debug_entry)
        else:
            intent = recognize_command_intent(user_text, source=command_source)

        routed_text = intent.normalized_transcript or user_text
        self._add_bubble("You", routed_text, is_user=True)

        # Bypass confirmation only for voice-triggered allowlisted application launches
        auto_launch_voice_app = (
            command_source == "voice"
            and intent.intent_type == "app_launch"
            and intent.app_id in APPROVED_APPS
        )

        if intent.requires_confirmation and not auto_launch_voice_app:
            self._add_bubble(
                APP_NAME,
                intent.reply,
                is_user=False,
                pending_action=intent,
            )
            self.message_sent.emit(routed_text, intent.reply)
            self._maybe_speak(intent.spoken_reply or intent.reply)
        elif intent.intent_type == "app_launch" and intent.app_id is not None:
            self._start_app_launch(routed_text, intent.app_id)
        elif intent.intent_type == "file_search" and intent.search_query is not None:
            self._start_file_search(intent.search_query_text or routed_text, intent.search_query)
        elif intent.intent_type == "laptop_automation" and intent.automation_action_id is not None:
            self._start_laptop_automation(
                routed_text,
                intent.automation_action_id,
                confirmed=False,
                param=intent.action_param,
            )
        else:
            self._add_bubble(APP_NAME, intent.reply, is_user=False)
            self.message_sent.emit(routed_text, intent.reply)
            self._maybe_speak(intent.spoken_reply or intent.reply)

        self.input_edit.setFocus()

    def _execute_confirmed_action(self, intent: CommandIntent) -> None:
        """Execute a validated Phase 2, 3, 5, or 6 action after explicit user confirmation."""
        if intent.intent_type == "app_launch" and intent.app_id in APPROVED_APPS:
            self._start_app_launch(intent.confirmation_description, intent.app_id)
        elif intent.intent_type == "file_search" and intent.search_query is not None:
            self._start_file_search(
                intent.search_query_text or intent.confirmation_description,
                intent.search_query,
            )
        elif (
            intent.intent_type == "laptop_automation"
            and intent.automation_action_id == "take_screenshot"
        ):
            self._capture_and_save_screenshot(intent.confirmation_description)
        elif (
            intent.intent_type == "laptop_automation"
            and intent.automation_action_id in APPROVED_AUTOMATION_ACTIONS
        ):
            self._start_laptop_automation(
                intent.confirmation_description,
                intent.automation_action_id,
                confirmed=True,
                param=intent.action_param,
            )

    def _capture_and_save_screenshot(self, user_text: str) -> None:
        """Capture the primary screen on the Qt GUI thread after user confirmation."""
        try:
            screen = QGuiApplication.primaryScreen()
            if screen is None:
                msg = "Could not capture screenshot: no active display screen detected."
                self._add_bubble(APP_NAME, msg, is_user=False)
                self.message_sent.emit(user_text, msg)
                self._maybe_speak(self._short_error_for_speech(msg, fallback="Could not capture screenshot."))
                return

            pixmap = screen.grabWindow(0)
            if pixmap.isNull():
                msg = "Could not capture screenshot from the primary display."
                self._add_bubble(APP_NAME, msg, is_user=False)
                self.message_sent.emit(user_text, msg)
                self._maybe_speak(self._short_error_for_speech(msg, fallback="Could not capture screenshot."))
                return

            output_path = build_screenshot_path(self._screenshot_dir)
            if not pixmap.save(str(output_path), "PNG"):
                msg = f"Failed to save screenshot to {output_path}."
                self._add_bubble(APP_NAME, msg, is_user=False)
                self.message_sent.emit(user_text, msg)
                self._maybe_speak(self._short_error_for_speech(msg, fallback="Failed to save screenshot."))
                return

            result_item = FileSearchResult(
                name=output_path.name,
                path=output_path,
                folder=str(output_path.parent),
                file_type="PNG File",
                is_dir=False,
            )
            msg = f"Screenshot captured and saved as {output_path.name}."
            self._add_bubble(APP_NAME, msg, is_user=False, results=[result_item])
            self.message_sent.emit(user_text, msg)
            self._maybe_speak(msg)
        except Exception as exc:
            msg = f"Screenshot capture failed: {exc}"
            self._add_bubble(APP_NAME, msg, is_user=False)
            self.message_sent.emit(user_text, msg)
            self._maybe_speak(self._short_error_for_speech(msg, fallback="Screenshot capture failed."))

    def _start_laptop_automation(
        self,
        user_text: str,
        action_id: str,
        confirmed: bool = False,
        param: int | None = None,
    ) -> None:
        """Run an allowlisted laptop automation action in a background QThread."""
        spec = APPROVED_AUTOMATION_ACTIONS.get(action_id)
        display_name = spec.display_name if spec else action_id
        self.search_status_label.setText(f"Running {display_name}...")
        self.search_status_frame.show()
        self.send_btn.setEnabled(False)

        worker = AutomationWorker(action_id, confirmed=confirmed, param=param, parent=self)
        self._automation_worker = worker
        worker.automation_finished.connect(
            lambda result, prompt=user_text: self._on_automation_finished(prompt, result)
        )
        worker.start()

    def _on_automation_finished(self, user_text: str, result: AutomationResult) -> None:
        self.search_status_frame.hide()
        self.send_btn.setEnabled(True)
        if self._automation_worker is not None:
            self._automation_worker.wait(500)
            self._automation_worker.deleteLater()
            self._automation_worker = None

        self._add_bubble(APP_NAME, result.message, is_user=False)
        self.message_sent.emit(user_text, result.message)
        spoken = result.message if result.success else self._short_error_for_speech(result.message)
        self._maybe_speak(spoken)

    def _start_app_launch(self, user_text: str, app_id: str) -> None:
        """Launch an allowlisted application in a background QThread without blocking UI."""
        spec = APPROVED_APPS.get(app_id)
        display_name = spec.display_name if spec else app_id
        self.search_status_label.setText(f"Launching {display_name}...")
        self.search_status_frame.show()
        self.send_btn.setEnabled(False)

        worker = AppLaunchWorker(app_id, parent=self)
        self._launch_worker = worker
        worker.launch_finished.connect(
            lambda result, prompt=user_text: self._on_app_launch_finished(prompt, result)
        )
        worker.start()

    def _on_app_launch_finished(self, user_text: str, result: LaunchResult) -> None:
        self.search_status_frame.hide()
        self.send_btn.setEnabled(True)
        if self._launch_worker is not None:
            self._launch_worker.wait(500)
            self._launch_worker.deleteLater()
            self._launch_worker = None

        self._add_bubble(APP_NAME, result.message, is_user=False)
        self.message_sent.emit(user_text, result.message)
        spoken = result.message if result.success else self._short_error_for_speech(result.message)
        self._maybe_speak(spoken)

    def _start_file_search(self, user_text: str, search_query) -> None:
        """Launch a non-blocking QThread file search across approved folders."""
        approved_roots = self._approved_folders_provider()
        self.search_status_label.setText("Searching approved folders...")
        self.search_status_frame.show()
        self.send_btn.setEnabled(False)

        worker = FileSearchWorker(search_query, approved_roots, parent=self)
        self._active_worker = worker
        worker.progress_updated.connect(self._on_search_progress)
        worker.search_finished.connect(
            lambda response, prompt=user_text: self._on_search_finished(prompt, response)
        )
        worker.start()

    def _on_search_progress(self, scanned_count: int, folder_name: str) -> None:
        self.search_status_label.setText(
            f"Searching approved folders... Scanned {scanned_count} items (in {folder_name})"
        )

    def _on_search_finished(self, user_text: str, response: SearchResponse) -> None:
        self.search_status_frame.hide()
        self.send_btn.setEnabled(True)
        if self._active_worker is not None:
            self._active_worker.wait(500)
            self._active_worker.deleteLater()
            self._active_worker = None

        if response.error_message:
            reply_text = response.error_message
            self._add_bubble(APP_NAME, reply_text, is_user=False)
            self.message_sent.emit(user_text, reply_text)
            self._maybe_speak(
                self._short_error_for_speech(
                    reply_text,
                    fallback="Sorry, I couldn't complete the file search.",
                )
            )
            return

        if not response.results:
            note = (
                f" (Skipped {response.skipped_folders} inaccessible folder(s).)"
                if response.skipped_folders
                else ""
            )
            reply_text = (
                "No matching files or folders were found in your approved folders "
                f"(Desktop, Documents, Downloads, and approved project folders).{note}"
            )
            self._add_bubble(APP_NAME, reply_text, is_user=False)
            self.message_sent.emit(user_text, reply_text)
            self._maybe_speak("No matching files were found.")
            return

        count = len(response.results)
        if response.truncated:
            header_text = (
                f"I found {count}+ matching items (showing top {count}). "
                "Select a result below to open it:"
            )
        else:
            noun = "item" if count == 1 else "items"
            header_text = f"I found {count} matching {noun}:"

        if response.skipped_folders:
            header_text += f"\n(Skipped {response.skipped_folders} inaccessible folder(s).)"

        self._add_bubble(
            APP_NAME,
            header_text,
            is_user=False,
            results=response.results,
        )
        self.message_sent.emit(user_text, header_text)
        self._maybe_speak(header_text)

    def has_user_messages(self) -> bool:
        """Return True if at least one user message exists in the active chat."""
        return any(bool(msg["is_user"]) for msg in self._messages)

    def get_messages(self) -> list[dict]:
        """Return a copy of the current session's messages."""
        return [dict(msg) for msg in self._messages]

    def load_messages(self, messages: list[dict]) -> None:
        """Restore a previously saved local chat session into the chat view."""
        self.shutdown_worker()
        self._messages.clear()
        self._clear_message_widgets()
        for msg in messages:
            self._add_bubble(
                sender=str(msg["sender"]),
                text=str(msg["text"]),
                is_user=bool(msg["is_user"]),
                timestamp=str(msg["timestamp"]),
                results=msg.get("results") or None,
            )


class ChatHistoryPage(QWidget):
    """Local in-memory chat history viewer for the current session."""

    session_selected = Signal(int)
    new_chat_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        header = QFrame()
        header.setObjectName("TopHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 12, 18, 12)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Chat History")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Saved conversations from your current local CAP AI session")
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)

        new_btn = QPushButton("  Start New Chat")
        new_btn.setObjectName("SecondaryBtn")
        new_btn.setIcon(get_icon("new_chat.svg"))
        new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_btn.clicked.connect(self.new_chat_requested.emit)

        header_layout.addLayout(title_col, 1)
        header_layout.addWidget(new_btn)
        layout.addWidget(header)

        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("ChatScrollArea")
        self.scroll_area.setWidgetResizable(True)

        self.list_container = QWidget()
        self.list_container.setObjectName("ChatMessagesContainer")
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(2, 4, 6, 4)
        self.list_layout.setSpacing(12)
        self.list_layout.addStretch(1)

        self.scroll_area.setWidget(self.list_container)
        layout.addWidget(self.scroll_area, 1)

        self.refresh_sessions([])

    def refresh_sessions(self, sessions: list[dict]) -> None:
        """Render the list of local chat sessions."""
        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

        if not sessions:
            empty_card = QFrame()
            empty_card.setObjectName("GlassCard")
            empty_layout = QVBoxLayout(empty_card)
            empty_layout.setContentsMargins(24, 28, 24, 28)
            empty_layout.setSpacing(8)

            empty_title = QLabel("No Archived Conversations Yet")
            empty_title.setStyleSheet("color: #F8FAFC; font-size: 16px; font-weight: 600;")
            empty_desc = QLabel(
                "Send a message on Home and click 'New Chat' in the sidebar to store "
                "the conversation here during this session."
            )
            empty_desc.setStyleSheet("color: #94A3B8; font-size: 13px;")
            empty_desc.setWordWrap(True)

            empty_layout.addWidget(empty_title)
            empty_layout.addWidget(empty_desc)
            self.list_layout.insertWidget(0, empty_card)
            return

        for index, session in enumerate(reversed(sessions)):
            actual_index = len(sessions) - 1 - index
            card = QFrame()
            card.setObjectName("SettingRowCard")
            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(18, 14, 18, 14)
            card_layout.setSpacing(12)

            info_col = QVBoxLayout()
            info_col.setSpacing(4)
            title_lbl = QLabel(session["title"])
            title_lbl.setStyleSheet("color: #F8FAFC; font-size: 14px; font-weight: 600;")
            meta_lbl = QLabel(
                f"{session['created_at']}  •  {len(session['messages'])} messages"
            )
            meta_lbl.setStyleSheet("color: #64748B; font-size: 12px;")
            info_col.addWidget(title_lbl)
            info_col.addWidget(meta_lbl)

            open_btn = QPushButton("Open Chat")
            open_btn.setObjectName("SecondaryBtn")
            open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            open_btn.clicked.connect(
                lambda _checked=False, idx=actual_index: self.session_selected.emit(idx)
            )

            card_layout.addLayout(info_col, 1)
            card_layout.addWidget(open_btn)
            self.list_layout.insertWidget(self.list_layout.count() - 1, card)
