"""Offline natural-language command-intent recognition for CAP AI."""

from dataclasses import dataclass
import re

from modules.app_launcher import APPROVED_APPS, parse_launch_command
from modules.file_search import SearchQuery, parse_search_query
from modules.laptop_automation import APPROVED_AUTOMATION_ACTIONS


@dataclass(frozen=True)
class CommandIntent:
    """Validated local intent routed to File Search, App Control, or Laptop Automation."""

    intent_type: str  # "app_launch" | "file_search" | "laptop_automation" | "blocked" | "unrecognized"
    reply: str = ""
    app_id: str | None = None
    search_query: SearchQuery | None = None
    search_query_text: str | None = None
    automation_action_id: str | None = None
    requires_confirmation: bool = False
    confirmation_description: str = ""
    source: str = "text"  # "text" | "voice"


_BLOCKED_COMMAND_PATTERN = re.compile(
    r"\b(?:shut\s*down|restart|reboot|power\s*off|log\s*off|sign\s*out|"
    r"powershell|cmd(?:\.exe)?|command\s+prompt|terminal|bash|wsl|"
    r"delete\s+(?:all\s+|my\s+)?files?|remove\s+(?:all\s+|my\s+)?files?|"
    r"erase\s+files?|format\s+drive|rm\s+-rf|del\s+/)\b",
    re.IGNORECASE,
)

# Natural-language laptop automation intent patterns mapped to allowlisted action_ids
_AUTOMATION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:battery|charge\s+level|charging|power\s+status)\b", re.IGNORECASE), "battery_status"),
    (re.compile(r"\b(?:disk\s+space|storage|free\s+space|drive\s+space|hard\s+drive)\b", re.IGNORECASE), "storage_status"),
    (re.compile(r"\b(?:mute|unmute|silence\s+audio|toggle\s+mute)\b", re.IGNORECASE), "volume_mute"),
    (re.compile(r"\b(?:volume\s+up|increase\s+(?:the\s+)?volume|turn\s+up\s+(?:the\s+)?volume|louder)\b", re.IGNORECASE), "volume_up"),
    (re.compile(r"\b(?:volume\s+down|decrease\s+(?:the\s+)?volume|lower\s+(?:the\s+)?volume|turn\s+down\s+(?:the\s+)?volume|quieter)\b", re.IGNORECASE), "volume_down"),
    (re.compile(r"\b(?:wi-?fi|wireless\s+network)\b", re.IGNORECASE), "wifi_settings"),
    (re.compile(r"\bbluetooth\b", re.IGNORECASE), "bluetooth_settings"),
    (re.compile(r"\b(?:lock\s+(?:my\s+|the\s+)?(?:screen|laptop|pc|computer|workstation)|lock\s+screen)\b", re.IGNORECASE), "lock_screen"),
    (re.compile(r"\b(?:put\s+(?:my\s+|the\s+)?(?:laptop|pc|computer)\s+to\s+sleep|sleep\s+(?:my\s+|the\s+)?(?:laptop|pc|computer)|sleep\s+mode)\b", re.IGNORECASE), "sleep_laptop"),
)

# Conversational app launch phrasing beyond direct "Open <App>"
_NL_APP_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:web\s+browser|my\s+browser|internet\s+browser|chrome)\b", re.IGNORECASE), "chrome"),
    (re.compile(r"\b(?:vs\s*code|visual\s+studio\s+code|code\s+editor)\b", re.IGNORECASE), "vscode"),
    (re.compile(r"\b(?:notepad|text\s+editor|note\s+pad)\b", re.IGNORECASE), "notepad"),
    (re.compile(r"\b(?:calculator|calculate|do\s+some\s+math)\b", re.IGNORECASE), "calculator"),
    (re.compile(r"\b(?:file\s+explorer|windows\s+explorer|browse\s+folders)\b", re.IGNORECASE), "explorer"),
    (re.compile(r"\b(?:windows\s+settings|system\s+settings|pc\s+settings)\b", re.IGNORECASE), "settings"),
    (re.compile(r"\b(?:downloads\s+folder|my\s+downloads)\b", re.IGNORECASE), "downloads"),
)

_NL_ACTION_VERBS = re.compile(
    r"\b(?:open|launch|start|run|bring\s+up|need|use|want|show)\b",
    re.IGNORECASE,
)

_NL_SEARCH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bwhere\s+(?:is|are)\s+(?:my|the)\s+(.+?)\s*[.!?]*$", re.IGNORECASE),
    re.compile(r"\b(?:can\s+you\s+)?(?:help\s+me\s+)?(?:get|grab|pull\s+up|check\s+for)\s+(?:my|the)\s+(.+?\b(?:files?|resume|project|projects|pdf|python|java|excel|word|docs?))\s*[.!?]*$", re.IGNORECASE),
    re.compile(r"\bi\s+need\s+(?:my|the)\s+(.+?\b(?:files?|resume|project|projects|pdf|python|java|excel|word))\s*[.!?]*$", re.IGNORECASE),
)

UNRECOGNIZED_COMMAND_REPLY = (
    "I didn't recognize that as a supported laptop command. "
    "CAP AI handles Smart File Search, Approved App Control, Laptop Automation, and Voice Commands — "
    "try 'Find my Python files', 'Open Chrome', 'Check battery status', or 'Lock my screen'."
)

BLOCKED_COMMAND_REPLY = (
    "That command is blocked by CAP AI's security policy. "
    "CAP AI never runs terminal commands, deletes files, or shuts down your PC."
)


def recognize_command_intent(text: str, source: str = "text") -> CommandIntent:
    """
    Recognize local user intent across File Search, App Control, and Laptop Automation.

    Always enforces strict allowlists and marks sensitive actions for user confirmation.
    Voice commands ("voice") for allowlisted applications execute immediately without
    confirmation, while sensitive laptop actions always require confirmation.
    """
    normalized_source = "voice" if source == "voice" else "text"
    cleaned = text.strip()
    if not cleaned:
        return CommandIntent(
            intent_type="unrecognized",
            reply=UNRECOGNIZED_COMMAND_REPLY,
            source=normalized_source,
        )

    # 1. Explicit security blocklist check
    if _BLOCKED_COMMAND_PATTERN.search(cleaned):
        return CommandIntent(
            intent_type="blocked",
            reply=BLOCKED_COMMAND_REPLY,
            source=normalized_source,
        )

    # 2. Direct Phase 3 application launch command
    direct_app_id = parse_launch_command(cleaned)
    if direct_app_id is not None and direct_app_id in APPROVED_APPS:
        return CommandIntent(
            intent_type="app_launch",
            app_id=direct_app_id,
            requires_confirmation=False,
            source=normalized_source,
        )

    # 3. Direct Phase 2 file search command
    direct_search = parse_search_query(cleaned)
    if direct_search is not None:
        return CommandIntent(
            intent_type="file_search",
            search_query=direct_search,
            search_query_text=cleaned,
            source=normalized_source,
        )

    # 4. Natural-language Laptop Automation commands
    for pattern, action_id in _AUTOMATION_PATTERNS:
        if pattern.search(cleaned):
            spec = APPROVED_AUTOMATION_ACTIONS[action_id]
            return CommandIntent(
                intent_type="laptop_automation",
                automation_action_id=action_id,
                requires_confirmation=spec.requires_confirmation,
                confirmation_description=spec.description,
                reply=(
                    f"Please confirm before I {spec.description.lower()}."
                    if spec.requires_confirmation
                    else ""
                ),
                source=normalized_source,
            )

    # 5. Natural-language File Search variations (e.g. "Where is my resume?")
    for pattern in _NL_SEARCH_PATTERNS:
        match = pattern.search(cleaned)
        if match:
            candidate_phrase = f"Find {match.group(1).strip()}"
            parsed = parse_search_query(candidate_phrase)
            if parsed is not None:
                return CommandIntent(
                    intent_type="file_search",
                    search_query=parsed,
                    search_query_text=candidate_phrase,
                    source=normalized_source,
                )

    # 6. Natural-language App Control variations (e.g. "Could you bring up my web browser?")
    if _NL_ACTION_VERBS.search(cleaned):
        for pattern, app_id in _NL_APP_PATTERNS:
            if pattern.search(cleaned) and app_id in APPROVED_APPS:
                spec = APPROVED_APPS[app_id]
                needs_confirm = normalized_source != "voice"
                return CommandIntent(
                    intent_type="app_launch",
                    app_id=app_id,
                    requires_confirmation=needs_confirm,
                    confirmation_description=f"Open {spec.display_name}",
                    reply=(
                        f"I understood you want to open {spec.display_name}. Please confirm below."
                        if needs_confirm
                        else ""
                    ),
                    source=normalized_source,
                )

    return CommandIntent(
        intent_type="unrecognized",
        reply=UNRECOGNIZED_COMMAND_REPLY,
        source=normalized_source,
    )
