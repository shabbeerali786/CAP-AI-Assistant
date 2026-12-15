"""Safe allowlisted Windows application launcher for CAP AI Phase 3."""

from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Callable

from PySide6.QtCore import QThread, Signal

try:
    import winreg
except ImportError:  # Non-Windows fallback for static/import safety
    winreg = None  # type: ignore[assignment]


@dataclass(frozen=True)
class ApprovedAppSpec:
    """Definition of a single allowlisted application or folder target."""

    app_id: str
    display_name: str
    aliases: tuple[str, ...]
    exe_names: tuple[str, ...] = ()
    uri_target: str | None = None
    is_downloads_folder: bool = False


@dataclass(frozen=True)
class LaunchResult:
    """Structured outcome returned after attempting to launch an approved app."""

    app_id: str
    display_name: str
    success: bool
    message: str


# Explicit allowlist containing ONLY the 7 approved Phase 3 targets.
APPROVED_APPS: dict[str, ApprovedAppSpec] = {
    "chrome": ApprovedAppSpec(
        app_id="chrome",
        display_name="Chrome",
        aliases=("google chrome", "chrome", "chrome browser"),
        exe_names=("chrome.exe",),
    ),
    "vscode": ApprovedAppSpec(
        app_id="vscode",
        display_name="VS Code",
        aliases=("visual studio code", "vs code", "vscode", "code"),
        exe_names=("Code.exe",),
    ),
    "notepad": ApprovedAppSpec(
        app_id="notepad",
        display_name="Notepad",
        aliases=("notepad",),
        exe_names=("notepad.exe",),
    ),
    "calculator": ApprovedAppSpec(
        app_id="calculator",
        display_name="Calculator",
        aliases=("calculator", "calc"),
        exe_names=("calc.exe",),
    ),
    "explorer": ApprovedAppSpec(
        app_id="explorer",
        display_name="File Explorer",
        aliases=("file explorer", "windows explorer", "explorer"),
        exe_names=("explorer.exe",),
    ),
    "settings": ApprovedAppSpec(
        app_id="settings",
        display_name="Windows Settings",
        aliases=("windows settings", "system settings", "settings"),
        uri_target="ms-settings:",
    ),
    "downloads": ApprovedAppSpec(
        app_id="downloads",
        display_name="Downloads folder",
        aliases=("downloads folder", "download folder", "downloads"),
        is_downloads_folder=True,
    ),
}

# Precomputed alias lookup ordered longest-first to avoid partial mismatches
_ALIAS_TO_APP_ID: list[tuple[str, str]] = sorted(
    (
        (alias, spec.app_id)
        for spec in APPROVED_APPS.values()
        for alias in spec.aliases
    ),
    key=lambda pair: len(pair[0]),
    reverse=True,
)

_LAUNCH_COMMAND_PATTERN = re.compile(
    r"^\s*(?:please\s+)?(?:can\s+you\s+)?(?:open|launch|start|run)\s+(?:the\s+|my\s+)?(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)


def parse_launch_command(text: str) -> str | None:
    """
    Identify an application-control command and return the matching allowlist app_id.

    Returns None when the message is not an approved application-control command.
    """
    cleaned = text.strip()
    if not cleaned:
        return None

    match = _LAUNCH_COMMAND_PATTERN.match(cleaned)
    if not match:
        return None

    target_phrase = re.sub(r"\s+", " ", match.group(1).strip().lower())
    target_phrase = re.sub(r"\s+(?:app|application|program)$", "", target_phrase).strip()

    for alias, app_id in _ALIAS_TO_APP_ID:
        if target_phrase == alias:
            return app_id

    return None


def _read_app_paths_registry(exe_name: str) -> Path | None:
    """Safely check Windows App Paths registry keys for an installed executable."""
    if winreg is None:
        return None

    subkey_path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, subkey_path, 0, winreg.KEY_READ) as key:
                value, _ = winreg.QueryValueEx(key, "")
                if value:
                    candidate = Path(str(value).strip().strip('"'))
                    if candidate.is_file():
                        return candidate
        except OSError:
            continue
    return None


def _candidate_executable_paths(app_id: str) -> list[Path]:
    """Return known Windows installation candidate paths for an allowlisted app."""
    program_files = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
    program_files_x86 = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
    local_app_data = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    system32 = windir / "System32"

    if app_id == "chrome":
        return [
            program_files / "Google" / "Chrome" / "Application" / "chrome.exe",
            program_files_x86 / "Google" / "Chrome" / "Application" / "chrome.exe",
            local_app_data / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
    if app_id == "vscode":
        return [
            local_app_data / "Programs" / "Microsoft VS Code" / "Code.exe",
            program_files / "Microsoft VS Code" / "Code.exe",
            program_files_x86 / "Microsoft VS Code" / "Code.exe",
        ]
    if app_id == "notepad":
        return [
            system32 / "notepad.exe",
            windir / "notepad.exe",
        ]
    if app_id == "calculator":
        return [
            system32 / "calc.exe",
        ]
    if app_id == "explorer":
        return [
            windir / "explorer.exe",
            system32 / "explorer.exe",
        ]
    return []


def resolve_approved_executable(app_id: str) -> Path | None:
    """Locate an installed allowlisted executable safely across standard Windows paths."""
    spec = APPROVED_APPS.get(app_id)
    if spec is None or not spec.exe_names:
        return None

    for exe_name in spec.exe_names:
        # 1. Check PATH via shutil.which
        which_hit = shutil.which(exe_name)
        if which_hit:
            which_path = Path(which_hit)
            if which_path.is_file():
                return which_path

        # 2. Special handling if VS Code only exposes 'code' / 'code.cmd' on PATH
        if app_id == "vscode":
            code_cmd = shutil.which("code")
            if code_cmd:
                cmd_path = Path(code_cmd)
                # bin/code.cmd -> ../Code.exe
                exe_sibling = cmd_path.parent.parent / "Code.exe"
                if exe_sibling.is_file():
                    return exe_sibling

        # 3. Check Windows App Paths registry
        reg_hit = _read_app_paths_registry(exe_name)
        if reg_hit is not None:
            return reg_hit

    # 4. Check known installation directories
    for candidate in _candidate_executable_paths(app_id):
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue

    return None


def is_launcher_available() -> bool:
    """Return True when the application control module is operational on Windows."""
    return sys.platform == "win32" and bool(APPROVED_APPS)


def launch_application(app_id: str) -> LaunchResult:
    """
    Launch only an allowlisted application or approved folder safely.

    Never uses shell=True and never accepts arbitrary executable paths.
    """
    spec = APPROVED_APPS.get(app_id)
    if spec is None:
        return LaunchResult(
            app_id=app_id,
            display_name=app_id,
            success=False,
            message="That application is not in the CAP AI approved allowlist.",
        )

    if sys.platform != "win32":
        return LaunchResult(
            app_id=spec.app_id,
            display_name=spec.display_name,
            success=False,
            message=f"{spec.display_name} could not be opened. Windows is required.",
        )

    # Downloads folder target
    if spec.is_downloads_folder:
        downloads_dir = Path.home() / "Downloads"
        if not downloads_dir.exists() or not downloads_dir.is_dir():
            return LaunchResult(
                app_id=spec.app_id,
                display_name=spec.display_name,
                success=False,
                message="Downloads folder could not be opened. Folder was not found.",
            )
        try:
            os.startfile(str(downloads_dir))
            return LaunchResult(
                app_id=spec.app_id,
                display_name=spec.display_name,
                success=True,
                message=f"{spec.display_name} opened successfully.",
            )
        except OSError as exc:
            return LaunchResult(
                app_id=spec.app_id,
                display_name=spec.display_name,
                success=False,
                message=f"Downloads folder could not be opened: {exc}",
            )

    # Windows Settings URI target
    if spec.uri_target:
        try:
            os.startfile(spec.uri_target)
            return LaunchResult(
                app_id=spec.app_id,
                display_name=spec.display_name,
                success=True,
                message=f"{spec.display_name} opened successfully.",
            )
        except OSError:
            return LaunchResult(
                app_id=spec.app_id,
                display_name=spec.display_name,
                success=False,
                message=f"{spec.display_name} could not be opened. Application may not be installed.",
            )

    # Executable targets
    exe_path = resolve_approved_executable(spec.app_id)
    if exe_path is None:
        return LaunchResult(
            app_id=spec.app_id,
            display_name=spec.display_name,
            success=False,
            message=f"{spec.display_name} could not be opened. Application may not be installed.",
        )

    try:
        # Safe argument list launch; never shell=True
        subprocess.Popen([str(exe_path)], shell=False)
        return LaunchResult(
            app_id=spec.app_id,
            display_name=spec.display_name,
            success=True,
            message=f"{spec.display_name} opened successfully.",
        )
    except OSError:
        return LaunchResult(
            app_id=spec.app_id,
            display_name=spec.display_name,
            success=False,
            message=f"{spec.display_name} could not be opened. Application may not be installed.",
        )


class AppLaunchWorker(QThread):
    """Background worker to detect and launch an allowlisted app without blocking UI."""

    launch_finished = Signal(object)

    def __init__(self, app_id: str, launcher_fn: Callable[[str], LaunchResult] | None = None, parent=None):
        super().__init__(parent)
        self.app_id = app_id
        self._launcher_fn = launcher_fn or launch_application

    def run(self) -> None:
        try:
            result = self._launcher_fn(self.app_id)
        except Exception as exc:
            spec = APPROVED_APPS.get(self.app_id)
            name = spec.display_name if spec else self.app_id
            result = LaunchResult(
                app_id=self.app_id,
                display_name=name,
                success=False,
                message=f"{name} could not be opened: {exc}",
            )
        self.launch_finished.emit(result)
