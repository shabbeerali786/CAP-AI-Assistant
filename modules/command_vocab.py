"""Dynamic command vocabulary and phonetic similarity helpers for offline voice recognition."""

from dataclasses import dataclass
import json
import re

from modules.app_launcher import APPROVED_APPS
from modules.laptop_automation import APPROVED_AUTOMATION_ACTIONS


@dataclass(frozen=True)
class VocabEntry:
    """Single canonical CAP AI command phrase with optional polarity tag."""

    canonical_phrase: str
    category: str  # "app_launch" | "automation" | "file_search" | "blocked"
    target_id: str
    prefix_group: str  # e.g. "launch", "toggle_on", "toggle_off", "query", "up", "down", "media", "search", "sensitive", "blocked"
    target_phrase: str


# Dynamic prefix sets matching command_router and app_launcher verbs
LAUNCH_VERBS = ("open", "launch", "start")
ON_VERBS = ("turn on", "enable", "switch on")
OFF_VERBS = ("turn off", "disable", "switch off")
QUERY_VERBS = ("check", "show")

# Canonical spoken automation phrasings covering every allowlisted action in APPROVED_AUTOMATION_ACTIONS
_AUTOMATION_VOICE_TEMPLATES: dict[str, tuple[str, tuple[str, ...]]] = {
    "battery_status": ("query", ("check battery", "check battery status", "battery status", "battery level", "charging status")),
    "storage_status": ("query", ("check storage", "check storage space", "check disk space", "disk space", "free space")),
    "cpu_ram_status": ("query", ("check cpu", "check cpu usage", "check ram usage", "check cpu and ram usage", "system performance", "system resources")),
    "brightness_get": ("query", ("check brightness", "check screen brightness", "brightness level", "show brightness")),
    "brightness_up": ("up", ("increase brightness", "turn up brightness", "raise brightness", "brightness up", "brighter")),
    "brightness_down": ("down", ("decrease brightness", "turn down brightness", "lower brightness", "brightness down", "dimmer")),
    "brightness_set": ("set", ("set brightness to fifty percent", "set brightness to seventy percent", "set brightness to thirty percent")),
    "media_play_pause": ("media", ("play music", "pause music", "play media", "pause media", "play pause", "resume music")),
    "media_next": ("media_next", ("next track", "next song", "skip track", "skip song")),
    "media_previous": ("media_prev", ("previous track", "previous song", "last track", "back track")),
    "take_screenshot": ("capture", ("take a screenshot", "take screenshot", "capture screen", "capture the screen")),
    "volume_up": ("up", ("volume up", "increase volume", "turn up volume", "louder")),
    "volume_down": ("down", ("volume down", "decrease volume", "turn down volume", "lower volume", "quieter")),
    "volume_mute": ("mute", ("mute", "unmute", "mute audio", "toggle mute")),
    "wifi_enable": ("toggle_on", ("turn on wifi", "enable wifi", "switch on wifi")),
    "wifi_disable": ("toggle_off", ("turn off wifi", "disable wifi", "switch off wifi")),
    "wifi_settings": ("query", ("open wifi settings", "wifi settings", "check wifi")),
    "bluetooth_enable": ("toggle_on", ("turn on bluetooth", "enable bluetooth", "switch on bluetooth")),
    "bluetooth_disable": ("toggle_off", ("turn off bluetooth", "disable bluetooth", "switch off bluetooth")),
    "bluetooth_settings": ("query", ("open bluetooth settings", "bluetooth settings", "check bluetooth")),
    "lock_screen": ("sensitive_lock", ("lock screen", "lock my screen", "lock laptop", "lock my laptop", "lock computer")),
    "sleep_laptop": ("sensitive_sleep", ("sleep laptop", "sleep my laptop", "put laptop to sleep", "sleep computer", "sleep mode")),
}

_FILE_SEARCH_GRAMMAR_PHRASES = (
    "find python files",
    "find my python files",
    "search python files",
    "find java files",
    "find my java files",
    "search java files",
    "find pdf files",
    "find my pdf files",
    "find word files",
    "find excel files",
    "find text files",
    "find my resume",
    "where is my resume",
    "find files in downloads",
)

# Included in the Vosk grammar so security-blocked voice phrases compete honestly against
# approved apps instead of getting forced onto a wrong allowed target.
_BLOCKED_GRAMMAR_PHRASES = (
    "open power shell",
    "open powershell",
    "open command prompt",
    "open terminal",
    "shut down",
    "shut down computer",
    "restart computer",
    "reboot computer",
    "delete all files",
    "delete my files",
)

_NUMBER_WORDS_ONES: dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_NUMBER_WORDS_TENS: dict[str, int] = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}

# Letter homophones frequently produced by ASR for acronyms ("cpu", "vs code")
_LETTER_HOMOPHONES: dict[str, str] = {
    "see": "c",
    "sea": "c",
    "bee": "b",
    "be": "b",
    "you": "u",
    "pea": "p",
    "pee": "p",
    "vee": "v",
    "we": "v",
    "why": "y",
    "eye": "i",
}


def build_command_vocabulary() -> list[VocabEntry]:
    """
    Build the full CAP AI voice command vocabulary dynamically from APPROVED_APPS
    and APPROVED_AUTOMATION_ACTIONS so new allowlisted entries stay covered automatically.
    """
    entries: list[VocabEntry] = []
    seen_phrases: set[str] = set()

    def _add(phrase: str, category: str, target_id: str, prefix_group: str, target_phrase: str) -> None:
        norm = " ".join(phrase.lower().split())
        if norm and norm not in seen_phrases:
            seen_phrases.add(norm)
            entries.append(
                VocabEntry(
                    canonical_phrase=norm,
                    category=category,
                    target_id=target_id,
                    prefix_group=prefix_group,
                    target_phrase=target_phrase,
                )
            )

    for app_id, spec in APPROVED_APPS.items():
        for alias in spec.aliases:
            for verb in LAUNCH_VERBS:
                _add(f"{verb} {alias}", "app_launch", app_id, "launch", alias)
        # NL browser/editor aliases already supported by command_router
        if app_id == "chrome":
            for verb in LAUNCH_VERBS:
                _add(f"{verb} browser", "app_launch", app_id, "launch", "browser")
                _add(f"{verb} web browser", "app_launch", app_id, "launch", "web browser")
        elif app_id == "vscode":
            for verb in LAUNCH_VERBS:
                _add(f"{verb} code editor", "app_launch", app_id, "launch", "code editor")

    for action_id in APPROVED_AUTOMATION_ACTIONS:
        group, phrases = _AUTOMATION_VOICE_TEMPLATES.get(action_id, ("automation", ()))
        for phrase in phrases:
            # Split polarity/prefix cleanly when present
            target = phrase
            for prefix in ON_VERBS + OFF_VERBS + QUERY_VERBS + LAUNCH_VERBS + ("take a", "take", "capture the", "capture"):
                if phrase.startswith(prefix + " "):
                    target = phrase[len(prefix) + 1 :]
                    break
            _add(phrase, "automation", action_id, group, target)

    for phrase in _FILE_SEARCH_GRAMMAR_PHRASES:
        _add(phrase, "file_search", "file_search", "search", phrase)

    for phrase in _BLOCKED_GRAMMAR_PHRASES:
        _add(phrase, "blocked", "blocked", "blocked", phrase)

    return entries


def build_command_grammar_json() -> str:
    """Return Vosk grammar JSON string covering supported CAP AI commands + blocked + [unk]."""
    vocab = build_command_vocabulary()
    phrases = [entry.canonical_phrase for entry in vocab]
    # Add spoken number words so "set brightness to <word> percent" stays in grammar
    for tens in _NUMBER_WORDS_TENS:
        phrases.append(f"set brightness to {tens} percent")
    phrases.append("[unk]")
    return json.dumps(phrases)


def convert_spoken_numbers_for_brightness(text: str) -> str:
    """Convert spoken English number words (0-100) into digits inside brightness commands."""
    if "brightness" not in text.lower():
        return text

    match = re.search(
        r"\b(set|change|adjust)?\s*(?:screen\s+)?brightness(?:\s+level)?\s*(?:to|at)?\s+"
        r"(one\s+hundred|hundred|[a-z]+(?:\s+(?!percent\b)[a-z]+)?)\s*(%|percent)?\b",
        text,
        re.IGNORECASE,
    )
    if not match:
        return text

    phrase = " ".join(match.group(2).lower().split())
    value: int | None = None
    if phrase in ("one hundred", "hundred"):
        value = 100
    elif phrase in _NUMBER_WORDS_ONES:
        value = _NUMBER_WORDS_ONES[phrase]
    elif phrase in _NUMBER_WORDS_TENS:
        value = _NUMBER_WORDS_TENS[phrase]
    else:
        parts = phrase.split()
        if len(parts) == 2 and parts[0] in _NUMBER_WORDS_TENS and parts[1] in _NUMBER_WORDS_ONES:
            ones = _NUMBER_WORDS_ONES[parts[1]]
            if 1 <= ones <= 9:
                value = _NUMBER_WORDS_TENS[parts[0]] + ones

    if value is None:
        return text

    start, end = match.span(2)
    return f"{text[:start]}{value}{text[end:]}"


def phonetic_key(phrase: str) -> str:
    """
    Encode English words/phrases into a coarse phonetic consonant+vowel-onset skeleton
    so voiced/unvoiced confusions (p/b, t/d, k/g, f/v, s/z), silent letters, and split
    compound words align cleanly across the command vocabulary.
    """
    tokens = re.findall(r"[a-z0-9]+", (phrase or "").lower())
    mapped_tokens: list[str] = []
    for tok in tokens:
        mapped = _LETTER_HOMOPHONES.get(tok, tok)
        # Apply per-token silent-letter and Greek /kr/ phonological rules cleanly
        mapped = re.sub(r"^kn", "n", mapped)
        mapped = re.sub(r"^wr", "r", mapped)
        mapped = re.sub(r"^chr", "kr", mapped)
        mapped = re.sub(r"(?<=[aeiou])w$", "", mapped)
        mapped_tokens.append(mapped)

    joined = "".join(mapped_tokens)
    if not joined:
        return ""

    # Preserve numeric digits literally
    if joined.isdigit():
        return joined

    s = joined
    s = s.replace("ph", "f").replace("gh", "").replace("qu", "kw").replace("ck", "k")
    s = s.replace("wh", "w").replace("sh", "S").replace("ch", "C").replace("th", "T")
    s = re.sub(r"c(?=[eiy])", "s", s)
    s = s.replace("x", "ks")

    vowel_anchor = "A" if s[0] in "aeiou" else ""
    trans_table = str.maketrans({
        "p": "P", "b": "P",
        "t": "T", "d": "T",
        "k": "K", "g": "K", "c": "K", "q": "K",
        "f": "F", "v": "F",
        "s": "S", "z": "S",
        "m": "N", "n": "N",
        "l": "L",
        "r": "R",
        "w": "W", "y": "W",
        "j": "J",
        "h": "H",
        "a": "", "e": "", "i": "", "o": "", "u": "",
    })
    encoded = vowel_anchor + s.translate(trans_table)

    # Collapse adjacent duplicate phonetic symbols (e.g., "not bad" -> NTP)
    collapsed: list[str] = []
    for ch in encoded:
        if ch and (not collapsed or collapsed[-1] != ch):
            collapsed.append(ch)
    return "".join(collapsed)


def _levenshtein_similarity(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    la, lb = len(a), len(b)
    prev = list(range(lb + 1))
    for i, ca in enumerate(a, 1):
        curr = [i]
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return 1.0 - (prev[-1] / max(la, lb))


def phrase_phonetic_similarity(a: str, b: str) -> float:
    """Compute blended phonetic-skeleton and compact-surface similarity in [0.0..1.0]."""
    pk_a = phonetic_key(a)
    pk_b = phonetic_key(b)
    surf_a = "".join(re.findall(r"[a-z0-9]+", (a or "").lower()))
    surf_b = "".join(re.findall(r"[a-z0-9]+", (b or "").lower()))
    p_sim = _levenshtein_similarity(pk_a, pk_b)
    s_sim = _levenshtein_similarity(surf_a, surf_b)
    return (0.70 * p_sim) + (0.30 * s_sim)


# Cached vocabulary list
CAP_AI_COMMAND_VOCAB: list[VocabEntry] = build_command_vocabulary()
