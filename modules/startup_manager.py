"""Windows per-user startup registration via HKCU Run (no admin privileges required)."""

from pathlib import Path
import sys

from modules.app_paths import get_resource_path

try:
    import winreg
except ImportError:
    winreg = None  # type: ignore[assignment]

RUN_REGISTRY_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_VALUE_NAME = "CAP AI"


def build_startup_command() -> str:
    """Build the command stored in HKCU\\...\\Run to launch CAP AI in background mode."""
    if getattr(sys, "frozen", False):
        exe_path = Path(sys.executable).resolve()
        return f'"{exe_path}" --background'

    python_exe = Path(sys.executable).resolve()
    pythonw = python_exe.with_name("pythonw.exe")
    runner = pythonw if pythonw.exists() else python_exe
    main_script = get_resource_path("main.py").resolve()
    return f'"{runner}" "{main_script}" --background'


def is_startup_enabled() -> bool:
    """Return True if CAP AI is registered under HKCU Run."""
    if sys.platform != "win32" or winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REGISTRY_SUBKEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, STARTUP_VALUE_NAME)
            return bool(str(value).strip())
    except OSError:
        return False


def set_startup_enabled(enabled: bool) -> tuple[bool, str]:
    """Enable or disable automatic per-user Windows startup in HKCU Run."""
    if sys.platform != "win32" or winreg is None:
        return False, "Windows startup registration is only supported on Windows."

    try:
        if enabled:
            cmd = build_startup_command()
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                RUN_REGISTRY_SUBKEY,
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                winreg.SetValueEx(key, STARTUP_VALUE_NAME, 0, winreg.REG_SZ, cmd)
            return True, "CAP AI will start minimized in the background when Windows starts."

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_REGISTRY_SUBKEY,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            try:
                winreg.DeleteValue(key, STARTUP_VALUE_NAME)
            except FileNotFoundError:
                pass
        return True, "Windows startup disabled for CAP AI."
    except OSError as exc:
        return False, f"Could not update Windows startup setting: {exc}"
