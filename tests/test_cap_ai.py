"""Automated unit and UI integration tests for CAP AI (Phases 1–5)."""

from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QObject, Qt, QTimer, Signal
from PySide6.QtTest import QTest
from PySide6.QtTextToSpeech import QTextToSpeech
from PySide6.QtWidgets import QApplication, QLabel

from modules.app_launcher import (
    APPROVED_APPS,
    is_launcher_available,
    launch_application,
    parse_launch_command,
    resolve_approved_executable,
)
from modules.command_router import (
    BLOCKED_COMMAND_REPLY,
    UNRECOGNIZED_COMMAND_REPLY,
    recognize_command_intent,
)
from modules.file_search import parse_search_query, search_files
from modules.laptop_automation import (
    APPROVED_AUTOMATION_ACTIONS,
    execute_automation_action,
    is_laptop_automation_available,
)
from modules.speech_recognition import (
    SpeechRecognitionResult,
    SpeechRecognitionWorker,
    check_microphone_available,
    is_speech_recognition_available,
)
from modules.text_to_speech import TextToSpeechService
from modules.voice_assistant import VoiceAssistantController
from ui import APP_NAME, APP_VERSION, DEFAULT_REPLY, WELCOME_MESSAGE, get_app_stylesheet
from ui.chat_panel import MessageBubble
from ui.main_window import MainWindow


class TestAppLauncher(unittest.TestCase):
    """Tests for Phase 3 allowlist, command parsing, and safe launching."""

    def test_allowlist_contains_exact_seven_apps(self) -> None:
        self.assertEqual(
            set(APPROVED_APPS.keys()),
            {"chrome", "vscode", "notepad", "calculator", "explorer", "settings", "downloads"},
        )

    def test_parse_approved_commands_and_aliases(self) -> None:
        cases = {
            "Open Chrome": "chrome",
            "launch google chrome": "chrome",
            "Launch VS Code": "vscode",
            "Start visual studio code": "vscode",
            "Open Notepad": "notepad",
            "Start Calculator": "calculator",
            "open calc": "calculator",
            "Open File Explorer": "explorer",
            "open explorer": "explorer",
            "Open Windows Settings": "settings",
            "open settings": "settings",
            "Open Downloads": "downloads",
            "open downloads folder": "downloads",
        }
        for phrase, expected_id in cases.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(parse_launch_command(phrase), expected_id)

    def test_rejects_unapproved_commands_and_file_search_queries(self) -> None:
        rejected = [
            "Open PowerShell",
            "Launch cmd",
            "Open C:\\Windows\\System32\\cmd.exe",
            "Start shutdown",
            "Find my Java files",
            "Find files in Downloads",
            "Hello CAP AI",
        ]
        for phrase in rejected:
            with self.subTest(phrase=phrase):
                self.assertIsNone(parse_launch_command(phrase))

        res = launch_application("powershell")
        self.assertFalse(res.success)
        self.assertIn("allowlist", res.message.lower())

    def test_windows_builtin_detection(self) -> None:
        self.assertTrue(is_launcher_available())
        self.assertIsNotNone(resolve_approved_executable("notepad"))
        self.assertIsNotNone(resolve_approved_executable("calculator"))
        self.assertIsNotNone(resolve_approved_executable("explorer"))

    def test_launch_uses_popen_without_shell_and_handles_missing_app(self) -> None:
        with patch("modules.app_launcher.resolve_approved_executable", return_value=Path(r"C:\Apps\chrome.exe")):
            with patch("modules.app_launcher.subprocess.Popen") as mock_popen:
                res = launch_application("chrome")
                self.assertTrue(res.success)
                self.assertEqual(res.message, "Chrome opened successfully.")
                mock_popen.assert_called_once()
                _, kwargs = mock_popen.call_args
                self.assertFalse(kwargs.get("shell", False))

        with patch("modules.app_launcher.resolve_approved_executable", return_value=None):
            res_missing = launch_application("calculator")
            self.assertFalse(res_missing.success)
            self.assertEqual(
                res_missing.message,
                "Calculator could not be opened. Application may not be installed.",
            )

    def test_launch_settings_and_downloads_via_startfile(self) -> None:
        with patch("modules.app_launcher.os.startfile") as mock_startfile:
            res_settings = launch_application("settings")
            self.assertTrue(res_settings.success)
            self.assertEqual(res_settings.message, "Windows Settings opened successfully.")
            mock_startfile.assert_called_with("ms-settings:")

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            downloads = fake_home / "Downloads"
            downloads.mkdir()
            with patch("modules.app_launcher.Path.home", return_value=fake_home):
                with patch("modules.app_launcher.os.startfile") as mock_startfile:
                    res_dl = launch_application("downloads")
                    self.assertTrue(res_dl.success)
                    self.assertEqual(res_dl.message, "Downloads folder opened successfully.")
                    mock_startfile.assert_called_with(str(downloads))


class TestCapAiUiIntegration(unittest.TestCase):
    """End-to-end UI tests across Phases 1, 2, and 3."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)
        cls.app.setApplicationName(APP_NAME)
        cls.app.setApplicationVersion(APP_VERSION)
        cls.app.setStyleSheet(get_app_stylesheet())

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="cap_ai_phase3_"))
        (self.temp_dir / "sample.py").write_text("print('ok')", encoding="utf-8")
        # Prevent real speaker playback during automated UI tests
        self._tts_say_patcher = patch.object(QTextToSpeech, "say", lambda *_args, **_kwargs: None)
        self._tts_stop_patcher = patch.object(QTextToSpeech, "stop", lambda *_args, **_kwargs: None)
        self._tts_say_patcher.start()
        self._tts_stop_patcher.start()

        self.win = MainWindow()
        self.win._default_approved_folders = []
        self.win.settings_page.add_project_folder(self.temp_dir)
        self.win.show()
        self.app.processEvents()

    def tearDown(self) -> None:
        self.win.close()
        self.app.processEvents()
        self._tts_say_patcher.stop()
        self._tts_stop_patcher.stop()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _wait_for_workers(self, timeout_ms: int = 6000) -> None:
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)

        def _check() -> None:
            if (
                self.win.chat_panel._active_worker is None
                and self.win.chat_panel._launch_worker is None
                and self.win.chat_panel._automation_worker is None
            ):
                loop.quit()

        poll = QTimer()
        poll.timeout.connect(_check)
        poll.start(20)
        timer.start(timeout_ms)
        loop.exec()
        poll.stop()
        self.assertIsNone(self.win.chat_panel._active_worker)
        self.assertIsNone(self.win.chat_panel._launch_worker)
        self.assertIsNone(self.win.chat_panel._automation_worker)

    def test_info_panel_displays_application_control_active(self) -> None:
        labels = [lbl.text() for lbl in self.win.info_panel.findChildren(QLabel)]
        self.assertIn("UI Ready", labels)
        self.assertIn("Application Control: Active", labels)
        self.assertIn("Application Control", labels)

    def test_chat_launches_approved_apps_non_blocking(self) -> None:
        with patch("modules.app_launcher.resolve_approved_executable", return_value=Path(r"C:\Windows\System32\notepad.exe")):
            with patch("modules.app_launcher.subprocess.Popen"):
                self.win.chat_panel.input_edit.setFocus()
                QTest.keyClicks(self.win.chat_panel.input_edit, "Launch Notepad")
                QTest.keyClick(self.win.chat_panel.input_edit, Qt.Key.Key_Return)
                self.assertIsNotNone(self.win.chat_panel._launch_worker)
                self._wait_for_workers()

        self.assertEqual(self.win.chat_panel.get_messages()[-1]["text"], "Notepad opened successfully.")

        with patch("modules.app_launcher.resolve_approved_executable", return_value=None):
            self.win.chat_panel.input_edit.setText("Start Calculator")
            self.win.chat_panel.send_btn.click()
            self._wait_for_workers()

        self.assertEqual(
            self.win.chat_panel.get_messages()[-1]["text"],
            "Calculator could not be opened. Application may not be installed.",
        )

    def test_unrecognized_and_phase2_search_preserved(self) -> None:
        # Blocked dangerous command is refused without executing anything
        self.win.chat_panel.input_edit.setText("Open PowerShell")
        self.win.chat_panel.send_btn.click()
        self.app.processEvents()
        self.assertEqual(self.win.chat_panel.get_messages()[-1]["text"], BLOCKED_COMMAND_REPLY)

        # General non-command Q&A returns focused guidance instead of general AI chat
        self.win.chat_panel.input_edit.setText("Explain quantum physics")
        self.win.chat_panel.send_btn.click()
        self.app.processEvents()
        self.assertEqual(self.win.chat_panel.get_messages()[-1]["text"], UNRECOGNIZED_COMMAND_REPLY)

        # Phase 2 file search still works
        self.win.chat_panel.input_edit.setText("Search Python files.")
        self.win.chat_panel.send_btn.click()
        self._wait_for_workers()
        last_bubble = self.win.chat_panel.findChildren(MessageBubble)[-1]
        self.assertIsNotNone(last_bubble.results_list)
        items = [last_bubble.results_list.item(i).text() for i in range(last_bubble.results_list.count())]
        self.assertTrue(any("sample.py" in item for item in items))

        # Phase 1 navigation & Clear Chat
        self.win.sidebar._nav_buttons["settings"].click()
        self.app.processEvents()
        self.assertIs(self.win.stack.currentWidget(), self.win.settings_page)
        self.win.sidebar._nav_buttons["home"].click()
        self.app.processEvents()
        self.win.chat_panel.clear_btn.click()
        self.app.processEvents()
        self.assertEqual(len(self.win.chat_panel.get_messages()), 1)
        self.assertEqual(self.win.chat_panel.get_messages()[0]["text"], WELCOME_MESSAGE)


class _FakeSpeechWorker(QObject):
    """Deterministic fake worker mimicking SpeechRecognitionWorker signals."""

    listening_started = Signal()
    processing_started = Signal()
    partial_text = Signal(str)
    recognition_finished = Signal(object)

    def __init__(self, result: SpeechRecognitionResult, auto_finish: bool = True):
        super().__init__()
        self._result = result
        self._auto_finish = auto_finish
        self._running = False
        self.stop_requested = False

    def isRunning(self) -> bool:
        return self._running

    def start(self) -> None:
        self._running = True
        self.listening_started.emit()
        if self._auto_finish:
            QTimer.singleShot(20, self._complete)

    def request_stop(self) -> None:
        self.stop_requested = True
        if self._running:
            QTimer.singleShot(10, self._complete)

    def wait(self, _ms: int = 0) -> bool:
        self._running = False
        return True

    def _complete(self) -> None:
        self.processing_started.emit()
        self._running = False
        self.recognition_finished.emit(self._result)


class TestVoiceAssistant(unittest.TestCase):
    """Tests for Phase 4 speech recognition, TTS, microphone UI, and voice routing."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)
        cls.app.setApplicationName(APP_NAME)
        cls.app.setApplicationVersion(APP_VERSION)
        cls.app.setStyleSheet(get_app_stylesheet())

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="cap_ai_phase4_"))
        (self.temp_dir / "voice_test.py").write_text("print('voice')", encoding="utf-8")
        self._tts_say_patcher = patch.object(QTextToSpeech, "say", lambda *_args, **_kwargs: None)
        self._tts_stop_patcher = patch.object(QTextToSpeech, "stop", lambda *_args, **_kwargs: None)
        self._tts_say_patcher.start()
        self._tts_stop_patcher.start()

    def tearDown(self) -> None:
        self._tts_say_patcher.stop()
        self._tts_stop_patcher.stop()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_microphone_initialization_and_unavailable_device(self) -> None:
        self.assertTrue(is_speech_recognition_available())
        with patch("modules.speech_recognition.sd.query_devices", return_value={"name": "Mock Mic", "max_input_channels": 1}):
            ok, info = check_microphone_available()
            self.assertTrue(ok)
            self.assertEqual(info, "Mock Mic")

        with patch("modules.speech_recognition.sd.query_devices", side_effect=OSError("No device")):
            ok_fail, err_fail = check_microphone_available()
            self.assertFalse(ok_fail)
            self.assertIn("unavailable", err_fail.lower())

            worker = SpeechRecognitionWorker()
            results: list[SpeechRecognitionResult] = []
            worker.recognition_finished.connect(results.append)
            worker.run()
            self.assertEqual(len(results), 1)
            self.assertFalse(results[0].success)

    def test_tts_response_and_stop_speaking(self) -> None:
        tts = TextToSpeechService()
        self.assertTrue(tts.is_available())
        spoken: list[str] = []

        with patch.object(tts._tts, "say", side_effect=lambda txt: spoken.append(txt)):
            with patch.object(tts._tts, "stop") as mock_stop:
                self.assertTrue(tts.speak("Hello from CAP AI"))
                self.assertEqual(spoken, ["Hello from CAP AI"])
                tts._on_state_changed(QTextToSpeech.State.Speaking)
                self.assertTrue(tts.is_speaking())
                tts.stop()
                mock_stop.assert_called()
                self.assertFalse(tts.is_speaking())

    def test_start_and_stop_listening_ui_and_failure_message(self) -> None:
        win = MainWindow()
        win.show()
        self.app.processEvents()

        self.assertTrue(win.chat_panel.mic_btn.isEnabled())
        info_labels = [lbl.text() for lbl in win.info_panel.findChildren(QLabel)]
        self.assertIn("Voice Recognition", info_labels)
        self.assertIn("Text-to-Speech", info_labels)

        # Start listening then immediately stop listening before completion
        worker_holder: list[_FakeSpeechWorker] = []

        def _make_worker():
            w = _FakeSpeechWorker(
                SpeechRecognitionResult(success=False, error_message="Listening stopped. No speech was detected."),
                auto_finish=False,
            )
            worker_holder.append(w)
            return w

        win.chat_panel.voice_assistant._worker_factory = _make_worker
        win.chat_panel.mic_btn.click()
        self.app.processEvents()
        self.assertTrue(win.chat_panel.mic_btn.isChecked())
        self.assertTrue(win.chat_panel.voice_status_frame.isVisible())

        # Stop via Stop Listening button
        win.chat_panel.stop_listening_btn.click()
        QTest.qWait(60)
        self.app.processEvents()
        self.assertTrue(worker_holder[0].stop_requested)
        self.assertFalse(win.chat_panel.mic_btn.isChecked())
        self.assertIn("No speech was detected", win.chat_panel.get_messages()[-1]["text"])
        win.close()

    def test_voice_commands_route_to_app_control_and_file_search(self) -> None:
        win = MainWindow()
        win._default_approved_folders = []
        win.settings_page.add_project_folder(self.temp_dir)
        win.show()
        self.app.processEvents()

        spoken_replies: list[str] = []
        win.chat_panel.voice_assistant.speak_response = lambda txt: (spoken_replies.append(txt), True)[1]

        # 1. Voice command -> Phase 3 Application Control ("Open Chrome")
        win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
            SpeechRecognitionResult(success=True, text="Open Chrome")
        )
        with patch("modules.app_launcher.resolve_approved_executable", return_value=Path(r"C:\Apps\chrome.exe")):
            with patch("modules.app_launcher.subprocess.Popen"):
                win.chat_panel.mic_btn.click()
                QTest.qWait(120)
                self.app.processEvents()

        self.assertEqual(win.chat_panel.get_messages()[-1]["text"], "Chrome opened successfully.")
        self.assertIn("Chrome opened successfully.", spoken_replies)

        # 2. Voice command -> Phase 2 Smart File Search ("Find Python files")
        win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
            SpeechRecognitionResult(success=True, text="Find Python files")
        )
        win.chat_panel.mic_btn.click()

        loop = QEventLoop()
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(loop.quit)

        def _poll_done() -> None:
            if (
                not win.chat_panel.voice_assistant.is_listening()
                and win.chat_panel._active_worker is None
                and len(win.chat_panel.get_messages()) >= 5
            ):
                loop.quit()

        poller = QTimer()
        poller.timeout.connect(_poll_done)
        poller.start(20)
        timeout.start(6000)
        loop.exec()
        poller.stop()
        self.app.processEvents()

        last_bubble = win.chat_panel.findChildren(MessageBubble)[-1]
        self.assertIsNotNone(last_bubble.results_list)
        items = [last_bubble.results_list.item(i).text() for i in range(last_bubble.results_list.count())]
        self.assertTrue(any("voice_test.py" in item for item in items))
        self.assertTrue(any("I found 1 matching item:" in s for s in spoken_replies))

        # 3. Stop Speaking button enabled while speaking and stops TTS
        win.chat_panel.voice_assistant._on_tts_started()
        self.app.processEvents()
        self.assertTrue(win.chat_panel.stop_speaking_btn.isEnabled())
        with patch.object(win.chat_panel.voice_assistant, "stop_speaking") as mock_stop_speak:
            win.chat_panel.stop_speaking_btn.click()
            mock_stop_speak.assert_called_once()

        win.close()


class TestCommandRouterAndAutomation(unittest.TestCase):
    """Unit tests for local command-intent recognition and safe laptop automation."""

    def test_intent_recognition_across_all_capabilities(self) -> None:
        # Phase 2 File Search (direct & NL)
        search_nl = recognize_command_intent("Where is my resume?")
        self.assertEqual(search_nl.intent_type, "file_search")
        self.assertIsNotNone(search_nl.search_query)

        # Phase 3 App Control (direct & NL)
        app_direct = recognize_command_intent("Open Chrome")
        self.assertEqual(app_direct.intent_type, "app_launch")
        self.assertEqual(app_direct.app_id, "chrome")
        self.assertFalse(app_direct.requires_confirmation)

        app_nl = recognize_command_intent("Could you bring up my web browser?")
        self.assertEqual(app_nl.intent_type, "app_launch")
        self.assertEqual(app_nl.app_id, "chrome")
        self.assertTrue(app_nl.requires_confirmation)
        self.assertEqual(app_nl.source, "text")

        app_nl_voice = recognize_command_intent("Could you bring up my web browser?", source="voice")
        self.assertEqual(app_nl_voice.intent_type, "app_launch")
        self.assertEqual(app_nl_voice.app_id, "chrome")
        self.assertFalse(app_nl_voice.requires_confirmation)
        self.assertEqual(app_nl_voice.source, "voice")

        lock_voice = recognize_command_intent("Lock my screen", source="voice")
        self.assertEqual(lock_voice.intent_type, "laptop_automation")
        self.assertTrue(lock_voice.requires_confirmation)

        # Phase 5 Laptop Automation (non-sensitive vs sensitive)
        batt = recognize_command_intent("Check battery status")
        self.assertEqual(batt.intent_type, "laptop_automation")
        self.assertEqual(batt.automation_action_id, "battery_status")
        self.assertFalse(batt.requires_confirmation)

        lock = recognize_command_intent("Lock my screen")
        self.assertEqual(lock.intent_type, "laptop_automation")
        self.assertEqual(lock.automation_action_id, "lock_screen")
        self.assertTrue(lock.requires_confirmation)

        sleep_cmd = recognize_command_intent("Put my laptop to sleep")
        self.assertEqual(sleep_cmd.intent_type, "laptop_automation")
        self.assertEqual(sleep_cmd.automation_action_id, "sleep_laptop")
        self.assertTrue(sleep_cmd.requires_confirmation)

    def test_security_blocking_and_unrecognized_handling(self) -> None:
        for dangerous in ("Open PowerShell", "Shutdown PC", "Delete all files", "Run cmd"):
            with self.subTest(cmd=dangerous):
                intent = recognize_command_intent(dangerous)
                self.assertEqual(intent.intent_type, "blocked")

        general = recognize_command_intent("Tell me a joke about history")
        self.assertEqual(general.intent_type, "unrecognized")

    def test_laptop_automation_allowlist_and_confirmation_guard(self) -> None:
        self.assertTrue(is_laptop_automation_available())

        # Unapproved action refused
        bad = execute_automation_action("format_c_drive", confirmed=True)
        self.assertFalse(bad.success)
        self.assertIn("allowlist", bad.message.lower())

        # Sensitive action refused without explicit confirmation
        unconfirmed_lock = execute_automation_action("lock_screen", confirmed=False)
        self.assertFalse(unconfirmed_lock.success)
        self.assertIn("confirmation", unconfirmed_lock.message.lower())

        # Real read-only telemetry works safely
        storage = execute_automation_action("storage_status")
        self.assertTrue(storage.success)
        self.assertIn("GB free", storage.message)

        battery = execute_automation_action("battery_status")
        self.assertTrue(battery.success)

        # Media key & settings URI calls
        with patch("modules.laptop_automation._send_media_key") as mock_key:
            vol = execute_automation_action("volume_up")
            self.assertTrue(vol.success)
            mock_key.assert_called_once()

        with patch("modules.laptop_automation.os.startfile") as mock_start:
            wifi = execute_automation_action("wifi_settings")
            self.assertTrue(wifi.success)
            mock_start.assert_called_with("ms-settings:network-wifi")


class TestPhase5UiIntegration(unittest.TestCase):
    """End-to-end UI tests for command intent, laptop automation, confirmation, and voice."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)
        cls.app.setApplicationName(APP_NAME)
        cls.app.setApplicationVersion(APP_VERSION)
        cls.app.setStyleSheet(get_app_stylesheet())

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="cap_ai_phase5_"))
        (self.temp_dir / "resume_final.pdf").write_bytes(b"%PDF-1.4")
        self._tts_say_patcher = patch.object(QTextToSpeech, "say", lambda *_args, **_kwargs: None)
        self._tts_stop_patcher = patch.object(QTextToSpeech, "stop", lambda *_args, **_kwargs: None)
        self._tts_say_patcher.start()
        self._tts_stop_patcher.start()

    def tearDown(self) -> None:
        self._tts_say_patcher.stop()
        self._tts_stop_patcher.stop()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _wait_all(self, win: MainWindow, timeout_ms: int = 6000) -> None:
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)

        def _check() -> None:
            cp = win.chat_panel
            if (
                cp._active_worker is None
                and cp._launch_worker is None
                and cp._automation_worker is None
                and not cp.voice_assistant.is_listening()
            ):
                loop.quit()

        poll = QTimer()
        poll.timeout.connect(_check)
        poll.start(20)
        timer.start(timeout_ms)
        loop.exec()
        poll.stop()
        self.app.processEvents()

    def test_info_panel_and_non_blocking_automation_with_optional_tts(self) -> None:
        win = MainWindow()
        win.show()
        self.app.processEvents()

        labels = [lbl.text() for lbl in win.info_panel.findChildren(QLabel)]
        self.assertIn("Laptop Automation: Active", labels)
        self.assertIn("Local Intent Engine", labels)

        spoken: list[str] = []
        win.chat_panel.voice_assistant.speak_response = lambda txt: (spoken.append(txt), True)[1]

        # Non-sensitive laptop automation via text
        win.chat_panel.input_edit.setText("Check disk space")
        win.chat_panel.send_btn.click()
        self._wait_all(win)

        last_msg = win.chat_panel.get_messages()[-1]["text"]
        self.assertIn("GB free", last_msg)
        self.assertEqual(len(spoken), 1)

        # Optional TTS muted via Speak Replies toggle
        win.chat_panel.speak_replies_checkbox.setChecked(False)
        win.chat_panel.input_edit.setText("Check battery status")
        win.chat_panel.send_btn.click()
        self._wait_all(win)
        self.assertEqual(len(spoken), 1)

        win.close()

    def test_sensitive_action_confirmation_and_voice_commands(self) -> None:
        win = MainWindow()
        win._default_approved_folders = []
        win.settings_page.add_project_folder(self.temp_dir)
        win.show()
        self.app.processEvents()

        # 1. Sensitive command ("Lock my screen") -> Cancel must NOT lock workstation
        win.chat_panel.input_edit.setText("Lock my screen")
        win.chat_panel.send_btn.click()
        self.app.processEvents()

        cancel_bubble = win.chat_panel.findChildren(MessageBubble)[-1]
        self.assertIsNotNone(cancel_bubble.confirm_btn)
        self.assertIsNotNone(cancel_bubble.cancel_btn)
        with patch("modules.laptop_automation.ctypes.windll.user32.LockWorkStation") as mock_lock:
            cancel_bubble.cancel_btn.click()
            self.app.processEvents()
            mock_lock.assert_not_called()
        self.assertIn("cancelled", cancel_bubble.confirm_status_label.text().lower())

        # 2. Voice-based sensitive laptop command -> Confirm executes LockWorkStation
        win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
            SpeechRecognitionResult(success=True, text="Lock my screen")
        )
        win.chat_panel.mic_btn.click()
        self._wait_all(win)

        confirm_bubble = win.chat_panel.findChildren(MessageBubble)[-1]
        self.assertIsNotNone(confirm_bubble.confirm_btn)
        with patch("modules.laptop_automation.ctypes.windll.user32.LockWorkStation", return_value=1) as mock_lock:
            confirm_bubble.confirm_btn.click()
            self._wait_all(win)
            mock_lock.assert_called_once()
        self.assertEqual(win.chat_panel.get_messages()[-1]["text"], "Laptop screen locked.")

        # 3. Voice-based natural-language file search ("Where is my resume?")
        win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
            SpeechRecognitionResult(success=True, text="Where is my resume?")
        )
        win.chat_panel.mic_btn.click()
        self._wait_all(win)

        results_bubble = win.chat_panel.findChildren(MessageBubble)[-1]
        self.assertIsNotNone(results_bubble.results_list)
        items = [results_bubble.results_list.item(i).text() for i in range(results_bubble.results_list.count())]
        self.assertTrue(any("resume_final.pdf" in item for item in items))
        win.close()

    def test_voice_app_auto_launches_immediately_while_text_nl_confirms(self) -> None:
        win = MainWindow()
        win.show()
        self.app.processEvents()

        spoken: list[str] = []
        win.chat_panel.voice_assistant.speak_response = lambda txt: (spoken.append(txt), True)[1]

        # 1. Voice "Open Chrome" -> launches immediately without Confirm/Cancel card
        win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
            SpeechRecognitionResult(success=True, text="Could you open Chrome please")
        )
        with patch("modules.app_launcher.resolve_approved_executable", return_value=Path(r"C:\Apps\chrome.exe")):
            with patch("modules.app_launcher.subprocess.Popen") as mock_popen:
                win.chat_panel.mic_btn.click()
                self._wait_all(win)
                mock_popen.assert_called_once()

        chrome_bubble = win.chat_panel.findChildren(MessageBubble)[-1]
        self.assertIsNone(chrome_bubble.confirm_btn)
        self.assertEqual(win.chat_panel.get_messages()[-1]["text"], "Chrome opened successfully.")
        self.assertIn("Chrome opened successfully.", spoken)

        # 2. Voice "Open Notepad" -> launches immediately without confirmation
        win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
            SpeechRecognitionResult(success=True, text="Open Notepad")
        )
        with patch("modules.app_launcher.resolve_approved_executable", return_value=Path(r"C:\Windows\System32\notepad.exe")):
            with patch("modules.app_launcher.subprocess.Popen") as mock_popen:
                win.chat_panel.mic_btn.click()
                self._wait_all(win)
                mock_popen.assert_called_once()

        self.assertEqual(win.chat_panel.get_messages()[-1]["text"], "Notepad opened successfully.")

        # 3. Voice failure ("Calculator" not installed) -> reports clear failure message
        win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
            SpeechRecognitionResult(success=True, text="Open Calculator")
        )
        with patch("modules.app_launcher.resolve_approved_executable", return_value=None):
            win.chat_panel.mic_btn.click()
            self._wait_all(win)

        self.assertEqual(
            win.chat_panel.get_messages()[-1]["text"],
            "Calculator could not be opened. Application may not be installed.",
        )

        # 4. Text NL command ("Could you bring up my web browser?") STILL asks confirmation
        win.chat_panel.input_edit.setText("Could you bring up my web browser?")
        win.chat_panel.send_btn.click()
        self.app.processEvents()
        text_confirm_bubble = win.chat_panel.findChildren(MessageBubble)[-1]
        self.assertIsNotNone(text_confirm_bubble.confirm_btn)

        # 5. Unapproved voice command ("Open PowerShell") is blocked
        win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
            SpeechRecognitionResult(success=True, text="Open PowerShell")
        )
        win.chat_panel.mic_btn.click()
        self._wait_all(win)
        self.assertEqual(win.chat_panel.get_messages()[-1]["text"], BLOCKED_COMMAND_REPLY)

        win.close()


if __name__ == "__main__":
    unittest.main()
