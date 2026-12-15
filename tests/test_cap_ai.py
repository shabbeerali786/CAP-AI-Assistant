"""Automated unit and UI integration tests for CAP AI (Phases 1, 2, and 3)."""

from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from modules.app_launcher import (
    APPROVED_APPS,
    is_launcher_available,
    launch_application,
    parse_launch_command,
    resolve_approved_executable,
)
from modules.file_search import parse_search_query, search_files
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
        self.win = MainWindow()
        self.win._default_approved_folders = []
        self.win.settings_page.add_project_folder(self.temp_dir)
        self.win.show()
        self.app.processEvents()

    def tearDown(self) -> None:
        self.win.close()
        self.app.processEvents()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _wait_for_workers(self, timeout_ms: int = 6000) -> None:
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)

        def _check() -> None:
            if self.win.chat_panel._active_worker is None and self.win.chat_panel._launch_worker is None:
                loop.quit()

        poll = QTimer()
        poll.timeout.connect(_check)
        poll.start(20)
        timer.start(timeout_ms)
        loop.exec()
        poll.stop()
        self.assertIsNone(self.win.chat_panel._active_worker)
        self.assertIsNone(self.win.chat_panel._launch_worker)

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
        # Unrecognized command -> Phase 1 normal chat reply
        self.win.chat_panel.input_edit.setText("Open PowerShell")
        self.win.chat_panel.send_btn.click()
        self.app.processEvents()
        self.assertEqual(self.win.chat_panel.get_messages()[-1]["text"], DEFAULT_REPLY)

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


if __name__ == "__main__":
    unittest.main()
