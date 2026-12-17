"""Right-side status and future-capabilities panel for CAP AI."""

from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTextToSpeech import QTextToSpeech
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from modules.app_launcher import is_launcher_available
from modules.laptop_automation import is_laptop_automation_available
from modules.speech_recognition import is_speech_recognition_available
from modules.system_controls import is_brightness_available, is_radio_control_available
from ui import APP_VERSION, SYSTEM_NAME, apply_neon_glow


class InfoPanel(QFrame):
    """Right panel displaying assistant status, live clock, system info, and roadmap items."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("InfoPanel")
        self.setFixedWidth(290)
        self._use_24h = False
        self._build_ui()

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._update_datetime)
        self._clock_timer.start(1000)
        self._update_datetime()

    def _build_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(18, 22, 18, 18)
        outer_layout.setSpacing(14)

        panel_title = QLabel("SYSTEM TELEMETRY")
        panel_title.setObjectName("SectionHeader")
        outer_layout.addWidget(panel_title)

        # Assistant Status card
        status_card = QFrame()
        status_card.setObjectName("InfoCard")
        status_layout = QVBoxLayout(status_card)
        status_layout.setContentsMargins(14, 12, 14, 12)
        status_layout.setSpacing(6)

        status_caption = QLabel("Assistant Status")
        status_caption.setObjectName("InfoLabel")

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        dot = QLabel("●")
        dot.setStyleSheet("color: #00E5FF; font-size: 14px;")
        apply_neon_glow(dot, "#00E5FF", blur_radius=12, alpha=180)

        self.status_value = QLabel("UI Ready")
        self.status_value.setObjectName("InfoValue")
        status_row.addWidget(dot)
        status_row.addWidget(self.status_value)
        status_row.addStretch(1)

        status_layout.addWidget(status_caption)
        status_layout.addLayout(status_row)

        launcher_active = is_launcher_available()
        app_ctrl_text = "Application Control: Active" if launcher_active else "Application Control: Inactive"
        self.app_control_status = QLabel(app_ctrl_text)
        self.app_control_status.setStyleSheet(
            "color: #00E5FF; font-size: 12px; font-weight: 600;"
            if launcher_active
            else "color: #64748B; font-size: 12px; font-weight: 600;"
        )
        status_layout.addWidget(self.app_control_status)

        automation_active = is_laptop_automation_available()
        self.automation_status = QLabel(
            "Laptop Automation: Active" if automation_active else "Laptop Automation: Inactive"
        )
        self.automation_status.setWordWrap(True)
        self.automation_status.setStyleSheet(
            "color: #00E5FF; font-size: 12px; font-weight: 600;"
            if automation_active
            else "color: #64748B; font-size: 12px; font-weight: 600;"
        )
        status_layout.addWidget(self.automation_status)

        self.wake_word_status = QLabel("Wake Word: Disabled")
        self.wake_word_status.setWordWrap(True)
        self.wake_word_status.setStyleSheet("color: #64748B; font-size: 12px; font-weight: 600;")
        status_layout.addWidget(self.wake_word_status)
        outer_layout.addWidget(status_card)

        # Current Date and Time card
        clock_card = QFrame()
        clock_card.setObjectName("InfoCard")
        clock_layout = QVBoxLayout(clock_card)
        clock_layout.setContentsMargins(14, 12, 14, 12)
        clock_layout.setSpacing(4)

        clock_caption = QLabel("Current Date & Time")
        clock_caption.setObjectName("InfoLabel")
        self.time_label = QLabel("--:--:--")
        self.time_label.setObjectName("ClockTime")
        self.date_label = QLabel("Loading date...")
        self.date_label.setObjectName("ClockDate")

        clock_layout.addWidget(clock_caption)
        clock_layout.addWidget(self.time_label)
        clock_layout.addWidget(self.date_label)
        outer_layout.addWidget(clock_card)

        # System & Version card
        sys_card = QFrame()
        sys_card.setObjectName("InfoCard")
        sys_layout = QVBoxLayout(sys_card)
        sys_layout.setContentsMargins(14, 12, 14, 12)
        sys_layout.setSpacing(10)

        sys_row = QHBoxLayout()
        sys_key = QLabel("System")
        sys_key.setObjectName("InfoLabel")
        sys_val = QLabel(SYSTEM_NAME)
        sys_val.setObjectName("InfoValue")
        sys_row.addWidget(sys_key)
        sys_row.addStretch(1)
        sys_row.addWidget(sys_val)

        ver_row = QHBoxLayout()
        ver_key = QLabel("Version")
        ver_key.setObjectName("InfoLabel")
        ver_val = QLabel(APP_VERSION)
        ver_val.setObjectName("InfoValue")
        ver_row.addWidget(ver_key)
        ver_row.addStretch(1)
        ver_row.addWidget(ver_val)

        sys_layout.addLayout(sys_row)
        sys_layout.addLayout(ver_row)
        outer_layout.addWidget(sys_card)

        # Capabilities header
        cap_header = QLabel("CAPABILITIES")
        cap_header.setObjectName("SectionHeader")
        outer_layout.addWidget(cap_header)

        # Scrollable list of active and future capability items
        cap_scroll = QScrollArea()
        cap_scroll.setObjectName("ChatScrollArea")
        cap_scroll.setWidgetResizable(True)
        cap_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        cap_container = QWidget()
        cap_container.setObjectName("ChatMessagesContainer")
        cap_layout = QVBoxLayout(cap_container)
        cap_layout.setContentsMargins(0, 0, 2, 0)
        cap_layout.setSpacing(8)

        speech_active = is_speech_recognition_available()
        tts_active = bool(QTextToSpeech.availableEngines())
        brightness_active = is_brightness_available()
        radio_active = is_radio_control_available()

        capabilities = [
            ("File Search & Open", True),
            ("Application Control", launcher_active),
            ("Laptop Automation", automation_active),
            ("Media & Screenshot", automation_active),
            ("Brightness Control", brightness_active),
            ("Radio Toggles", radio_active),
            ("Wake Word ('Hey CAP')", speech_active),
            ("Voice Recognition", speech_active),
            ("Text-to-Speech", tts_active),
            ("Local Intent Engine", True),
        ]

        for name, is_active in capabilities:
            item = QFrame()
            item.setObjectName("CapabilityItem")
            item.setEnabled(is_active)
            row = QHBoxLayout(item)
            row.setContentsMargins(12, 9, 12, 9)
            row.setSpacing(8)

            lbl = QLabel(name)
            lbl.setObjectName("CapabilityTitle")
            if is_active:
                lbl.setStyleSheet("color: #E2E8F0; font-size: 13px; font-weight: 600;")

            badge = QLabel("Active" if is_active else "Inactive")
            badge.setObjectName("ActiveCapabilityBadge" if is_active else "InactiveBadge")

            row.addWidget(lbl)
            row.addStretch(1)
            row.addWidget(badge)
            cap_layout.addWidget(item)

        cap_layout.addStretch(1)
        cap_scroll.setWidget(cap_container)
        outer_layout.addWidget(cap_scroll, 1)

    def set_24_hour_clock(self, enabled: bool) -> None:
        """Toggle between 12-hour and 24-hour time formatting."""
        self._use_24h = enabled
        self._update_datetime()

    def set_wake_status(self, status_text: str) -> None:
        """Update the displayed 'Hey CAP' wake-word listener status."""
        self.wake_word_status.setText(f"Wake Word: {status_text}")
        is_active = "listening" in status_text.lower() or "activated" in status_text.lower()
        color = "#00E5FF" if is_active else "#64748B"
        self.wake_word_status.setStyleSheet(
            f"color: {color}; font-size: 12px; font-weight: 600;"
        )

    def _update_datetime(self) -> None:
        now = datetime.now()
        if self._use_24h:
            self.time_label.setText(now.strftime("%H:%M:%S"))
        else:
            self.time_label.setText(now.strftime("%I:%M:%S %p").lstrip("0"))
        self.date_label.setText(now.strftime("%A, %b %d, %Y"))
