"""Frozen-safe resource path resolution and %APPDATA% settings persistence for CAP AI."""

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import sys


APP_DATA_FOLDER_NAME = "CAP AI"


def get_base_resource_dir() -> Path:
    """Return the root directory containing bundled assets in source or PyInstaller builds."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_resource_path(relative_path: str | Path) -> Path:
    """Resolve a read-only bundled asset path safely in both source and frozen modes."""
    rel = Path(relative_path)
    if rel.is_absolute():
        return rel

    primary = get_base_resource_dir() / rel
    if primary.exists():
        return primary

    if getattr(sys, "frozen", False):
        exe_dir_candidate = Path(sys.executable).resolve().parent / rel
        if exe_dir_candidate.exists():
            return exe_dir_candidate

    return primary


def get_user_data_dir() -> Path:
    """Return the writable per-user data directory under %APPDATA%\\CAP AI."""
    appdata = os.environ.get("APPDATA", "").strip()
    base = Path(appdata) if appdata else (Path.home() / "AppData" / "Roaming")
    target = base / APP_DATA_FOLDER_NAME
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return target


def get_settings_file_path(data_dir: Path | None = None) -> Path:
    """Return the JSON path used to persist local CAP AI settings."""
    root = data_dir or get_user_data_dir()
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return root / "settings.json"


@dataclass
class AppSettings:
    """Persistent user preferences stored locally in %APPDATA%\\CAP AI\\settings.json."""

    use_24h_clock: bool = False
    speak_replies: bool = True
    wake_word_enabled: bool = False
    start_with_windows: bool = False
    approved_folders: list[str] = field(default_factory=list)


def load_settings(settings_path: Path | None = None) -> AppSettings:
    """Load persisted settings safely, falling back to defaults if missing or invalid."""
    try:
        path = settings_path or get_settings_file_path()
        if not path.exists():
            return AppSettings()
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return AppSettings()
    except (OSError, json.JSONDecodeError):
        return AppSettings()

    raw_folders = raw.get("approved_folders", [])
    folders = [str(item) for item in raw_folders if isinstance(item, str) and item.strip()]

    return AppSettings(
        use_24h_clock=bool(raw.get("use_24h_clock", False)),
        speak_replies=bool(raw.get("speak_replies", True)),
        wake_word_enabled=bool(raw.get("wake_word_enabled", False)),
        start_with_windows=bool(raw.get("start_with_windows", False)),
        approved_folders=folders,
    )


def save_settings(settings: AppSettings, settings_path: Path | None = None) -> bool:
    """Persist local settings atomically to %APPDATA%\\CAP AI\\settings.json."""
    path = settings_path or get_settings_file_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(".tmp")
        temp_path.write_text(
            json.dumps(asdict(settings), indent=2),
            encoding="utf-8",
        )
        temp_path.replace(path)
        return True
    except OSError:
        return False
