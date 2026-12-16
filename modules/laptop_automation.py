"""Safe, allowlisted Windows laptop automation actions for CAP AI."""

import ctypes
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import sys
from typing import Callable

from PySide6.QtCore import QThread, Signal


class _SystemPowerStatus(ctypes.Structure):
    """Win32 SYSTEM_POWER_STATUS structure for battery telemetry."""

    _fields_ = [
        ("ACLineStatus", ctypes.c_byte),
        ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte),
        ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


@dataclass(frozen=True)
class AutomationSpec:
    """Definition of a single allowlisted laptop automation action."""

    action_id: str
    display_name: str
    description: str
    requires_confirmation: bool = False


@dataclass(frozen=True)
class AutomationResult:
    """Outcome of running an allowlisted laptop automation action."""

    action_id: str
    display_name: str
    success: bool
    message: str


APPROVED_AUTOMATION_ACTIONS: dict[str, AutomationSpec] = {
    "battery_status": AutomationSpec(
        action_id="battery_status",
        display_name="Battery Status",
        description="Check laptop battery percentage and charging status",
        requires_confirmation=False,
    ),
    "storage_status": AutomationSpec(
        action_id="storage_status",
        display_name="Disk Storage Status",
        description="Check free and total storage on the system drive",
        requires_confirmation=False,
    ),
    "volume_up": AutomationSpec(
        action_id="volume_up",
        display_name="Volume Up",
        description="Increase system audio volume",
        requires_confirmation=False,
    ),
    "volume_down": AutomationSpec(
        action_id="volume_down",
        display_name="Volume Down",
        description="Decrease system audio volume",
        requires_confirmation=False,
    ),
    "volume_mute": AutomationSpec(
        action_id="volume_mute",
        display_name="Toggle Mute",
        description="Mute or unmute system audio",
        requires_confirmation=False,
    ),
    "wifi_settings": AutomationSpec(
        action_id="wifi_settings",
        display_name="Wi-Fi Settings",
        description="Open Windows Wi-Fi settings",
        requires_confirmation=False,
    ),
    "bluetooth_settings": AutomationSpec(
        action_id="bluetooth_settings",
        display_name="Bluetooth Settings",
        description="Open Windows Bluetooth settings",
        requires_confirmation=False,
    ),
    "lock_screen": AutomationSpec(
        action_id="lock_screen",
        display_name="Lock Laptop",
        description="Lock the Windows workstation screen",
        requires_confirmation=True,
    ),
    "sleep_laptop": AutomationSpec(
        action_id="sleep_laptop",
        display_name="Sleep Laptop",
        description="Put the Windows laptop into sleep mode",
        requires_confirmation=True,
    ),
}

_VK_VOLUME_MUTE = 0xAD
_VK_VOLUME_DOWN = 0xAE
_VK_VOLUME_UP = 0xAF
_KEYEVENTF_KEYUP = 0x0002


def is_laptop_automation_available() -> bool:
    """Return True when safe laptop automation is available on Windows."""
    return sys.platform == "win32" and bool(APPROVED_AUTOMATION_ACTIONS)


def _send_media_key(vk_code: int, repeat: int = 1) -> None:
    user32 = ctypes.windll.user32
    for _ in range(repeat):
        user32.keybd_event(vk_code, 0, 0, 0)
        user32.keybd_event(vk_code, 0, _KEYEVENTF_KEYUP, 0)


def _get_battery_status_message() -> tuple[bool, str]:
    status = _SystemPowerStatus()
    ok = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
    if not ok:
        return False, "Could not read laptop battery status from Windows."

    ac_line = int(status.ACLineStatus)
    battery_flag = int(status.BatteryFlag)
    percent = int(status.BatteryLifePercent)

    if battery_flag == 128 or percent == 255:
        power_state = "AC Power (No battery detected)"
        return True, f"Power status: {power_state}."

    charging_text = "Charging (Plugged in)" if ac_line == 1 else "On Battery"
    return True, f"Battery level is {percent}% ({charging_text})."


def _get_storage_status_message() -> tuple[bool, str]:
    drive_root = Path.home().anchor or "C:\\"
    usage = shutil.disk_usage(drive_root)
    gb = 1024**3
    free_gb = usage.free / gb
    total_gb = usage.total / gb
    used_pct = (usage.used / usage.total * 100.0) if usage.total else 0.0
    return (
        True,
        f"Drive {drive_root} has {free_gb:.1f} GB free of {total_gb:.1f} GB ({used_pct:.0f}% used).",
    )


def execute_automation_action(action_id: str, confirmed: bool = False) -> AutomationResult:
    """
    Execute an allowlisted Windows laptop automation action safely.

    Sensitive actions (such as lock_screen and sleep_laptop) are refused unless confirmed=True.
    Never uses shell=True or arbitrary terminal commands.
    """
    spec = APPROVED_AUTOMATION_ACTIONS.get(action_id)
    if spec is None:
        return AutomationResult(
            action_id=action_id,
            display_name=action_id,
            success=False,
            message="That automation action is not in the CAP AI approved allowlist.",
        )

    if spec.requires_confirmation and not confirmed:
        return AutomationResult(
            action_id=spec.action_id,
            display_name=spec.display_name,
            success=False,
            message=f"{spec.display_name} requires explicit user confirmation before running.",
        )

    if sys.platform != "win32":
        return AutomationResult(
            action_id=spec.action_id,
            display_name=spec.display_name,
            success=False,
            message=f"{spec.display_name} requires Windows 11.",
        )

    try:
        if action_id == "battery_status":
            ok, msg = _get_battery_status_message()
            return AutomationResult(spec.action_id, spec.display_name, ok, msg)

        if action_id == "storage_status":
            ok, msg = _get_storage_status_message()
            return AutomationResult(spec.action_id, spec.display_name, ok, msg)

        if action_id == "volume_up":
            _send_media_key(_VK_VOLUME_UP, repeat=2)
            return AutomationResult(spec.action_id, spec.display_name, True, "System volume increased.")

        if action_id == "volume_down":
            _send_media_key(_VK_VOLUME_DOWN, repeat=2)
            return AutomationResult(spec.action_id, spec.display_name, True, "System volume decreased.")

        if action_id == "volume_mute":
            _send_media_key(_VK_VOLUME_MUTE, repeat=1)
            return AutomationResult(spec.action_id, spec.display_name, True, "System audio mute toggled.")

        if action_id == "wifi_settings":
            os.startfile("ms-settings:network-wifi")
            return AutomationResult(spec.action_id, spec.display_name, True, "Wi-Fi settings opened.")

        if action_id == "bluetooth_settings":
            os.startfile("ms-settings:bluetooth")
            return AutomationResult(spec.action_id, spec.display_name, True, "Bluetooth settings opened.")

        if action_id == "lock_screen":
            locked = ctypes.windll.user32.LockWorkStation()
            if not locked:
                return AutomationResult(
                    spec.action_id,
                    spec.display_name,
                    False,
                    "Could not lock the workstation screen.",
                )
            return AutomationResult(spec.action_id, spec.display_name, True, "Laptop screen locked.")

        if action_id == "sleep_laptop":
            suspended = ctypes.windll.powrprof.SetSuspendState(0, 0, 0)
            if not suspended:
                return AutomationResult(
                    spec.action_id,
                    spec.display_name,
                    False,
                    "Could not put the laptop into sleep mode.",
                )
            return AutomationResult(spec.action_id, spec.display_name, True, "Laptop entering sleep mode.")

    except OSError as exc:
        return AutomationResult(
            action_id=spec.action_id,
            display_name=spec.display_name,
            success=False,
            message=f"{spec.display_name} failed: {exc}",
        )

    return AutomationResult(
        action_id=spec.action_id,
        display_name=spec.display_name,
        success=False,
        message=f"{spec.display_name} is not supported.",
    )


class AutomationWorker(QThread):
    """Background QThread running safe laptop automation without blocking the UI."""

    automation_finished = Signal(object)

    def __init__(
        self,
        action_id: str,
        confirmed: bool = False,
        executor_fn: Callable[[str, bool], AutomationResult] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.action_id = action_id
        self.confirmed = confirmed
        self._executor_fn = executor_fn or execute_automation_action

    def run(self) -> None:
        try:
            result = self._executor_fn(self.action_id, self.confirmed)
        except Exception as exc:
            spec = APPROVED_AUTOMATION_ACTIONS.get(self.action_id)
            name = spec.display_name if spec else self.action_id
            result = AutomationResult(
                action_id=self.action_id,
                display_name=name,
                success=False,
                message=f"{name} encountered an error: {exc}",
            )
        self.automation_finished.emit(result)
