"""Windows 11 system controls for CAP AI Phase 6 (brightness, media, CPU/RAM, radios, screenshots)."""

from contextlib import contextmanager
import ctypes
from datetime import datetime
import importlib.util
import os
from pathlib import Path
import threading
import time
from typing import Any, Iterator

try:
    import pythoncom
except ImportError:
    pythoncom = None  # type: ignore[assignment]

try:
    from winrt.windows.foundation import AsyncStatus
    from winrt.windows.devices.radios import (
        Radio,
        RadioAccessStatus,
        RadioKind,
        RadioState,
    )
except ImportError:
    AsyncStatus = None  # type: ignore[assignment]
    Radio = None  # type: ignore[assignment]
    RadioAccessStatus = None  # type: ignore[assignment]
    RadioKind = None  # type: ignore[assignment]
    RadioState = None  # type: ignore[assignment]

_KEYEVENTF_KEYUP = 0x0002
_VK_MEDIA_NEXT_TRACK = 0xB0
_VK_MEDIA_PREV_TRACK = 0xB1
_VK_MEDIA_PLAY_PAUSE = 0xB3


class _MemoryStatusEx(ctypes.Structure):
    """Win32 MEMORYSTATUSEX structure for physical RAM telemetry."""

    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class _FileTime(ctypes.Structure):
    """Win32 FILETIME structure for CPU time sampling."""

    _fields_ = [
        ("dwLowDateTime", ctypes.c_ulong),
        ("dwHighDateTime", ctypes.c_ulong),
    ]


@contextmanager
def _com_apartment() -> Iterator[None]:
    """Initialize COM on the active worker thread when WMI/WinRT APIs run."""
    initialized = False
    if pythoncom is not None:
        try:
            pythoncom.CoInitialize()
            initialized = True
        except Exception:
            initialized = False
    try:
        yield
    finally:
        if initialized and pythoncom is not None:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass


def is_brightness_available() -> bool:
    """Return True when screen-brightness-control is installed."""
    return importlib.util.find_spec("screen_brightness_control") is not None


def _load_sbc():
    """Lazy-import screen_brightness_control so COM/WMI only initializes on demand."""
    import screen_brightness_control as sbc_mod
    return sbc_mod


def is_radio_control_available() -> bool:
    """Return True when WinRT Radio control bindings are installed."""
    return Radio is not None and RadioAccessStatus is not None


def _extract_brightness_value(raw) -> int | None:
    if isinstance(raw, list):
        if not raw:
            return None
        return int(raw[0])
    if raw is None:
        return None
    return int(raw)


def get_brightness_message() -> tuple[bool, str]:
    """Read the primary display brightness level."""
    if not is_brightness_available():
        return False, "Screen brightness control package is not installed."
    with _com_apartment():
        try:
            sbc_mod = _load_sbc()
            level = _extract_brightness_value(sbc_mod.get_brightness())
            if level is None:
                return False, "No controllable laptop display was detected."
            return True, f"Current screen brightness is {level}%."
        except Exception as exc:
            return False, f"Could not read screen brightness: {exc}"


def set_brightness_message(target_percent: int) -> tuple[bool, str]:
    """Set screen brightness safely, clamped between 0% and 100%."""
    if not is_brightness_available():
        return False, "Screen brightness control package is not installed."
    clamped = max(0, min(100, int(target_percent)))
    with _com_apartment():
        try:
            sbc_mod = _load_sbc()
            sbc_mod.set_brightness(clamped)
            return True, f"Screen brightness set to {clamped}%."
        except Exception as exc:
            return False, f"Could not change screen brightness: {exc}"


def adjust_brightness_message(delta: int) -> tuple[bool, str]:
    """Increase or decrease screen brightness relative to the current level."""
    if not is_brightness_available():
        return False, "Screen brightness control package is not installed."
    with _com_apartment():
        try:
            sbc_mod = _load_sbc()
            current = _extract_brightness_value(sbc_mod.get_brightness())
            if current is None:
                return False, "No controllable laptop display was detected."
            new_level = max(0, min(100, current + int(delta)))
            sbc_mod.set_brightness(new_level)
            verb = "increased" if delta >= 0 else "decreased"
            return True, f"Screen brightness {verb} to {new_level}%."
        except Exception as exc:
            return False, f"Could not adjust screen brightness: {exc}"


def send_media_command(command: str) -> tuple[bool, str]:
    """Send a safe Win32 media playback key event."""
    key_map = {
        "play_pause": (_VK_MEDIA_PLAY_PAUSE, "Media play/pause toggled."),
        "next": (_VK_MEDIA_NEXT_TRACK, "Skipped to next media track."),
        "previous": (_VK_MEDIA_PREV_TRACK, "Returned to previous media track."),
    }
    entry = key_map.get(command)
    if entry is None:
        return False, "Unsupported media playback command."

    vk_code, message = entry
    user32 = ctypes.windll.user32
    user32.keybd_event(vk_code, 0, 0, 0)
    user32.keybd_event(vk_code, 0, _KEYEVENTF_KEYUP, 0)
    return True, message


def _filetime_to_int(ft: _FileTime) -> int:
    return (int(ft.dwHighDateTime) << 32) | int(ft.dwLowDateTime)


def get_cpu_ram_message(sample_seconds: float = 0.25) -> tuple[bool, str]:
    """Read live CPU usage and physical RAM statistics via Win32 kernel32 APIs."""
    kernel32 = ctypes.windll.kernel32

    mem = _MemoryStatusEx()
    mem.dwLength = ctypes.sizeof(_MemoryStatusEx)
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
        return False, "Could not read system memory status from Windows."

    idle1, kern1, user1 = _FileTime(), _FileTime(), _FileTime()
    idle2, kern2, user2 = _FileTime(), _FileTime(), _FileTime()
    ok1 = kernel32.GetSystemTimes(ctypes.byref(idle1), ctypes.byref(kern1), ctypes.byref(user1))
    time.sleep(max(0.05, sample_seconds))
    ok2 = kernel32.GetSystemTimes(ctypes.byref(idle2), ctypes.byref(kern2), ctypes.byref(user2))

    cpu_text = "Unavailable"
    if ok1 and ok2:
        d_idle = _filetime_to_int(idle2) - _filetime_to_int(idle1)
        d_total = (_filetime_to_int(kern2) - _filetime_to_int(kern1)) + (
            _filetime_to_int(user2) - _filetime_to_int(user1)
        )
        if d_total > 0:
            cpu_pct = max(0.0, min(100.0, (1.0 - (d_idle / d_total)) * 100.0))
            cpu_text = f"{cpu_pct:.1f}%"

    cores = os.cpu_count() or 1
    gb = 1024**3
    total_gb = mem.ullTotalPhys / gb
    avail_gb = mem.ullAvailPhys / gb
    used_gb = max(0.0, total_gb - avail_gb)
    mem_pct = int(mem.dwMemoryLoad)

    return (
        True,
        f"CPU usage: {cpu_text} ({cores} logical cores). "
        f"RAM usage: {mem_pct}% ({used_gb:.1f} GB / {total_gb:.1f} GB used, {avail_gb:.1f} GB available).",
    )


_RADIO_WAIT_TIMEOUT_SECONDS = 10.0


def _wait_winrt_operation(operation: Any, timeout_seconds: float = _RADIO_WAIT_TIMEOUT_SECONDS) -> Any:
    """
    Wait for a WinRT IAsyncOperation without asyncio/ProactorEventLoop sockets.

    Uses operation.completed + threading.Event + AsyncStatus with an explicit timeout
    so the application cannot hang indefinitely.
    """
    done = threading.Event()

    def _on_completed(_async_info: Any, _async_status: Any) -> None:
        done.set()

    operation.completed = _on_completed
    if operation.status != AsyncStatus.STARTED:
        done.set()

    if not done.wait(timeout=timeout_seconds):
        try:
            operation.cancel()
        except Exception:
            pass
        raise TimeoutError("Windows Radio operation timed out.")

    final_status = operation.status
    if final_status == AsyncStatus.ERROR:
        raise RuntimeError(f"Windows Radio operation failed (error_code={operation.error_code}).")
    if final_status == AsyncStatus.CANCELED:
        raise RuntimeError("Windows Radio operation was cancelled.")

    return operation.get_results()


def _access_status_name(status_value: Any) -> str:
    try:
        return RadioAccessStatus(status_value).name
    except Exception:
        return str(status_value)


def _set_radio_state_sync(
    kind_name: str,
    enable: bool,
    timeout_seconds: float = _RADIO_WAIT_TIMEOUT_SECONDS,
) -> tuple[bool, str]:
    label = "Wi-Fi" if kind_name == "wifi" else "Bluetooth"
    target_kind = RadioKind.WI_FI if kind_name == "wifi" else RadioKind.BLUETOOTH

    access = _wait_winrt_operation(Radio.request_access_async(), timeout_seconds=timeout_seconds)
    if access != RadioAccessStatus.ALLOWED:
        return (
            False,
            f"Windows did not grant {label} radio control permission ({_access_status_name(access)}). "
            "Check Windows Privacy > Radios settings or toggle it manually in Windows Settings.",
        )

    radios = _wait_winrt_operation(Radio.get_radios_async(), timeout_seconds=timeout_seconds)
    matching = [radio for radio in radios if radio.kind == target_kind]
    if not matching:
        return False, f"No {label} radio device was detected on this laptop."

    desired_state = RadioState.ON if enable else RadioState.OFF
    for radio in matching:
        status = _wait_winrt_operation(
            radio.set_state_async(desired_state),
            timeout_seconds=timeout_seconds,
        )
        if status != RadioAccessStatus.ALLOWED:
            return (
                False,
                f"Could not turn {label} {'on' if enable else 'off'} ({_access_status_name(status)}).",
            )

    state_word = "on" if enable else "off"
    return True, f"{label} turned {state_word} successfully."


def set_radio_state(
    kind_name: str,
    enable: bool,
    timeout_seconds: float = _RADIO_WAIT_TIMEOUT_SECONDS,
) -> tuple[bool, str]:
    """Safely enable or disable Wi-Fi or Bluetooth via Windows Runtime Radio APIs."""
    label = "Wi-Fi" if kind_name == "wifi" else "Bluetooth"
    if (
        AsyncStatus is None
        or Radio is None
        or RadioAccessStatus is None
        or RadioKind is None
        or RadioState is None
    ):
        return (
            False,
            f"WinRT Radio control is unavailable for {label}. "
            "Install winrt-Windows.Devices.Radios to enable radio toggling.",
        )

    with _com_apartment():
        try:
            return _set_radio_state_sync(kind_name, enable, timeout_seconds=timeout_seconds)
        except TimeoutError as exc:
            return False, f"{label} radio control timed out: {exc}"
        except Exception as exc:
            return False, f"Could not toggle {label}: {exc}"


def get_screenshot_output_dir() -> Path:
    """Return the approved user Pictures subfolder where CAP AI saves screenshots."""
    return Path.home() / "Pictures" / "CAP AI Screenshots"


def build_screenshot_path(output_dir: Path | None = None) -> Path:
    """Create the screenshot directory if needed and return a timestamped PNG path."""
    target_dir = output_dir or get_screenshot_output_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = target_dir / f"CAP_AI_Screenshot_{stamp}.png"
    counter = 1
    while candidate.exists():
        candidate = target_dir / f"CAP_AI_Screenshot_{stamp}_{counter}.png"
        counter += 1
    return candidate
