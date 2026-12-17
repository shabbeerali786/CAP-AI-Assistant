# CAP AI – Computer Assistance Platform

A futuristic dark desktop assistant for Windows, built with Python 3.14 and PySide6.

## Features

### Phase 1: Futuristic Desktop UI
- **Futuristic Dark Theme**: Deep navy/black surfaces with cyan and electric blue accents, rounded cards, smooth hover states, and subtle neon glow effects.
- **Maximized Desktop Window**: Launches maximized as **CAP AI**.
- **Sidebar Navigation**: Quick access to **New Chat**, **Home**, **Chat History**, **Settings**, and **About**.
- **System & Status Panel**: Displays live date and time, `UI Ready` status, system platform (`Windows`), version (`1.0.0`), and capability statuses.
- **Settings & About Views**: Displays assistant name, theme, version, display preferences, approved search folders, and platform overview.

### Phase 2: Smart File Search
- **Natural-Language File Search**: Search approved user folders using commands such as `"Find my Java project"`, `"Find my resume"`, `"Search Python files"`, `"Find PDF files"`, `"Search for Excel files"`, or `"Find files in Downloads"`.
- **Approved Search Locations**: Restricted to `Desktop`, `Documents`, `Downloads`, and user-approved project folders configured in **Settings**.
- **Non-Blocking Threaded Search**: Runs via `QThread` (`FileSearchWorker`) with live progress updates and safe handling of inaccessible folders.
- **Safe Open File Action**: Select any matching result in the chat panel to open it with its Windows default application (path-validated against approved folders).

### Phase 3: Application Control
- **Allowlisted App Launching**: Open approved Windows applications and folders using natural-language commands such as `"Open Chrome"`, `"Launch VS Code"`, `"Open Notepad"`, `"Start Calculator"`, `"Open File Explorer"`, `"Open Windows Settings"`, and `"Open Downloads"`.
- **Strict Security Allowlist**: Only the 7 approved applications/folders are permitted; no arbitrary paths, no `shell=True`, and non-blocking `QThread` execution.

### Phase 4: Voice Assistant
- **Offline Speech Recognition**: User-initiated English speech-to-text powered by `vosk` and `sounddevice` (in-memory capture, no stored recordings, no cloud uploads).
- **Windows Text-to-Speech**: Non-blocking spoken responses using `PySide6.QtTextToSpeech` (`winrt` / `sapi`) with an immediate **Stop Speaking** control and optional **Speak Replies** toggle.
- **Voice Command Integration**: Recognized voice transcripts flow directly into the existing Phase 1–5 chat, file-search, app-control, and AI pipeline.

### Phase 5–6: Safe Command-Intent & Advanced Laptop Automation
- **Local Command-Intent Engine (`modules/command_router.py`)**: 100% offline natural-language command understanding focused exclusively on Smart File Search, Application Control, Laptop Automation, and Voice Commands — no external AI APIs or general-purpose chatbot.
- **Allowlisted Laptop Automation (`modules/laptop_automation.py` & `modules/system_controls.py`)**:
  - Direct controls & telemetry: `Battery Status`, `Disk Storage Status`, `CPU & RAM Info`, `Volume Up / Down / Mute`, `Screen Brightness Control`, `Media Playback (Play/Pause, Next, Previous)`, and `Wi-Fi / Bluetooth Settings`.
  - Confirmation-gated controls: `Screenshot Capture` (saved to `Pictures\CAP AI Screenshots`), `Wi-Fi ON/OFF`, `Bluetooth ON/OFF`, `Lock Laptop`, and `Sleep Laptop`.
- **Strict Security**: Sensitive actions require explicit **Confirm / Cancel** approval in chat; arbitrary terminal commands, file deletion, and shutdown/restart are strictly blocked.

### Phase 7: Offline Wake Word, Background Startup & Windows Release
- **"Hey CAP" Wake-Word System (`modules/wake_word.py`)**: Two-stage offline Vosk grammar-restricted listener (`["hey cap", "[unk]"]`) with shared `vosk.Model` caching, single-microphone ownership, RMS silence gating, and word-confidence checking. Only `"Hey CAP"` activates command listening.
- **Background Startup & System Tray (`modules/startup_manager.py`, `modules/app_paths.py`)**: Per-user `HKCU` Windows startup option (`--background`), `QSystemTrayIcon`, single-instance guard, and persistent settings in `%APPDATA%\CAP AI\settings.json`.
- **Windows Packaging (`packaging/cap_ai.spec`, `packaging/cap_ai_installer.iss`)**: PyInstaller `--onedir` standalone build with bundled Vosk model and `.ico` branding, plus Inno Setup 6 installer. See [docs/USER_GUIDE.md](docs/USER_GUIDE.md) for usage instructions.

## Project Structure

```text
CAP-AI-Assistant/
    main.py
    requirements.txt
    README.md
    .gitignore
    docs/
        USER_GUIDE.md
    modules/
        __init__.py
        app_launcher.py
        app_paths.py
        command_router.py
        file_search.py
        laptop_automation.py
        speech_recognition.py
        startup_manager.py
        system_controls.py
        text_to_speech.py
        voice_assistant.py
        wake_word.py
    ui/
        __init__.py
        main_window.py
        sidebar.py
        chat_panel.py
        info_panel.py
        settings_page.py
    assets/
        icons/
        models/
    packaging/
        cap_ai.spec
        cap_ai_installer.iss
    tests/
        test_cap_ai.py
```
    ui/
        __init__.py
        main_window.py
        sidebar.py
        chat_panel.py
        info_panel.py
        settings_page.py
    assets/
        icons/
        models/
```

## Setup & Run

1. Activate the virtual environment (or ensure Python 3.14+ and PySide6 are installed):

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies (if not already installed):

   ```powershell
   pip install -r requirements.txt
   ```

3. Run the application:

   ```powershell
   python main.py
   ```
