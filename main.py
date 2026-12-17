"""Entry point for CAP AI – Computer Assistance Platform."""

import argparse
import os
import sys

from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from ui import APP_NAME, APP_VERSION, get_app_stylesheet, get_app_window_icon
from ui.main_window import MainWindow

SINGLE_INSTANCE_SERVER_NAME = "CAP_AI_SINGLE_INSTANCE_V1"


def _ensure_std_streams() -> None:
    """Guard stdout/stderr in windowed PyInstaller builds where streams may be None."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _notify_existing_instance(background: bool) -> bool:
    """Return True if an existing CAP AI instance is already running."""
    socket = QLocalSocket()
    socket.connectToServer(SINGLE_INSTANCE_SERVER_NAME)
    if not socket.waitForConnected(250):
        return False

    if not background:
        socket.write(b"SHOW")
        socket.waitForBytesWritten(250)
    socket.disconnectFromServer()
    return True


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--background", "--minimized", action="store_true", dest="background")
    args, _unknown = parser.parse_known_args(argv[1:])
    return args


def main() -> int:
    """Initialize and run the CAP AI PySide6 desktop application."""
    _ensure_std_streams()
    args = _parse_args(sys.argv)

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setWindowIcon(get_app_window_icon())
    app.setStyleSheet(get_app_stylesheet())

    if _notify_existing_instance(args.background):
        return 0

    QLocalServer.removeServer(SINGLE_INSTANCE_SERVER_NAME)
    instance_server = QLocalServer(app)
    instance_server.listen(SINGLE_INSTANCE_SERVER_NAME)

    window = MainWindow(started_in_background=args.background)
    app.setQuitOnLastWindowClosed(False)

    def _on_new_connection() -> None:
        client = instance_server.nextPendingConnection()
        if client is None:
            return
        if client.waitForReadyRead(200):
            payload = bytes(client.readAll())
            if payload.startswith(b"SHOW"):
                window.show_from_tray()
        client.close()

    instance_server.newConnection.connect(_on_new_connection)
    app.aboutToQuit.connect(lambda: window.chat_panel.shutdown_worker(shutting_down=True))

    if args.background and window.tray_icon is not None and window.tray_icon.isVisible():
        window.hide()
    elif args.background:
        window.showMinimized()
    else:
        window.showMaximized()

    # Ensure app exits cleanly when MainWindow closes permanently
    window.destroyed.connect(app.quit)
    orig_close = window.closeEvent

    def _wrapped_close(event) -> None:
        orig_close(event)
        if event.isAccepted():
            instance_server.close()
            app.quit()

    window.closeEvent = _wrapped_close  # type: ignore[method-assign]

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
