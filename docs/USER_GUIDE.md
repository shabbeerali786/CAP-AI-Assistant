# CAP AI User Guide

Welcome to **CAP AI (Computer Assistance Platform)** — an offline Windows 11 desktop assistant for Smart File Search, Allowlisted Application Control, Safe Laptop Automation, and Offline Voice Commands.

## 1. Getting Started

- **From Installer**: Run `CAP_AI_Setup_1.0.0.exe` (per-user installation, no administrator privileges required) and launch **CAP AI** from the Start Menu or Desktop shortcut.
- **From Source**: Run `.\.venv\Scripts\python.exe main.py` from `D:\CAP-AI-Assistant`.

## 2. Wake Word (`"Hey CAP"`) & Voice Commands

1. Open **Settings** in the left sidebar and enable **Enable Offline "Hey CAP" Wake-Word Listening** (or toggle it from the Windows System Tray icon).
2. While in wake-word mode, CAP AI listens locally **only** for the exact phrase **`"Hey CAP"`**. Random conversation or direct commands like `"Open Chrome"` without `"Hey CAP"` are ignored.
3. After hearing `"Hey CAP"`, CAP AI switches to active command listening — speak your command (for example, `"Open Chrome"`, `"Find my PDF files"`, `"Check battery status"`, or `"Set brightness to 70%"`).
4. Once the command completes (and optional TTS playback finishes), CAP AI returns automatically to `"Hey CAP"` wake-word mode.
5. You can also click the **Microphone** button in the chat bar at any time for push-to-talk command input.

> **Note on Accuracy**: `"Hey CAP"` detection uses offline Vosk grammar-restricted speech recognition (`["hey cap", "[unk]"]`) rather than a separate neural keyword classifier. Quiet environments improve detection, and occasional false triggers from phonetically similar short phrases are possible.

## 3. Supported Commands & Safety Confirmations

### Smart File Search (Approved Folders Only)
- `"Find my Java files"`, `"Search Python files"`, `"Find PDF files"`, `"Find my resume"`, `"Find files in Downloads"`.
- Searches only `Desktop`, `Documents`, `Downloads`, and project folders you explicitly approve in **Settings**.

### Allowlisted Application Control
- Supported targets: **Google Chrome**, **Visual Studio Code**, **Notepad**, **Calculator**, **File Explorer**, **Windows Settings**, and **Downloads folder**.
- Voice commands for these 7 approved targets launch immediately; unapproved apps or arbitrary commands (such as PowerShell/cmd/shutdown) are blocked.

### Laptop Automation
- **Direct execution**: `"Check battery status"`, `"Check disk space"`, `"Check CPU and RAM usage"`, `"Volume up"`, `"Volume down"`, `"Mute volume"`, `"Set brightness to 70%"`, `"Increase brightness"`, `"Play music"`, `"Next track"`, `"Previous song"`, `"Open Wi-Fi settings"`, `"Open Bluetooth settings"`.
- **Confirmation required (`Confirm` / `Cancel`)**: `"Take a screenshot"` (saved to `Pictures\CAP AI Screenshots`), `"Turn on Wi-Fi"`, `"Turn off Wi-Fi"`, `"Turn on Bluetooth"`, `"Turn off Bluetooth"`, `"Lock my screen"`, `"Put my laptop to sleep"`.

## 4. Background Startup & System Tray

- Enable **Start CAP AI with Windows (Minimized in Background)** in **Settings** to register CAP AI under your Windows user Run key (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`) with `--background`.
- When wake-word listening is active, closing the main window minimizes CAP AI to the Windows System Tray. Right-click the tray icon to **Show CAP AI**, toggle **Enable "Hey CAP" Wake Word**, or **Exit CAP AI** cleanly.
- Settings are stored locally in `%APPDATA%\CAP AI\settings.json`. Microphone audio is processed in-memory and never saved or uploaded.
