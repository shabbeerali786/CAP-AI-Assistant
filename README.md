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

## Project Structure

```text
CAP-AI-Assistant/
    main.py
    requirements.txt
    README.md
    .gitignore
    modules/
        __init__.py
        app_launcher.py
        file_search.py
    ui/
        __init__.py
        main_window.py
        sidebar.py
        chat_panel.py
        info_panel.py
        settings_page.py
    assets/
        icons/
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
