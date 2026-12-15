"""Entry point for CAP AI – Computer Assistance Platform (Phase 1)."""

import sys

from PySide6.QtWidgets import QApplication

from ui import APP_NAME, APP_VERSION, get_app_stylesheet
from ui.main_window import MainWindow


def main() -> int:
    """Initialize and run the CAP AI PySide6 desktop application."""
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setStyleSheet(get_app_stylesheet())

    window = MainWindow()
    window.showMaximized()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
