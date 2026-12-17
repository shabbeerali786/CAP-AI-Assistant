"""Automated unit and UI integration tests for CAP AI (Phases 1–6)."""

from pathlib import Path
import os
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
    SHORT_UNCLEAR_INPUT_SPOKEN,
    SHORT_UNRECOGNIZED_SPOKEN,
    SHORT_UNSUPPORTED_SPOKEN,
    UNRECOGNIZED_COMMAND_REPLY,
    normalize_voice_command,
    recognize_command_intent,
)
from modules.file_search import is_path_approved, parse_search_query, search_files
from modules.laptop_automation import (
    APPROVED_AUTOMATION_ACTIONS,
    execute_automation_action,
    is_laptop_automation_available,
)
from modules.system_controls import (
    adjust_brightness_message,
    get_cpu_ram_message,
    is_brightness_available,
    is_radio_control_available,
    send_media_command,
    set_brightness_message,
    set_radio_state,
)
from modules.speech_recognition import (
    InputStreamConfig,
    SHORT_SPEECH_EMPTY_SPOKEN,
    SHORT_SPEECH_FAILURE_SPOKEN,
    SpeechRecognitionResult,
    SpeechRecognitionWorker,
    check_microphone_available,
    is_speech_recognition_available,
    prepare_pcm16_mono_for_vosk,
    resample_pcm16_mono,
    select_input_stream_config,
)
from modules.text_to_speech import TextToSpeechService
from modules.voice_assistant import VoiceAssistantController
from ui import APP_NAME, APP_VERSION, DEFAULT_REPLY, WELCOME_MESSAGE, get_app_stylesheet
from ui.chat_panel import MessageBubble
from ui.main_window import MainWindow

_TEST_APPDATA_TMP: Path | None = None
_ORIG_APPDATA: str | None = None


def setUpModule() -> None:
    global _TEST_APPDATA_TMP, _ORIG_APPDATA
    _ORIG_APPDATA = os.environ.get("APPDATA")
    _TEST_APPDATA_TMP = Path(tempfile.mkdtemp(prefix="cap_ai_appdata_"))
    os.environ["APPDATA"] = str(_TEST_APPDATA_TMP)


def _reset_test_appdata_settings() -> None:
    if _TEST_APPDATA_TMP is not None:
        (_TEST_APPDATA_TMP / "CAP AI" / "settings.json").unlink(missing_ok=True)


def tearDownModule() -> None:
    if _ORIG_APPDATA is None:
        os.environ.pop("APPDATA", None)
    else:
        os.environ["APPDATA"] = _ORIG_APPDATA
    if _TEST_APPDATA_TMP is not None:
        shutil.rmtree(_TEST_APPDATA_TMP, ignore_errors=True)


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
        _reset_test_appdata_settings()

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
        _reset_test_appdata_settings()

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
        _reset_test_appdata_settings()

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


class TestPhase6SystemControls(unittest.TestCase):
    """Unit tests for Phase 6 brightness, media, CPU/RAM, radio toggles, and screenshot intents."""

    def test_phase6_intent_recognition_and_confirmation_rules(self) -> None:
        # Direct execution intents (no confirmation)
        b_set = recognize_command_intent("Set brightness to 75%")
        self.assertEqual(b_set.automation_action_id, "brightness_set")
        self.assertEqual(b_set.action_param, 75)
        self.assertFalse(b_set.requires_confirmation)

        b_clamp = recognize_command_intent("Set brightness to 250%")
        self.assertEqual(b_clamp.action_param, 100)

        for phrase, expected_id in (
            ("Increase brightness", "brightness_up"),
            ("Decrease brightness", "brightness_down"),
            ("Check brightness", "brightness_get"),
            ("Play music", "media_play_pause"),
            ("Next track", "media_next"),
            ("Previous song", "media_previous"),
            ("Check CPU and RAM usage", "cpu_ram_status"),
        ):
            with self.subTest(phrase=phrase):
                intent = recognize_command_intent(phrase)
                self.assertEqual(intent.intent_type, "laptop_automation")
                self.assertEqual(intent.automation_action_id, expected_id)
                self.assertFalse(intent.requires_confirmation)

        # Mandatory confirmation intents (both text and voice)
        for phrase, expected_id in (
            ("Take a screenshot", "take_screenshot"),
            ("Turn on Wi-Fi", "wifi_enable"),
            ("Disable Wi-Fi", "wifi_disable"),
            ("Enable Bluetooth", "bluetooth_enable"),
            ("Turn off Bluetooth", "bluetooth_disable"),
        ):
            for src in ("text", "voice"):
                with self.subTest(phrase=phrase, src=src):
                    intent = recognize_command_intent(phrase, source=src)
                    self.assertEqual(intent.intent_type, "laptop_automation")
                    self.assertEqual(intent.automation_action_id, expected_id)
                    self.assertTrue(intent.requires_confirmation)

    def test_phase6_confirmation_guard_and_controls(self) -> None:
        self.assertTrue(is_brightness_available())
        self.assertTrue(is_radio_control_available())

        for sensitive_id in ("wifi_enable", "wifi_disable", "bluetooth_enable", "bluetooth_disable", "take_screenshot"):
            res = execute_automation_action(sensitive_id, confirmed=False)
            self.assertFalse(res.success)
            self.assertIn("confirmation", res.message.lower())

        # Unmocked CPU & RAM telemetry
        ok_cpu, cpu_msg = get_cpu_ram_message(sample_seconds=0.05)
        self.assertTrue(ok_cpu)
        self.assertIn("CPU usage:", cpu_msg)
        self.assertIn("RAM usage:", cpu_msg)

        # Brightness control mocked cleanly with clamping and error handling
        class _FakeSbc:
            def __init__(self):
                self.level = 50

            def get_brightness(self):
                return [self.level]

            def set_brightness(self, val):
                self.level = val

        fake_sbc = _FakeSbc()
        with patch("modules.system_controls._load_sbc", return_value=fake_sbc):
            ok_set, msg_set = set_brightness_message(140)
            self.assertTrue(ok_set)
            self.assertEqual(fake_sbc.level, 100)
            self.assertIn("100%", msg_set)

            ok_adj, msg_adj = adjust_brightness_message(-20)
            self.assertTrue(ok_adj)
            self.assertEqual(fake_sbc.level, 80)
            self.assertIn("80%", msg_adj)

        with patch("modules.system_controls._load_sbc", side_effect=RuntimeError("No monitor")):
            ok_err, msg_err = set_brightness_message(50)
            self.assertFalse(ok_err)
            self.assertIn("Could not change screen brightness", msg_err)

        # Media key dispatch
        with patch("modules.system_controls.ctypes.windll.user32.keybd_event") as mock_kb:
            ok_m, _ = send_media_command("next")
            self.assertTrue(ok_m)
            self.assertEqual(mock_kb.call_count, 2)

        # Radio control mocked cleanly using socket-free WinRT IAsyncOperation waiter
        from modules.system_controls import AsyncStatus, RadioAccessStatus, RadioKind, RadioState

        class _FakeWinRTOp:
            def __init__(self, result=None, status=AsyncStatus.COMPLETED, error_code=0):
                self._result = result
                self.status = status
                self.error_code = error_code
                self.cancelled = False
                self._completed = None

            @property
            def completed(self):
                return self._completed

            @completed.setter
            def completed(self, cb):
                self._completed = cb
                if cb is not None and self.status != AsyncStatus.STARTED:
                    cb(self, self.status)

            def cancel(self):
                self.cancelled = True

            def get_results(self):
                return self._result

        with patch(
            "modules.system_controls.Radio.request_access_async",
            return_value=_FakeWinRTOp(RadioAccessStatus.DENIED_BY_USER),
        ):
            ok_denied, msg_denied = set_radio_state("wifi", False)
            self.assertFalse(ok_denied)
            self.assertIn("permission", msg_denied.lower())

        set_calls: list = []

        class _FakeRadio:
            kind = RadioKind.WI_FI

            @staticmethod
            def set_state_async(state):
                set_calls.append(state)
                return _FakeWinRTOp(RadioAccessStatus.ALLOWED)

        with patch(
            "modules.system_controls.Radio.request_access_async",
            return_value=_FakeWinRTOp(RadioAccessStatus.ALLOWED),
        ):
            with patch(
                "modules.system_controls.Radio.get_radios_async",
                return_value=_FakeWinRTOp([_FakeRadio()]),
            ):
                ok_wifi, msg_wifi = set_radio_state("wifi", False)
                self.assertTrue(ok_wifi)
                self.assertEqual(msg_wifi, "Wi-Fi turned off successfully.")
                self.assertEqual(set_calls, [RadioState.OFF])

        hanging_op = _FakeWinRTOp(status=AsyncStatus.STARTED)
        with patch("modules.system_controls.Radio.request_access_async", return_value=hanging_op):
            ok_to, msg_to = set_radio_state("wifi", True, timeout_seconds=0.05)
            self.assertFalse(ok_to)
            self.assertIn("timed out", msg_to.lower())
            self.assertTrue(hanging_op.cancelled)

        err_op = _FakeWinRTOp(status=AsyncStatus.ERROR, error_code=-2147024891)
        with patch("modules.system_controls.Radio.request_access_async", return_value=err_op):
            ok_err, msg_err = set_radio_state("bluetooth", True)
            self.assertFalse(ok_err)
            self.assertIn("failed", msg_err.lower())


class TestPhase6UiIntegration(unittest.TestCase):
    """End-to-end UI tests for Phase 6 features and confirmation workflows."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)
        cls.app.setApplicationName(APP_NAME)
        cls.app.setApplicationVersion(APP_VERSION)
        cls.app.setStyleSheet(get_app_stylesheet())

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="cap_ai_phase6_"))
        self._tts_say_patcher = patch.object(QTextToSpeech, "say", lambda *_args, **_kwargs: None)
        self._tts_stop_patcher = patch.object(QTextToSpeech, "stop", lambda *_args, **_kwargs: None)
        self._tts_say_patcher.start()
        self._tts_stop_patcher.start()

    def tearDown(self) -> None:
        self._tts_say_patcher.stop()
        self._tts_stop_patcher.stop()
        shutil.rmtree(self.temp_dir, ignore_errors=True)
        _reset_test_appdata_settings()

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

    def test_direct_cpu_ram_brightness_and_media_controls(self) -> None:
        win = MainWindow()
        win.show()
        self.app.processEvents()

        labels = [lbl.text() for lbl in win.info_panel.findChildren(QLabel)]
        self.assertIn("Brightness Control", labels)
        self.assertIn("Radio Toggles", labels)
        self.assertIn("Media & Screenshot", labels)

        # 1. CPU & RAM direct telemetry (unmocked)
        win.chat_panel.input_edit.setText("Check CPU and RAM usage")
        win.chat_panel.send_btn.click()
        self._wait_all(win)
        cpu_reply = win.chat_panel.get_messages()[-1]["text"]
        self.assertIn("CPU usage:", cpu_reply)
        self.assertIn("RAM usage:", cpu_reply)

        # 2. Brightness direct execution via voice (no confirmation)
        win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
            SpeechRecognitionResult(success=True, text="Set brightness to 65%")
        )
        with patch("modules.laptop_automation.set_brightness_message", return_value=(True, "Screen brightness set to 65%.")):
            win.chat_panel.mic_btn.click()
            self._wait_all(win)
        self.assertEqual(win.chat_panel.get_messages()[-1]["text"], "Screen brightness set to 65%.")

        # 3. Media playback direct execution
        with patch("modules.laptop_automation.send_media_command", return_value=(True, "Skipped to next media track.")) as mock_media:
            win.chat_panel.input_edit.setText("Next track")
            win.chat_panel.send_btn.click()
            self._wait_all(win)
            mock_media.assert_called_with("next")
        self.assertEqual(win.chat_panel.get_messages()[-1]["text"], "Skipped to next media track.")

        win.close()

    def test_wifi_bluetooth_and_screenshot_require_confirmation(self) -> None:
        win = MainWindow()
        win.chat_panel._screenshot_dir = self.temp_dir
        win.show()
        self.app.processEvents()

        # 1. Wi-Fi disable -> Cancel must NOT toggle radio
        win.chat_panel.input_edit.setText("Turn off Wi-Fi")
        win.chat_panel.send_btn.click()
        self.app.processEvents()
        wifi_cancel = win.chat_panel.findChildren(MessageBubble)[-1]
        self.assertIsNotNone(wifi_cancel.confirm_btn)
        with patch("modules.laptop_automation.set_radio_state") as mock_radio:
            wifi_cancel.cancel_btn.click()
            self.app.processEvents()
            mock_radio.assert_not_called()

        # 2. Bluetooth enable via voice -> STILL requires confirmation -> Confirm runs it
        win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
            SpeechRecognitionResult(success=True, text="Turn on Bluetooth")
        )
        win.chat_panel.mic_btn.click()
        self._wait_all(win)
        bt_bubble = win.chat_panel.findChildren(MessageBubble)[-1]
        self.assertIsNotNone(bt_bubble.confirm_btn)
        with patch("modules.laptop_automation.set_radio_state", return_value=(True, "Bluetooth turned on successfully.")) as mock_radio:
            bt_bubble.confirm_btn.click()
            self._wait_all(win)
            mock_radio.assert_called_with("bluetooth", True)
        self.assertEqual(win.chat_panel.get_messages()[-1]["text"], "Bluetooth turned on successfully.")

        # 3. Screenshot capture -> Cancel saves nothing -> Confirm saves real PNG to approved dir
        win.chat_panel.input_edit.setText("Take a screenshot")
        win.chat_panel.send_btn.click()
        self.app.processEvents()
        shot_cancel = win.chat_panel.findChildren(MessageBubble)[-1]
        self.assertIsNotNone(shot_cancel.confirm_btn)
        shot_cancel.cancel_btn.click()
        self.app.processEvents()
        self.assertEqual(list(self.temp_dir.glob("*.png")), [])

        win.chat_panel.input_edit.setText("Take a screenshot")
        win.chat_panel.send_btn.click()
        self.app.processEvents()
        shot_confirm = win.chat_panel.findChildren(MessageBubble)[-1]
        shot_confirm.confirm_btn.click()
        self.app.processEvents()

        saved_pngs = list(self.temp_dir.glob("CAP_AI_Screenshot_*.png"))
        self.assertEqual(len(saved_pngs), 1)
        self.assertTrue(is_path_approved(saved_pngs[0], win.get_approved_folders()))
        shot_result_bubble = win.chat_panel.findChildren(MessageBubble)[-1]
        self.assertIsNotNone(shot_result_bubble.results_list)
        self.assertIn(saved_pngs[0].name, shot_result_bubble.results_list.item(0).text())

        win.close()


class TestPhase7StageAFoundation(unittest.TestCase):
    """Stage A tests: frozen paths, %APPDATA% settings persistence, icon, and model cache."""

    def test_resource_paths_source_and_frozen_mode(self) -> None:
        from modules.app_paths import get_resource_path
        from ui import get_app_window_icon

        ico_path = get_resource_path("assets/icons/cap_ai.ico")
        self.assertTrue(ico_path.exists())
        self.assertGreater(ico_path.stat().st_size, 1000)
        self.assertFalse(get_app_window_icon().isNull())

        with tempfile.TemporaryDirectory() as tmp_meipass:
            fake_asset = Path(tmp_meipass) / "assets" / "icons" / "cap_ai.ico"
            fake_asset.parent.mkdir(parents=True, exist_ok=True)
            fake_asset.write_bytes(b"ico")
            with patch.object(sys, "frozen", True, create=True):
                with patch.object(sys, "_MEIPASS", tmp_meipass, create=True):
                    resolved = get_resource_path("assets/icons/cap_ai.ico")
                    self.assertEqual(resolved, fake_asset)

    def test_settings_persistence_and_corrupt_fallback(self) -> None:
        from modules.app_paths import AppSettings, load_settings, save_settings

        with tempfile.TemporaryDirectory() as tmp_dir:
            cfg_path = Path(tmp_dir) / "CAP AI" / "settings.json"
            defaults = load_settings(cfg_path)
            self.assertFalse(defaults.wake_word_enabled)
            self.assertFalse(defaults.start_with_windows)

            custom = AppSettings(
                use_24h_clock=True,
                speak_replies=False,
                wake_word_enabled=True,
                start_with_windows=True,
                approved_folders=[r"D:\Projects"],
            )
            self.assertTrue(save_settings(custom, cfg_path))
            reloaded = load_settings(cfg_path)
            self.assertEqual(reloaded, custom)

            # Corrupt JSON falls back gracefully to defaults
            cfg_path.write_text("{corrupt json", encoding="utf-8")
            self.assertEqual(load_settings(cfg_path), AppSettings())

    def test_shared_vosk_model_cache_reuses_instance(self) -> None:
        from modules import speech_recognition as sr

        sr._CACHED_MODELS.clear()
        created: list[str] = []

        class _FakeVoskModel:
            def __init__(self, path: str):
                created.append(path)

        with patch.object(sr.vosk, "Model", _FakeVoskModel):
            m1 = sr.get_shared_vosk_model()
            m2 = sr.get_shared_vosk_model()
            self.assertIs(m1, m2)
            self.assertEqual(len(created), 1)
        sr._CACHED_MODELS.clear()


class _FakeWakeWorker(QObject):
    """Deterministic fake Stage 1 wake-word worker."""

    wake_listening_started = Signal()
    wake_word_detected = Signal()
    wake_error = Signal(str)

    def __init__(self):
        super().__init__()
        self._running = False
        self.stop_requested = False

    def isRunning(self) -> bool:
        return self._running

    def start(self) -> None:
        self._running = True
        self.wake_listening_started.emit()

    def request_stop(self) -> None:
        self.stop_requested = True
        self._running = False

    def wait(self, _ms: int = 0) -> bool:
        self._running = False
        return True

    def trigger_wake(self) -> None:
        self._running = False
        self.wake_word_detected.emit()


class TestPhase7StageBWakeWord(unittest.TestCase):
    """Stage B tests: exact 'Hey CAP' matching and two-stage single-mic state machine."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_exact_wake_phrase_only(self) -> None:
        from modules.wake_word import is_exact_wake_phrase, pcm_rms_int16

        self.assertTrue(is_exact_wake_phrase("hey cap"))
        self.assertTrue(is_exact_wake_phrase("  Hey   CAP "))
        self.assertFalse(is_exact_wake_phrase("open chrome"))
        self.assertFalse(is_exact_wake_phrase("hey cap open chrome"))
        self.assertFalse(is_exact_wake_phrase("hey cat"))
        self.assertFalse(is_exact_wake_phrase("[unk]"))
        self.assertFalse(is_exact_wake_phrase(""))

        low_conf = {"result": [{"word": "hey", "conf": 0.2}, {"word": "cap", "conf": 0.3}]}
        self.assertFalse(is_exact_wake_phrase("hey cap", low_conf))
        high_conf = {"result": [{"word": "hey", "conf": 0.92}, {"word": "cap", "conf": 0.88}]}
        self.assertTrue(is_exact_wake_phrase("hey cap", high_conf))

        self.assertEqual(pcm_rms_int16(b"\x00" * 100), 0.0)
        self.assertGreater(pcm_rms_int16(b"\xe8\x03" * 50), 900.0)

    def test_two_stage_state_machine_and_single_mic_ownership(self) -> None:
        from modules.voice_assistant import VoiceAssistantController

        wake_workers: list[_FakeWakeWorker] = []
        cmd_workers: list[_FakeSpeechWorker] = []

        def _make_wake():
            w = _FakeWakeWorker()
            wake_workers.append(w)
            return w

        def _make_cmd():
            # Verify wake worker stopped before command worker starts (single mic)
            self.assertFalse(any(w.isRunning() for w in wake_workers))
            c = _FakeSpeechWorker(SpeechRecognitionResult(success=True, text="Open Chrome"))
            cmd_workers.append(c)
            return c

        with patch.object(QTextToSpeech, "say", lambda *_a, **_k: None):
            with patch.object(QTextToSpeech, "stop", lambda *_a, **_k: None):
                ctrl = VoiceAssistantController(
                    worker_factory=_make_cmd,
                    wake_worker_factory=_make_wake,
                )

                activated = []
                transcripts = []
                ctrl.wake_word_activated.connect(lambda: activated.append(True))
                ctrl.transcript_ready.connect(transcripts.append)

                # Stage 1 starts
                ctrl.set_wake_word_enabled(True)
                self.app.processEvents()
                self.assertEqual(len(wake_workers), 1)
                self.assertTrue(ctrl.is_wake_listening())
                self.assertFalse(ctrl.is_listening())

                # Trigger exact "Hey CAP" -> transitions Stage 1 -> Stage 2 -> Stage 1
                wake_workers[0].trigger_wake()
                QTest.qWait(400)
                self.app.processEvents()

                self.assertEqual(len(activated), 1)
                self.assertEqual(transcripts, ["Open Chrome"])
                self.assertEqual(len(wake_workers), 2)
                self.assertTrue(ctrl.is_wake_listening())

                ctrl.shutdown()
                self.assertFalse(ctrl.is_wake_listening())
                self.assertFalse(ctrl.is_listening())


class TestPhase7StageCStartupAndTray(unittest.TestCase):
    """Stage C/D tests: Windows startup registry, persistent settings, tray, and background args."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)
        cls.app.setApplicationName(APP_NAME)
        cls.app.setApplicationVersion(APP_VERSION)
        cls.app.setStyleSheet(get_app_stylesheet())

    def test_startup_manager_registry_operations(self) -> None:
        from modules import startup_manager

        cmd = startup_manager.build_startup_command()
        self.assertIn("--background", cmd)

        store: dict[str, str] = {}

        class _FakeRegKey:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        def _fake_open(_hive, _subkey, _res, _sam):
            return _FakeRegKey()

        def _fake_set(_key, name, _res, _typ, value):
            store[name] = value

        def _fake_query(_key, name):
            if name not in store:
                raise FileNotFoundError(name)
            return (store[name], 1)

        def _fake_delete(_key, name):
            if name not in store:
                raise FileNotFoundError(name)
            del store[name]

        with patch.object(startup_manager.winreg, "OpenKey", _fake_open):
            with patch.object(startup_manager.winreg, "SetValueEx", _fake_set):
                with patch.object(startup_manager.winreg, "QueryValueEx", _fake_query):
                    with patch.object(startup_manager.winreg, "DeleteValue", _fake_delete):
                        self.assertFalse(startup_manager.is_startup_enabled())
                        ok_on, msg_on = startup_manager.set_startup_enabled(True)
                        self.assertTrue(ok_on)
                        self.assertIn("background", msg_on.lower())
                        self.assertTrue(startup_manager.is_startup_enabled())
                        self.assertIn("--background", store[startup_manager.STARTUP_VALUE_NAME])

                        ok_off, _ = startup_manager.set_startup_enabled(False)
                        self.assertTrue(ok_off)
                        self.assertFalse(startup_manager.is_startup_enabled())

    def test_main_window_persists_settings_and_tray_wake_cycle(self) -> None:
        import main as app_main

        args_bg = app_main._parse_args(["main.py", "--background"])
        self.assertTrue(args_bg.background)
        args_fg = app_main._parse_args(["main.py"])
        self.assertFalse(args_fg.background)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_path = tmp_path / "settings.json"
            proj_dir = tmp_path / "MyProject"
            proj_dir.mkdir()

            wake_workers: list[_FakeWakeWorker] = []
            with patch("ui.main_window.is_startup_enabled", return_value=False):
                with patch("ui.main_window.set_startup_enabled", return_value=(True, "Enabled")):
                    with patch.object(QTextToSpeech, "say", lambda *_a, **_k: None):
                        with patch.object(QTextToSpeech, "stop", lambda *_a, **_k: None):
                            win = MainWindow(settings_path=cfg_path, enable_tray=True)
                            win.chat_panel.voice_assistant._wake_worker_factory = lambda: (
                                wake_workers.append(_FakeWakeWorker()) or wake_workers[-1]
                            )
                            win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
                                SpeechRecognitionResult(success=True, text="Open Chrome")
                            )
                            win.show()
                            self.app.processEvents()

                            # Toggle settings and verify persistence
                            win.settings_page.clock_24h_checkbox.click()
                            win.chat_panel.speak_replies_checkbox.click()
                            win.settings_page.add_project_folder(proj_dir)
                            win.settings_page.wake_word_checkbox.click()
                            win.settings_page.startup_checkbox.click()
                            self.app.processEvents()

                            self.assertTrue(win.chat_panel.voice_assistant.is_wake_listening())
                            self.assertIn('Listening for "Hey CAP"', win.info_panel.wake_word_status.text())

                            # Trigger wake word -> launches Chrome via Phase 3 -> returns to wake listening
                            with patch("modules.app_launcher.resolve_approved_executable", return_value=Path(r"C:\Apps\chrome.exe")):
                                with patch("modules.app_launcher.subprocess.Popen") as mock_popen:
                                    wake_workers[0].trigger_wake()
                                    QTest.qWait(450)
                                    self.app.processEvents()
                                    mock_popen.assert_called_once()

                            self.assertEqual(
                                win.chat_panel.get_messages()[-1]["text"],
                                "Chrome opened successfully.",
                            )
                            self.assertTrue(win.chat_panel.voice_assistant.is_wake_listening())

                            # Closing window while wake-word is enabled hides to tray if tray visible
                            if win.tray_icon is not None and win.tray_icon.isVisible():
                                win.close()
                                self.app.processEvents()
                                self.assertFalse(win.isVisible())

                            win.exit_application()
                            self.app.processEvents()

                            # Reload settings into a second MainWindow instance without opening real mic
                            with patch("modules.wake_word.WakeWordWorker.start", lambda *_a, **_k: None):
                                win2 = MainWindow(settings_path=cfg_path, enable_tray=False)
                                self.assertTrue(win2.settings_page.clock_24h_checkbox.isChecked())
                                self.assertFalse(win2.chat_panel.speak_replies_checkbox.isChecked())
                                self.assertTrue(win2.settings_page.wake_word_checkbox.isChecked())
                                self.assertIn(proj_dir.resolve(), win2.get_approved_folders())
                                win2.exit_application()
                                self.app.processEvents()


class TestVoiceResponseBehavior(unittest.TestCase):
    """Tests separating detailed visual error chat messages from short TTS replies."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)
        cls.app.setApplicationName(APP_NAME)
        cls.app.setApplicationVersion(APP_VERSION)
        cls.app.setStyleSheet(get_app_stylesheet())

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="cap_ai_voice_reply_"))
        self.settings_path = self.temp_dir / "settings.json"
        self._tts_say_patcher = patch.object(QTextToSpeech, "say", lambda *_a, **_k: None)
        self._tts_stop_patcher = patch.object(QTextToSpeech, "stop", lambda *_a, **_k: None)
        self._tts_say_patcher.start()
        self._tts_stop_patcher.start()

    def tearDown(self) -> None:
        self._tts_say_patcher.stop()
        self._tts_stop_patcher.stop()
        shutil.rmtree(self.temp_dir, ignore_errors=True)
        _reset_test_appdata_settings()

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

    def test_unsupported_and_unrecognized_commands_speak_short_only(self) -> None:
        win = MainWindow(settings_path=self.settings_path, enable_tray=False)
        try:
            spoken: list[str] = []
            win.chat_panel.voice_assistant.speak_response = lambda txt: (spoken.append(txt), True)[1]

            # 1. Unsupported / blocked command -> full visual BLOCKED_COMMAND_REPLY, short spoken reply
            win.chat_panel.input_edit.setText("Open PowerShell")
            win.chat_panel.send_btn.click()
            self.app.processEvents()
            self.assertEqual(win.chat_panel.get_messages()[-1]["text"], BLOCKED_COMMAND_REPLY)
            self.assertEqual(spoken, [SHORT_UNSUPPORTED_SPOKEN])
            self.assertEqual(spoken[-1], "That command isn't supported yet.")

            # 2. Unrecognized command -> full visual UNRECOGNIZED_COMMAND_REPLY, short spoken reply
            spoken.clear()
            win.chat_panel.input_edit.setText("Explain quantum physics")
            win.chat_panel.send_btn.click()
            self.app.processEvents()
            self.assertEqual(win.chat_panel.get_messages()[-1]["text"], UNRECOGNIZED_COMMAND_REPLY)
            self.assertEqual(spoken, [SHORT_UNRECOGNIZED_SPOKEN])
            self.assertEqual(
                spoken[-1],
                "Sorry, I didn't understand that command. Please try again.",
            )
            self.assertNotIn("Try commands like", spoken[-1])
        finally:
            win.exit_application()
            self.app.processEvents()

    def test_unclear_input_and_speech_failures_speak_short_only(self) -> None:
        win = MainWindow(settings_path=self.settings_path, enable_tray=False)
        try:
            spoken: list[str] = []
            win.chat_panel.voice_assistant.speak_response = lambda txt: (spoken.append(txt), True)[1]

            # 1. Unclear filler speech recognized ("uh")
            win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
                SpeechRecognitionResult(success=True, text="uh")
            )
            win.chat_panel.mic_btn.click()
            self._wait_all(win)
            self.assertEqual(win.chat_panel.get_messages()[-1]["text"], UNRECOGNIZED_COMMAND_REPLY)
            self.assertEqual(spoken, [SHORT_UNCLEAR_INPUT_SPOKEN])
            self.assertEqual(spoken[-1], "Please repeat your command.")

            # 2. Speech recognition failure
            spoken.clear()
            detailed_err = "Could not recognize speech. Please speak clearly and try again."
            win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
                SpeechRecognitionResult(
                    success=False,
                    error_message=detailed_err,
                    spoken_error_message=SHORT_SPEECH_FAILURE_SPOKEN,
                )
            )
            win.chat_panel.mic_btn.click()
            self._wait_all(win)
            self.assertEqual(win.chat_panel.get_messages()[-1]["text"], detailed_err)
            self.assertEqual(spoken, [SHORT_SPEECH_FAILURE_SPOKEN])
            self.assertEqual(spoken[-1], "Sorry, I couldn't hear you. Please try again.")

            # 3. Stopped listening before speech detected
            spoken.clear()
            stopped_msg = "Listening stopped before any speech was detected."
            win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
                SpeechRecognitionResult(
                    success=False,
                    error_message=stopped_msg,
                    spoken_error_message=SHORT_SPEECH_EMPTY_SPOKEN,
                )
            )
            win.chat_panel.mic_btn.click()
            self._wait_all(win)
            self.assertEqual(win.chat_panel.get_messages()[-1]["text"], stopped_msg)
            self.assertEqual(spoken, [SHORT_SPEECH_EMPTY_SPOKEN])
            self.assertEqual(spoken[-1], "Please repeat your command.")
        finally:
            win.exit_application()
            self.app.processEvents()

    def test_lengthy_automation_error_visual_preserved_short_spoken(self) -> None:
        win = MainWindow(settings_path=self.settings_path, enable_tray=False)
        try:
            spoken: list[str] = []
            win.chat_panel.voice_assistant.speak_response = lambda txt: (spoken.append(txt), True)[1]

            long_err = (
                "Could not enable Wi-Fi adapter (Windows WinRT Radio permission error: "
                "access denied in restricted user session)."
            )
            win.chat_panel.input_edit.setText("Turn on Wi-Fi")
            win.chat_panel.send_btn.click()
            self.app.processEvents()

            bubble = win.chat_panel.findChildren(MessageBubble)[-1]
            self.assertIsNotNone(bubble.confirm_btn)
            spoken.clear()
            with patch("modules.laptop_automation.set_radio_state", return_value=(False, long_err)):
                bubble.confirm_btn.click()
                self._wait_all(win)

            self.assertEqual(win.chat_panel.get_messages()[-1]["text"], long_err)
            self.assertEqual(len(spoken), 1)
            self.assertLess(len(spoken[0]), 90)
            self.assertNotIn("Windows WinRT Radio permission error", spoken[0])
        finally:
            win.exit_application()
            self.app.processEvents()

    def test_successful_commands_and_speak_replies_toggle(self) -> None:
        win = MainWindow(settings_path=self.settings_path, enable_tray=False)
        try:
            spoken: list[str] = []
            win.chat_panel.voice_assistant.speak_response = lambda txt: (spoken.append(txt), True)[1]

            # 1. Successful CPU/RAM query speaks full response
            win.chat_panel.input_edit.setText("Check CPU and RAM usage")
            win.chat_panel.send_btn.click()
            self._wait_all(win)
            cpu_visual = win.chat_panel.get_messages()[-1]["text"]
            self.assertIn("CPU usage:", cpu_visual)
            self.assertEqual(spoken, [cpu_visual])

            # 2. Successful voice app launch speaks full success message
            spoken.clear()
            win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
                SpeechRecognitionResult(success=True, text="Open Chrome")
            )
            with patch("modules.app_launcher.resolve_approved_executable", return_value=Path(r"C:\Apps\chrome.exe")):
                with patch("modules.app_launcher.subprocess.Popen"):
                    win.chat_panel.mic_btn.click()
                    self._wait_all(win)
            self.assertEqual(win.chat_panel.get_messages()[-1]["text"], "Chrome opened successfully.")
            self.assertEqual(spoken, ["Chrome opened successfully."])

            # 3. With Speak Replies disabled, errors neither speak nor break visual replies
            spoken.clear()
            win.chat_panel.speak_replies_checkbox.setChecked(False)
            win.chat_panel.input_edit.setText("Open PowerShell")
            win.chat_panel.send_btn.click()
            self.app.processEvents()
            self.assertEqual(win.chat_panel.get_messages()[-1]["text"], BLOCKED_COMMAND_REPLY)
            self.assertEqual(spoken, [])
        finally:
            win.exit_application()
            self.app.processEvents()

    def test_two_stage_hey_cap_speech_failure_speaks_short_and_resumes_wake(self) -> None:
        wake_workers: list[_FakeWakeWorker] = []

        def _make_wake():
            w = _FakeWakeWorker()
            wake_workers.append(w)
            return w

        def _make_cmd():
            return _FakeSpeechWorker(
                SpeechRecognitionResult(
                    success=False,
                    error_message="Could not recognize speech. Please speak clearly and try again.",
                    spoken_error_message=SHORT_SPEECH_FAILURE_SPOKEN,
                )
            )

        spoken: list[str] = []
        ctrl = VoiceAssistantController(
            worker_factory=_make_cmd,
            wake_worker_factory=_make_wake,
        )
        ctrl.tts._available = True

        def _fake_say(txt: str) -> None:
            spoken.append(txt)
            ctrl.tts._on_state_changed(QTextToSpeech.State.Speaking)

        with patch.object(ctrl.tts._tts, "say", side_effect=_fake_say):
            with patch.object(ctrl.tts._tts, "stop", lambda *_a, **_k: None):
                errors_with_speech: list[tuple[str, str]] = []

                def _handle_err(visual_msg: str, spoken_msg: str) -> None:
                    errors_with_speech.append((visual_msg, spoken_msg))
                    if spoken_msg:
                        ctrl.speak_response(spoken_msg)

                ctrl.voice_error_with_speech.connect(_handle_err)
                ctrl.set_wake_word_enabled(True)
                self.app.processEvents()
                self.assertEqual(len(wake_workers), 1)

                # Trigger "Hey CAP" -> Stage 2 fails to hear command -> speaks short reply
                wake_workers[0].trigger_wake()
                QTest.qWait(400)
                self.app.processEvents()

                self.assertEqual(len(errors_with_speech), 1)
                self.assertEqual(
                    errors_with_speech[0][0],
                    "Could not recognize speech. Please speak clearly and try again.",
                )
                self.assertEqual(spoken, ["Sorry, I couldn't hear you. Please try again."])
                # While TTS is still speaking, wake-word mode has not overlapped
                self.assertEqual(len(wake_workers), 1)

                # TTS finishes -> controller returns to Stage 1 "Hey CAP" listening
                ctrl.tts._on_state_changed(QTextToSpeech.State.Ready)
                QTest.qWait(500)
                self.app.processEvents()

                self.assertEqual(len(wake_workers), 2)
                self.assertTrue(ctrl.is_wake_listening())
                ctrl.shutdown()


class TestVoiceRecognitionAccuracyAndNormalization(unittest.TestCase):
    """Tests for Vosk confidence gating, N-best alternatives, and safe command normalization."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)
        cls.app.setApplicationName(APP_NAME)
        cls.app.setApplicationVersion(APP_VERSION)
        cls.app.setStyleSheet(get_app_stylesheet())

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="cap_ai_voice_acc_"))
        self.settings_path = self.temp_dir / "settings.json"
        self._tts_say_patcher = patch.object(QTextToSpeech, "say", lambda *_a, **_k: None)
        self._tts_stop_patcher = patch.object(QTextToSpeech, "stop", lambda *_a, **_k: None)
        self._tts_say_patcher.start()
        self._tts_stop_patcher.start()

    def tearDown(self) -> None:
        self._tts_say_patcher.stop()
        self._tts_stop_patcher.stop()
        shutil.rmtree(self.temp_dir, ignore_errors=True)
        _reset_test_appdata_settings()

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

    def test_open_ground_normalized_only_when_context_and_confidence_support_it(self) -> None:
        # 1. Valid voice context + strong confidence -> "open ground" becomes "open Chrome"
        ok_intent = recognize_command_intent(
            "open ground",
            source="voice",
            confidence=0.78,
            word_confidences=(("open", 0.96), ("ground", 0.60)),
        )
        self.assertEqual(ok_intent.intent_type, "app_launch")
        self.assertEqual(ok_intent.app_id, "chrome")
        self.assertTrue(ok_intent.was_normalized)
        self.assertEqual(ok_intent.raw_transcript, "open ground")
        self.assertEqual(ok_intent.normalized_transcript, "open Chrome")

        # 2. Text source NEVER rewrites "open ground"
        typed_intent = recognize_command_intent("open ground", source="text")
        self.assertEqual(typed_intent.intent_type, "unrecognized")
        self.assertFalse(typed_intent.was_normalized)

        # 3. Non-launch context ("Find my ground report") MUST remain a file search
        search_intent = recognize_command_intent(
            "Find my ground report",
            source="voice",
            confidence=0.90,
        )
        self.assertEqual(search_intent.intent_type, "file_search")
        self.assertFalse(search_intent.was_normalized)

        # 4. Bare word without command verb MUST NOT execute anything
        bare_intent = recognize_command_intent("ground", source="voice", confidence=0.88)
        self.assertEqual(bare_intent.intent_type, "unrecognized")

        # 5. Low overall confidence rejects normalization and asks to repeat
        low_conf_intent = recognize_command_intent(
            "open ground",
            source="voice",
            confidence=0.35,
            word_confidences=(("open", 0.40), ("ground", 0.30)),
        )
        self.assertEqual(low_conf_intent.intent_type, "unrecognized")
        self.assertEqual(low_conf_intent.spoken_reply, SHORT_UNCLEAR_INPUT_SPOKEN)
        self.assertEqual(low_conf_intent.raw_transcript, "open ground")

        # 6. Weak anchor verb confidence prevents false launch even if avg >= 0.55
        weak_anchor = recognize_command_intent(
            "open ground",
            source="voice",
            confidence=0.62,
            word_confidences=(("open", 0.42), ("ground", 0.82)),
        )
        self.assertEqual(weak_anchor.intent_type, "unrecognized")
        self.assertEqual(weak_anchor.spoken_reply, SHORT_UNCLEAR_INPUT_SPOKEN)

    def test_nbest_alternative_rescue_ambiguity_and_sensitive_guard(self) -> None:
        # 1. Single unambiguous N-best alternative rescues "open crow" -> "open chrome"
        rescued = recognize_command_intent(
            "open crow",
            source="voice",
            confidence=0.78,
            alternatives=("open crow", "open chrome", "open crowe"),
        )
        self.assertEqual(rescued.intent_type, "app_launch")
        self.assertEqual(rescued.app_id, "chrome")
        self.assertTrue(rescued.was_normalized)
        self.assertEqual(rescued.raw_transcript, "open crow")
        self.assertEqual(rescued.normalized_transcript, "open chrome")

        # 2. Competing distinct commands in alternatives -> ambiguous -> asks user to repeat
        ambiguous = recognize_command_intent(
            "open crow",
            source="voice",
            confidence=0.78,
            alternatives=("open crow", "open chrome", "open code"),
        )
        self.assertEqual(ambiguous.intent_type, "unrecognized")
        self.assertTrue(ambiguous.is_ambiguous)
        self.assertEqual(ambiguous.spoken_reply, SHORT_UNCLEAR_INPUT_SPOKEN)

        # 3. Phonetic Wi-Fi confusion rescues safely AND keeps confirmation mandatory
        wifi_norm = normalize_voice_command("turn on why fi", confidence=0.86)
        self.assertTrue(wifi_norm.correction_applied)
        self.assertEqual(wifi_norm.normalized_text, "turn on wifi")
        wifi_intent = recognize_command_intent("turn on why fi", source="voice", confidence=0.86)
        self.assertEqual(wifi_intent.intent_type, "laptop_automation")
        self.assertEqual(wifi_intent.automation_action_id, "wifi_enable")
        self.assertTrue(wifi_intent.requires_confirmation)

        # 4. Blocked command stays blocked even if N-best contains an allowed app
        blocked = recognize_command_intent(
            "Open PowerShell",
            source="voice",
            confidence=0.90,
            alternatives=("Open PowerShell", "Open Chrome"),
        )
        self.assertEqual(blocked.intent_type, "blocked")

    def test_speech_worker_word_confidence_alternatives_and_resampling(self) -> None:
        import json as _json

        # 1. Verify mono int16 resampler handles 48 kHz -> 16 kHz cleanly
        pcm_48k = b"\x00\x01" * 480
        pcm_16k = resample_pcm16_mono(pcm_48k, 48000, 16000)
        self.assertEqual(len(pcm_16k), len(pcm_48k) // 3)
        self.assertEqual(resample_pcm16_mono(pcm_48k, 16000, 16000), pcm_48k)

        class _FakeStream:
            def __init__(self, *, callback, **_kw):
                self._cb = callback

            def __enter__(self):
                self._cb(b"\x10\x00" * 2000, 2000, None, None)
                return self

            def __exit__(self, *_a):
                return False

        class _FakeRecognizer:
            def __init__(self, _model, _rate):
                self.is_alt = False
                self._calls = 0

            def SetWords(self, _flag):
                pass

            def SetMaxAlternatives(self, _n):
                self.is_alt = True

            def AcceptWaveform(self, _chunk):
                self._calls += 1
                return True

            def PartialResult(self):
                return _json.dumps({"partial": ""})

            def Result(self):
                if self.is_alt:
                    return _json.dumps({
                        "alternatives": [
                            {"confidence": 196.6, "text": "open crow"},
                            {"confidence": 195.6, "text": "open chrome"},
                        ]
                    })
                return _json.dumps({
                    "text": "open crow",
                    "result": [
                        {"word": "open", "conf": 1.0, "start": 0.0, "end": 0.3},
                        {"word": "crow", "conf": 0.56, "start": 0.3, "end": 0.7},
                    ],
                })

            def FinalResult(self):
                return _json.dumps({"alternatives": []} if self.is_alt else {"text": ""})

        mock_cfg = InputStreamConfig(None, "Mock", "Mock Mic", 16000, 1)
        with patch("modules.speech_recognition.check_microphone_available", return_value=(True, "Mock Mic")):
            with patch("modules.speech_recognition.select_input_stream_config", return_value=mock_cfg):
                with patch("modules.speech_recognition.get_shared_vosk_model", return_value=object()):
                    with patch("modules.speech_recognition.sd.RawInputStream", _FakeStream):
                        with patch("modules.speech_recognition.vosk.KaldiRecognizer", _FakeRecognizer):
                            with patch.object(Path, "exists", return_value=True):
                                with patch.object(Path, "is_dir", return_value=True):
                                    worker = SpeechRecognitionWorker(model_dir=self.temp_dir)
                                    results: list[SpeechRecognitionResult] = []
                                    worker.recognition_finished.connect(results.append)
                                    worker.run()

        self.assertEqual(len(results), 1)
        res = results[0]
        self.assertTrue(res.success)
        self.assertEqual(res.raw_text, "open crow")
        self.assertAlmostEqual(res.confidence or 0.0, 0.78, places=2)
        self.assertIn("open chrome", res.alternatives)

        # Low-confidence speech worker output rejects cleanly instead of executing noise
        class _LowConfRecognizer(_FakeRecognizer):
            def Result(self):
                if self.is_alt:
                    return _json.dumps({"alternatives": [{"confidence": 12.0, "text": "open ground"}]})
                return _json.dumps({
                    "text": "open ground",
                    "result": [
                        {"word": "open", "conf": 0.28, "start": 0.0, "end": 0.3},
                        {"word": "ground", "conf": 0.32, "start": 0.3, "end": 0.7},
                    ],
                })

        with patch("modules.speech_recognition.check_microphone_available", return_value=(True, "Mock Mic")):
            with patch("modules.speech_recognition.select_input_stream_config", return_value=mock_cfg):
                with patch("modules.speech_recognition.get_shared_vosk_model", return_value=object()):
                    with patch("modules.speech_recognition.sd.RawInputStream", _FakeStream):
                        with patch("modules.speech_recognition.vosk.KaldiRecognizer", _LowConfRecognizer):
                            with patch.object(Path, "exists", return_value=True):
                                with patch.object(Path, "is_dir", return_value=True):
                                    worker2 = SpeechRecognitionWorker(model_dir=self.temp_dir)
                                    results2: list[SpeechRecognitionResult] = []
                                    worker2.recognition_finished.connect(results2.append)
                                    worker2.run()

        self.assertEqual(len(results2), 1)
        self.assertFalse(results2[0].success)
        self.assertEqual(results2[0].spoken_error_message, SHORT_SPEECH_EMPTY_SPOKEN)
        self.assertEqual(results2[0].raw_text, "open ground")

    def test_ui_voice_normalization_preserves_raw_transcript_and_blocks_low_conf(self) -> None:
        win = MainWindow(settings_path=self.settings_path, enable_tray=False)
        try:
            spoken: list[str] = []
            win.chat_panel.voice_assistant.speak_response = lambda txt: (spoken.append(txt), True)[1]

            # 1. Voice "open ground" with good confidence launches Chrome & preserves raw_text for debug
            win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
                SpeechRecognitionResult(
                    success=True,
                    text="open ground",
                    raw_text="open ground",
                    confidence=0.80,
                    word_confidences=(("open", 0.98), ("ground", 0.62)),
                )
            )
            with patch("modules.app_launcher.resolve_approved_executable", return_value=Path(r"C:\Apps\chrome.exe")):
                with patch("modules.app_launcher.subprocess.Popen") as mock_popen:
                    win.chat_panel.mic_btn.click()
                    self._wait_all(win)
                    mock_popen.assert_called_once()

            self.assertEqual(win.chat_panel.get_messages()[-1]["text"], "Chrome opened successfully.")
            self.assertIsNotNone(win.chat_panel.last_voice_debug)
            self.assertEqual(win.chat_panel.last_voice_debug["raw_transcript"], "open ground")
            self.assertEqual(win.chat_panel.last_voice_debug["normalized_transcript"], "open Chrome")
            self.assertTrue(win.chat_panel.last_voice_debug["was_normalized"])

            # 2. Ambiguous alternatives ask user to repeat without launching anything
            spoken.clear()
            win.chat_panel.voice_assistant._worker_factory = lambda: _FakeSpeechWorker(
                SpeechRecognitionResult(
                    success=True,
                    text="open crow",
                    raw_text="open crow",
                    confidence=0.76,
                    alternatives=("open crow", "open chrome", "open code"),
                )
            )
            with patch("modules.app_launcher.subprocess.Popen") as mock_popen:
                win.chat_panel.mic_btn.click()
                self._wait_all(win)
                mock_popen.assert_not_called()

            self.assertEqual(spoken, [SHORT_UNCLEAR_INPUT_SPOKEN])
            self.assertTrue(win.chat_panel.last_voice_debug["is_ambiguous"])
        finally:
            win.exit_application()
            self.app.processEvents()


class TestComprehensiveVoicePipelineAndCoverage(unittest.TestCase):
    """Comprehensive tests for audio DSP, WASAPI selection, grammar safety, and full command coverage."""

    def test_audio_dsp_stereo_decimation_dc_and_quiet_gain(self) -> None:
        from array import array

        # 1. Stereo 48 kHz with DC bias (+400) and quiet speech signal (+-600) -> 16 kHz mono conditioned
        # Frame pattern at 48 kHz: [L, R] = [1000, 1000], [-200, -200] alternating every 3 frames
        frames = []
        for idx in range(60):
            val = 1000 if (idx // 3) % 2 == 0 else -200
            frames.extend((val, val))
        raw_stereo_48k = array("h", frames).tobytes()

        mono_16k, peak, clipped = prepare_pcm16_mono_for_vosk(
            raw_stereo_48k, src_rate=48000, src_channels=2, dst_rate=16000
        )
        self.assertEqual(len(mono_16k), 20 * 2)  # 60 stereo frames / 3 = 20 mono samples
        self.assertFalse(clipped)
        # Quiet signal (600 amplitude after DC removal) is safely boosted without clipping
        self.assertGreater(peak, 600)
        self.assertLess(peak, 32700)

        # 2. High-amplitude audio does not clip or get over-amplified
        loud_mono = array("h", [12000, -12000] * 100).tobytes()
        out_loud, peak_loud, clipped_loud = prepare_pcm16_mono_for_vosk(
            loud_mono, src_rate=16000, src_channels=1, dst_rate=16000
        )
        self.assertEqual(peak_loud, 12000)
        self.assertFalse(clipped_loud)
        self.assertEqual(len(out_loud), len(loud_mono))

    def test_wasapi_preferred_and_fallback_stream_config(self) -> None:
        fake_hostapis = [
            {"name": "MME", "default_input_device": 0},
            {"name": "Windows WASAPI", "default_input_device": 1},
        ]
        fake_devices = [
            {"name": "MME Mic", "max_input_channels": 2, "default_samplerate": 44100.0},
            {"name": "WASAPI Mic Array", "max_input_channels": 2, "default_samplerate": 48000.0},
        ]
        with patch("modules.speech_recognition.sd.query_hostapis", return_value=fake_hostapis):
            with patch("modules.speech_recognition.sd.query_devices", return_value=fake_devices):
                with patch("modules.speech_recognition.sd.check_input_settings", return_value=None):
                    cfg = select_input_stream_config(16000)
        self.assertEqual(cfg.device, 1)
        self.assertIn("WASAPI", cfg.hostapi_name)
        self.assertEqual(cfg.samplerate, 48000)
        self.assertEqual(cfg.channels, 2)

    def test_dynamic_phonetic_vocab_across_all_supported_command_families(self) -> None:
        # App launches (including "open not bad" -> notepad, NOT hardcoded chrome-only)
        app_cases = [
            ("open not bad", "chrome", False),  # just sanity check next assert
        ]
        del app_cases
        self.assertEqual(
            recognize_command_intent("open not bad", source="voice", confidence=0.80, word_confidences=(("open", 0.96), ("not", 0.70), ("bad", 0.74))).app_id,
            "notepad",
        )
        self.assertEqual(
            recognize_command_intent("open ground", source="voice", confidence=0.80, word_confidences=(("open", 0.96), ("ground", 0.64))).app_id,
            "chrome",
        )
        self.assertEqual(
            recognize_command_intent("open v s code", source="voice", confidence=0.85).app_id,
            "vscode",
        )
        self.assertEqual(
            recognize_command_intent("open window settings", source="voice", confidence=0.90).app_id,
            "settings",
        )
        self.assertEqual(
            recognize_command_intent("open calculator", source="voice", confidence=0.95).app_id,
            "calculator",
        )
        self.assertEqual(
            recognize_command_intent("open file explorer", source="voice", confidence=0.95).app_id,
            "explorer",
        )
        self.assertEqual(
            recognize_command_intent("open downloads", source="voice", confidence=0.95).app_id,
            "downloads",
        )

        # File search & spoken brightness numbers
        java_search = recognize_command_intent("find my job or files", source="voice", confidence=0.82)
        self.assertEqual(java_search.intent_type, "file_search")
        self.assertIn("java", (java_search.search_query_text or "").lower())

        bright_word = recognize_command_intent("set brightness to fifty percent", source="voice", confidence=0.90)
        self.assertEqual(bright_word.intent_type, "laptop_automation")
        self.assertEqual(bright_word.automation_action_id, "brightness_set")
        self.assertEqual(bright_word.action_param, 50)

        # Telemetry, media, volume, radio, screenshot, lock, sleep
        direct_auto = [
            ("check battery status", "battery_status", False),
            ("check disk space", "storage_status", False),
            ("check see p u usage", "cpu_ram_status", False),
            ("increase brightness", "brightness_up", False),
            ("decrease brightness", "brightness_down", False),
            ("volume up", "volume_up", False),
            ("volume down", "volume_down", False),
            ("mute audio", "volume_mute", False),
            ("play music", "media_play_pause", False),
            ("next track", "media_next", False),
            ("previous track", "media_previous", False),
            ("take screenshot", "take_screenshot", True),
            ("turn on why fi", "wifi_enable", True),
            ("turn off blue tooth", "bluetooth_disable", True),
            ("lock my screen", "lock_screen", True),
            ("sleep laptop", "sleep_laptop", True),
        ]
        for phrase, expected_id, expected_confirm in direct_auto:
            res = recognize_command_intent(phrase, source="voice", confidence=0.88)
            self.assertEqual(res.intent_type, "laptop_automation", msg=phrase)
            self.assertEqual(res.automation_action_id, expected_id, msg=phrase)
            self.assertEqual(res.requires_confirmation, expected_confirm, msg=phrase)

    def test_grammar_rescue_vs_false_positive_and_polarity_guards(self) -> None:
        # 1. Noisy "open know pet" + strong grammar "open notepad" -> safely launches notepad
        rescued = recognize_command_intent(
            "open know pet",
            source="voice",
            confidence=0.47,
            word_confidences=(("open", 0.72), ("know", 0.36), ("pet", 0.33)),
            grammar_text="open notepad",
            grammar_confidence=1.0,
            grammar_min_confidence=1.0,
        )
        self.assertEqual(rescued.intent_type, "app_launch")
        self.assertEqual(rescued.app_id, "notepad")
        self.assertEqual(rescued.raw_transcript, "open know pet")
        self.assertTrue(rescued.was_normalized)

        # 2. High-confidence unrelated speech "not bad at all" with spurious grammar MUST reject
        unrelated = recognize_command_intent(
            "not bad at all",
            source="voice",
            confidence=1.0,
            word_confidences=(("not", 1.0), ("bad", 1.0), ("at", 1.0), ("all", 1.0)),
            grammar_text="notepad off",
            grammar_confidence=0.69,
            grammar_min_confidence=0.62,
        )
        self.assertEqual(unrelated.intent_type, "unrecognized")

        # 3. Conversational sentence with [unk] grammar rejects cleanly
        quantum = recognize_command_intent(
            "explain quantum physics",
            source="voice",
            confidence=0.95,
            word_confidences=(("explain", 0.87), ("quantum", 1.0), ("physics", 1.0)),
            grammar_text="[unk]",
            grammar_confidence=1.0,
            grammar_min_confidence=1.0,
        )
        self.assertEqual(quantum.intent_type, "unrecognized")

        # 4. Polarity conflict: "turn on ..." MUST NEVER accept "turn off ..." grammar/alt
        polarity_guard = recognize_command_intent(
            "turn on foo",
            source="voice",
            confidence=0.80,
            alternatives=("turn off wifi",),
            grammar_text="turn off wifi",
            grammar_confidence=1.0,
            grammar_min_confidence=1.0,
        )
        self.assertEqual(polarity_guard.intent_type, "unrecognized")

        # 5. Blocked two-word "open power shell" stays blocked regardless of grammar/alternatives
        blocked_ps = recognize_command_intent(
            "open power shell",
            source="voice",
            confidence=0.90,
            grammar_text="open notepad",
            grammar_confidence=0.95,
            grammar_min_confidence=0.90,
        )
        self.assertEqual(blocked_ps.intent_type, "blocked")

    def test_wake_worker_preroll_flushes_on_speech_onset(self) -> None:
        import json as _json
        from array import array
        from modules.wake_word import WakeWordWorker

        received_chunks: list[bytes] = []

        class _FakeWakeStream:
            def __init__(self, *, callback, **_kw):
                self._cb = callback

            def __enter__(self):
                # 1 quiet pre-roll chunk (RMS ~40 < 160), then 1 speech chunk (RMS ~1200)
                self._cb(array("h", [40, -40] * 1000).tobytes(), 2000, None, None)
                self._cb(array("h", [1200, -1200] * 1000).tobytes(), 2000, None, None)
                return self

            def __exit__(self, *_a):
                return False

        class _FakeWakeRec:
            def __init__(self, _m, _r, _g=None):
                self.n = 0

            def SetWords(self, _f):
                pass

            def AcceptWaveform(self, chunk):
                received_chunks.append(chunk)
                self.n += 1
                return self.n >= 2

            def PartialResult(self):
                return _json.dumps({"partial": ""})

            def Result(self):
                return _json.dumps({"text": "hey cap", "result": [{"word": "hey", "conf": 0.9}, {"word": "cap", "conf": 0.9}]})

            def Reset(self):
                pass

        mock_cfg = InputStreamConfig(None, "Mock", "Mock Mic", 16000, 1)
        with tempfile.TemporaryDirectory(prefix="cap_ai_wake_preroll_") as tmp_dir:
            with patch("modules.wake_word.check_microphone_available", return_value=(True, "Mock Mic")):
                with patch("modules.wake_word.select_input_stream_config", return_value=mock_cfg):
                    with patch("modules.wake_word.get_shared_vosk_model", return_value=object()):
                        with patch("modules.wake_word.sd.RawInputStream", _FakeWakeStream):
                            with patch("modules.wake_word.vosk.KaldiRecognizer", _FakeWakeRec):
                                with patch.object(Path, "exists", return_value=True):
                                    with patch.object(Path, "is_dir", return_value=True):
                                        w = WakeWordWorker(model_dir=Path(tmp_dir))
                                        waked = []
                                        w.wake_word_detected.connect(lambda: waked.append(True))
                                        w.run()

        self.assertEqual(waked, [True])
        # Quiet onset pre-roll chunk WAS flushed before speech chunk (total >= 2 chunks fed)
        self.assertGreaterEqual(len(received_chunks), 2)


if __name__ == "__main__":
    unittest.main()
