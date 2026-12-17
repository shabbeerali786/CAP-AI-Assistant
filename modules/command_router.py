"""Offline natural-language command-intent recognition for CAP AI."""

from dataclasses import dataclass, replace
import re

from modules.app_launcher import APPROVED_APPS, parse_launch_command
from modules.command_vocab import (
    CAP_AI_COMMAND_VOCAB,
    convert_spoken_numbers_for_brightness,
    phrase_phonetic_similarity,
)
from modules.file_search import SearchQuery, parse_search_query
from modules.laptop_automation import APPROVED_AUTOMATION_ACTIONS


@dataclass(frozen=True)
class CommandIntent:
    """Validated local intent routed to File Search, App Control, or Laptop Automation."""

    intent_type: str  # "app_launch" | "file_search" | "laptop_automation" | "blocked" | "unrecognized"
    reply: str = ""
    spoken_reply: str = ""
    app_id: str | None = None
    search_query: SearchQuery | None = None
    search_query_text: str | None = None
    automation_action_id: str | None = None
    action_param: int | None = None
    requires_confirmation: bool = False
    confirmation_description: str = ""
    source: str = "text"  # "text" | "voice"
    raw_transcript: str = ""
    normalized_transcript: str = ""
    confidence: float | None = None
    was_normalized: bool = False
    is_ambiguous: bool = False
    normalization_reason: str = ""


@dataclass(frozen=True)
class VoiceNormalizationResult:
    """Outcome of context-, grammar-, phonetic-, and confidence-gated voice normalization."""

    raw_text: str
    normalized_text: str
    confidence: float | None = None
    correction_applied: bool = False
    correction_reason: str = ""
    low_confidence_rejected: bool = False
    ambiguous_candidates: tuple[str, ...] = ()


MIN_VOICE_CONFIDENCE = 0.45
MIN_CORRECTION_CONFIDENCE = 0.55
MIN_ANCHOR_WORD_CONFIDENCE = 0.65
MIN_SENSITIVE_RESCUE_CONFIDENCE = 0.75
MIN_GRAMMAR_AVG_CONFIDENCE = 0.90
MIN_GRAMMAR_WORD_CONFIDENCE = 0.85
MIN_PHONETIC_TARGET_SIMILARITY = 0.74
MIN_PHONETIC_MARGIN = 0.08

_BLOCKED_COMMAND_PATTERN = re.compile(
    r"\b(?:shut\s*down|restart|reboot|power\s*off|log\s*off|sign\s*out|"
    r"power\s*shell|cmd(?:\.exe)?|command\s+prompt|terminal|bash|wsl|"
    r"delete\s+(?:all\s+|my\s+)?files?|remove\s+(?:all\s+|my\s+)?files?|"
    r"erase\s+files?|format\s+drive|rm\s+-rf|del\s+/)\b",
    re.IGNORECASE,
)

# Brightness pattern with explicit percentage (e.g., "set brightness to 70%")
_BRIGHTNESS_SET_PATTERN = re.compile(
    r"\b(?:set|change|adjust)?\s*(?:screen\s+)?brightness(?:\s+level)?\s*(?:to|at)?\s*(-?\d{1,3})\s*(?:%|percent)?\b",
    re.IGNORECASE,
)

# Natural-language laptop automation intent patterns mapped to allowlisted action_ids
_AUTOMATION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:battery|charge\s+level|charging|power\s+status)\b", re.IGNORECASE), "battery_status"),
    (re.compile(r"\b(?:disk\s+space|storage|free\s+space|drive\s+space|hard\s+drive)\b", re.IGNORECASE), "storage_status"),
    (re.compile(r"\b(?:cpu|processor|ram|memory\s+usage|system\s+performance|system\s+resources)\b", re.IGNORECASE), "cpu_ram_status"),
    (re.compile(r"\b(?:increase|raise|turn\s+up)\s+(?:the\s+)?(?:screen\s+)?brightness|\bbrightness\s+up\b|\bbrighter\b", re.IGNORECASE), "brightness_up"),
    (re.compile(r"\b(?:decrease|lower|reduce|turn\s+down|dim)\s+(?:the\s+)?(?:screen\s+)?brightness|\bbrightness\s+down\b|\bdimmer\b", re.IGNORECASE), "brightness_down"),
    (re.compile(r"\b(?:check|get|what\s+is|show)\s+(?:the\s+|my\s+)?(?:screen\s+)?brightness\b|\bbrightness\s+level\b", re.IGNORECASE), "brightness_get"),
    (re.compile(r"\b(?:play\s*/?\s*pause|play\s+music|pause\s+music|pause\s+media|play\s+media|resume\s+(?:music|media|playback)|toggle\s+(?:music|media|playback))\b", re.IGNORECASE), "media_play_pause"),
    (re.compile(r"\b(?:next\s+(?:track|song|media)|skip\s+(?:track|song))\b", re.IGNORECASE), "media_next"),
    (re.compile(r"\b(?:previous\s+(?:track|song|media)|last\s+(?:track|song)|back\s+(?:track|song))\b", re.IGNORECASE), "media_previous"),
    (re.compile(r"\b(?:take\s+(?:a\s+)?screenshot|capture\s+(?:the\s+)?screen(?:shot)?|screen\s*shot)\b", re.IGNORECASE), "take_screenshot"),
    (re.compile(r"\b(?:mute|unmute|silence\s+audio|toggle\s+mute)\b", re.IGNORECASE), "volume_mute"),
    (re.compile(r"\b(?:volume\s+up|increase\s+(?:the\s+)?volume|turn\s+up\s+(?:the\s+)?volume|louder)\b", re.IGNORECASE), "volume_up"),
    (re.compile(r"\b(?:volume\s+down|decrease\s+(?:the\s+)?volume|lower\s+(?:the\s+)?volume|turn\s+down\s+(?:the\s+)?volume|quieter)\b", re.IGNORECASE), "volume_down"),
    (re.compile(r"\b(?:turn\s+on|enable|switch\s+on)\s+(?:the\s+)?(?:wi-?fi|wireless)\b", re.IGNORECASE), "wifi_enable"),
    (re.compile(r"\b(?:turn\s+off|disable|switch\s+off)\s+(?:the\s+)?(?:wi-?fi|wireless)\b", re.IGNORECASE), "wifi_disable"),
    (re.compile(r"\b(?:wi-?fi|wireless\s+network)\b", re.IGNORECASE), "wifi_settings"),
    (re.compile(r"\b(?:turn\s+on|enable|switch\s+on)\s+(?:the\s+)?bluetooth\b", re.IGNORECASE), "bluetooth_enable"),
    (re.compile(r"\b(?:turn\s+off|disable|switch\s+off)\s+(?:the\s+)?bluetooth\b", re.IGNORECASE), "bluetooth_disable"),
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

# Context-anchored speech corrections for well-known acoustic vowel/consonant shifts that
# fall slightly outside edit-distance threshold (e.g., "open ground" -> "open Chrome").
_VOICE_PHRASE_CORRECTIONS: tuple[
    tuple[re.Pattern[str], str, tuple[str, ...], str],
    ...,
] = (
    (
        re.compile(
            r"^\s*(?P<prefix>(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:open|launch|start)\s+(?:the\s+)?)"
            r"(?:ground|crow|crowe|crawl|comb|crome|krone)\s*[.!?]*$",
            re.IGNORECASE,
        ),
        r"\g<prefix>Chrome",
        ("open", "launch", "start"),
        "chrome_phonetic_phrase",
    ),
    (
        re.compile(
            r"^\s*(?P<prefix>(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:open|launch|start)\s+(?:the\s+)?)"
            r"window\s+settings\s*[.!?]*$",
            re.IGNORECASE,
        ),
        r"\g<prefix>windows settings",
        ("open", "launch", "start"),
        "windows_settings_singular",
    ),
    (
        re.compile(
            r"^\s*(?P<prefix>(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:open|launch|start)\s+(?:the\s+)?)"
            r"(?:v\s+s\s+code|vs\s+cold|b\s+s\s+code)\s*[.!?]*$",
            re.IGNORECASE,
        ),
        r"\g<prefix>vs code",
        ("open", "launch", "start"),
        "vscode_spaced_phrase",
    ),
    (
        re.compile(
            r"^\s*(?P<prefix>(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:find|search(?:\s+for)?|locate)\s+(?:my\s+|the\s+)?)"
            r"(?:job\s+or|job\s+of|jova)\s+files?\s*[.!?]*$",
            re.IGNORECASE,
        ),
        r"\g<prefix>java files",
        ("find", "search", "locate"),
        "java_files_phonetic_phrase",
    ),
)

# Command-context extractors used to partition phrases by polarity and action group
_CONTEXT_EXTRACTORS: tuple[tuple[re.Pattern[str], str, tuple[str, ...]], ...] = (
    (
        re.compile(r"^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:open|launch|start|run)\s+(?:the\s+|my\s+)?(.+?)\s*[.!?]*$", re.IGNORECASE),
        "launch",
        ("open", "launch", "start", "run"),
    ),
    (
        re.compile(r"^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:turn\s+on|enable|switch\s+on)\s+(?:the\s+)?(.+?)\s*[.!?]*$", re.IGNORECASE),
        "toggle_on",
        ("turn", "enable", "switch", "on"),
    ),
    (
        re.compile(r"^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:turn\s+off|disable|switch\s+off)\s+(?:the\s+)?(.+?)\s*[.!?]*$", re.IGNORECASE),
        "toggle_off",
        ("turn", "disable", "switch", "off"),
    ),
    (
        re.compile(r"^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:check|show|get|what\s+is)\s+(?:the\s+|my\s+)?(.+?)\s*[.!?]*$", re.IGNORECASE),
        "query",
        ("check", "show", "get", "what"),
    ),
    (
        re.compile(r"^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:increase|raise|turn\s+up)\s+(?:the\s+)?(.+?)\s*[.!?]*$", re.IGNORECASE),
        "up",
        ("increase", "raise", "turn", "up"),
    ),
    (
        re.compile(r"^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:decrease|lower|reduce|turn\s+down)\s+(?:the\s+)?(.+?)\s*[.!?]*$", re.IGNORECASE),
        "down",
        ("decrease", "lower", "reduce", "turn", "down"),
    ),
    (
        re.compile(r"^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:take\s+(?:a\s+)?|capture\s+(?:the\s+)?)(.+?)\s*[.!?]*$", re.IGNORECASE),
        "capture",
        ("take", "capture"),
    ),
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

SHORT_UNSUPPORTED_SPOKEN = "That command isn't supported yet."
SHORT_UNRECOGNIZED_SPOKEN = "Sorry, I didn't understand that command. Please try again."
SHORT_UNCLEAR_INPUT_SPOKEN = "Please repeat your command."

_UNCLEAR_FILLER_WORDS = frozenset({"uh", "um", "er", "ah", "huh", "hmm", "mm", "[unk]"})
_POLARITY_CONFLICTS = (
    ({"on", "enable", "enabled"}, {"off", "disable", "disabled"}),
    ({"up", "increase", "raise", "brighter", "louder"}, {"down", "decrease", "lower", "reduce", "dimmer", "quieter"}),
    ({"next", "skip"}, {"previous", "last", "back"}),
)


def _is_empty_or_unclear_input(cleaned: str) -> bool:
    if not cleaned:
        return True
    tokens = [tok for tok in re.findall(r"[a-z0-9\[\]]+", cleaned.lower()) if tok != "[unk]"]
    if not tokens:
        return True
    if all(tok in _UNCLEAR_FILLER_WORDS for tok in tokens):
        return True
    return len(tokens) == 1 and len(tokens[0]) < 2 and not tokens[0].isdigit()


def _polarity_compatible(text_a: str, text_b: str) -> bool:
    toks_a = set(re.findall(r"[a-z0-9]+", text_a.lower()))
    toks_b = set(re.findall(r"[a-z0-9]+", text_b.lower()))
    for set_1, set_2 in _POLARITY_CONFLICTS:
        if (toks_a & set_1 and toks_b & set_2) or (toks_a & set_2 and toks_b & set_1):
            return False
    return True


def _resolve_direct_intent(cleaned: str, normalized_source: str) -> CommandIntent | None:
    """Resolve an exact/natural-language command without performing phrase corrections."""
    direct_app_id = parse_launch_command(cleaned)
    if direct_app_id is not None and direct_app_id in APPROVED_APPS:
        return CommandIntent(
            intent_type="app_launch",
            app_id=direct_app_id,
            requires_confirmation=False,
            source=normalized_source,
        )

    direct_search = parse_search_query(cleaned)
    if direct_search is not None:
        return CommandIntent(
            intent_type="file_search",
            search_query=direct_search,
            search_query_text=cleaned,
            source=normalized_source,
        )

    brightness_match = _BRIGHTNESS_SET_PATTERN.search(cleaned)
    if brightness_match:
        raw_level = int(brightness_match.group(1))
        clamped_level = max(0, min(100, raw_level))
        return CommandIntent(
            intent_type="laptop_automation",
            automation_action_id="brightness_set",
            action_param=clamped_level,
            requires_confirmation=False,
            source=normalized_source,
        )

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

    return None


def _intent_identity_key(intent: CommandIntent) -> tuple[str, str | None, str | None]:
    return (intent.intent_type, intent.app_id, intent.automation_action_id)


def _anchor_confidence_ok(
    word_confidences: tuple[tuple[str, float], ...],
    anchor_words: tuple[str, ...],
) -> bool:
    """Verify the leading command anchor word had strong confidence when scores exist."""
    if not word_confidences:
        return True
    matching = [conf for word, conf in word_confidences if word in anchor_words]
    if not matching:
        return True
    return max(matching) >= MIN_ANCHOR_WORD_CONFIDENCE


def _extract_context_tail(text: str) -> tuple[str, str, tuple[str, ...]] | None:
    for pattern, prefix_group, anchor_words in _CONTEXT_EXTRACTORS:
        match = pattern.match(text)
        if match:
            tail = " ".join(match.group(1).strip().lower().split())
            if tail:
                return prefix_group, tail, anchor_words
    return None


def _grammar_candidate_supported(
    raw_text: str,
    grammar_text: str,
    open_confidence: float | None,
    word_confidences: tuple[tuple[str, float], ...],
    grammar_confidence: float | None,
    grammar_min_confidence: float | None,
) -> tuple[bool, CommandIntent | None]:
    """
    Validate whether a grammar-decoder result represents the user's actual utterance
    and not a forced alignment over unrelated speech (like "not bad at all").
    """
    gram_clean = convert_spoken_numbers_for_brightness(" ".join((grammar_text or "").strip().split()))
    if not gram_clean or "[unk]" in gram_clean.lower():
        return False, None
    if _BLOCKED_COMMAND_PATTERN.search(gram_clean):
        return False, None

    if grammar_min_confidence is not None and grammar_min_confidence < MIN_GRAMMAR_WORD_CONFIDENCE:
        return False, None
    if grammar_confidence is not None and grammar_confidence < MIN_GRAMMAR_AVG_CONFIDENCE:
        return False, None

    gram_intent = _resolve_direct_intent(gram_clean, "voice")
    if gram_intent is None:
        return False, None

    if not _polarity_compatible(raw_text, gram_clean):
        return False, None

    # Protect high-confidence unrelated English utterances from getting coerced by grammar
    raw_min_conf = min((c for _, c in word_confidences), default=1.0)
    raw_looks_confident = (
        open_confidence is not None
        and open_confidence >= 0.80
        and raw_min_conf >= 0.75
    )
    overall_sim = phrase_phonetic_similarity(raw_text, gram_clean)
    if raw_looks_confident and raw_text.lower() != gram_clean.lower() and overall_sim < 0.75:
        return False, None

    # Require same command action context OR close overall phonetic alignment
    raw_ctx = _extract_context_tail(raw_text)
    gram_ctx = _extract_context_tail(gram_clean)
    if raw_ctx is not None and gram_ctx is not None:
        raw_group, raw_tail, anchor_words = raw_ctx
        gram_group, gram_tail, _ = gram_ctx
        if raw_group == gram_group:
            raw_lead = (raw_text.lower().split() or [""])[0]
            gram_lead = (gram_clean.lower().split() or [""])[0]
            min_anchor = 0.45 if raw_lead == gram_lead else MIN_ANCHOR_WORD_CONFIDENCE
            matching_anchor = [c for w, c in word_confidences if w in anchor_words]
            if matching_anchor and max(matching_anchor) < min_anchor:
                return False, None
            if phrase_phonetic_similarity(raw_tail, gram_tail) >= 0.35 or overall_sim >= 0.55:
                return True, gram_intent

    raw_tokens = re.findall(r"[a-z0-9]+", raw_text.lower())
    gram_tokens = re.findall(r"[a-z0-9]+", gram_clean.lower())
    if abs(len(raw_tokens) - len(gram_tokens)) <= 1 and overall_sim >= 0.65:
        return True, gram_intent

    return False, None


def _match_phonetic_vocabulary(
    raw_text: str,
    word_confidences: tuple[tuple[str, float], ...],
) -> tuple[str | None, str, tuple[str, ...]]:
    """
    Search CAP_AI_COMMAND_VOCAB for the closest same-context command phrase by phonetic
    similarity, returning (canonical_phrase, target_id, ambiguous_candidates).
    """
    ctx = _extract_context_tail(raw_text)
    if ctx is None:
        return None, "", ()
    raw_group, raw_tail, anchor_words = ctx
    if not _anchor_confidence_ok(word_confidences, anchor_words):
        return None, "", ()

    best_by_target: dict[str, tuple[float, str]] = {}
    for entry in CAP_AI_COMMAND_VOCAB:
        if entry.prefix_group != raw_group:
            continue
        if not _polarity_compatible(raw_text, entry.canonical_phrase):
            continue
        score = phrase_phonetic_similarity(raw_tail, entry.target_phrase)
        prev = best_by_target.get(entry.target_id)
        if prev is None or score > prev[0]:
            best_by_target[entry.target_id] = (score, entry.canonical_phrase)

    if not best_by_target:
        return None, "", ()

    ranked = sorted(
        ((score, tid, phrase) for tid, (score, phrase) in best_by_target.items()),
        reverse=True,
    )
    top_score, top_tid, top_phrase = ranked[0]
    if top_score < MIN_PHONETIC_TARGET_SIMILARITY:
        return None, "", ()

    if len(ranked) > 1 and (top_score - ranked[1][0]) < MIN_PHONETIC_MARGIN:
        ambiguous = tuple(phrase for _sc, _tid, phrase in ranked[:2])
        return None, "", ambiguous

    # Preserve leading polite/verb wording when swapping the target tail
    if raw_group == "launch":
        lead_match = re.match(
            r"^(\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:open|launch|start)\s+(?:the\s+)?)",
            raw_text,
            re.IGNORECASE,
        )
        if lead_match and top_tid in APPROVED_APPS:
            canonical_target = APPROVED_APPS[top_tid].aliases[0]
            if top_tid == "chrome":
                canonical_target = "Chrome"
            return f"{lead_match.group(1).strip()} {canonical_target}", top_tid, ()

    return top_phrase, top_tid, ()


def normalize_voice_command(
    text: str,
    *,
    confidence: float | None = None,
    word_confidences: tuple[tuple[str, float], ...] = (),
    alternatives: tuple[str, ...] = (),
    grammar_text: str = "",
    grammar_confidence: float | None = None,
    grammar_min_confidence: float | None = None,
) -> VoiceNormalizationResult:
    """
    Safely normalize voice transcripts using Vosk N-best alternatives, grammar corroboration,
    and context- + confidence-gated phonetic vocabulary matching.

    Never modifies blocked commands, never rewrites unrelated queries, preserves polarity
    ("on"/"off", "up"/"down"), and rejects low-confidence or ambiguous candidates.
    """
    raw_text = " ".join((text or "").strip().split())
    if _is_empty_or_unclear_input(raw_text):
        return VoiceNormalizationResult(
            raw_text=raw_text,
            normalized_text=raw_text,
            confidence=confidence,
            low_confidence_rejected=True,
        )

    if _BLOCKED_COMMAND_PATTERN.search(raw_text):
        return VoiceNormalizationResult(
            raw_text=raw_text,
            normalized_text=raw_text,
            confidence=confidence,
        )

    # Check whether grammar decoder gave a clean unambiguous candidate before confidence cutoff
    grammar_ok, gram_intent = _grammar_candidate_supported(
        raw_text,
        grammar_text,
        confidence,
        word_confidences,
        grammar_confidence,
        grammar_min_confidence,
    )

    if confidence is not None and confidence < MIN_VOICE_CONFIDENCE and not grammar_ok:
        return VoiceNormalizationResult(
            raw_text=raw_text,
            normalized_text=raw_text,
            confidence=confidence,
            low_confidence_rejected=True,
        )

    spoken_num_text = convert_spoken_numbers_for_brightness(raw_text)
    if confidence is None or confidence >= MIN_CORRECTION_CONFIDENCE:
        java_pat, java_repl, java_anchors, _ = _VOICE_PHRASE_CORRECTIONS[3]
        if java_pat.match(spoken_num_text) and _anchor_confidence_ok(word_confidences, java_anchors):
            corrected_search = " ".join(java_pat.sub(java_repl, spoken_num_text).split())
            return VoiceNormalizationResult(
                raw_text=raw_text,
                normalized_text=corrected_search,
                confidence=confidence,
                correction_applied=True,
                correction_reason="java_files_phonetic_phrase",
            )

    direct_intent = _resolve_direct_intent(spoken_num_text, "voice")

    # Inspect N-best lattice candidates for ambiguity or unambiguous command rescue
    resolved_alts: list[tuple[str, CommandIntent]] = []
    seen_keys: set[tuple[str, str | None, str | None]] = set()
    if direct_intent is not None:
        seen_keys.add(_intent_identity_key(direct_intent))

    for candidate in alternatives:
        cleaned_alt = convert_spoken_numbers_for_brightness(
            " ".join((candidate or "").strip().split())
        )
        if not cleaned_alt or cleaned_alt.lower() == spoken_num_text.lower():
            continue
        if _is_empty_or_unclear_input(cleaned_alt) or _BLOCKED_COMMAND_PATTERN.search(cleaned_alt):
            continue
        if not _polarity_compatible(raw_text, cleaned_alt):
            continue
        alt_intent = _resolve_direct_intent(cleaned_alt, "voice")
        if alt_intent is None:
            continue
        key = _intent_identity_key(alt_intent)
        if key not in seen_keys:
            seen_keys.add(key)
            resolved_alts.append((cleaned_alt, alt_intent))

    if direct_intent is not None:
        if resolved_alts and confidence is not None and confidence < 0.70:
            cands = tuple([spoken_num_text] + [c for c, _i in resolved_alts])
            return VoiceNormalizationResult(
                raw_text=raw_text,
                normalized_text=raw_text,
                confidence=confidence,
                ambiguous_candidates=cands,
            )
        was_num_converted = spoken_num_text != raw_text
        return VoiceNormalizationResult(
            raw_text=raw_text,
            normalized_text=spoken_num_text,
            confidence=confidence,
            correction_applied=was_num_converted,
            correction_reason="spoken_number" if was_num_converted else "",
        )

    # Require sufficient confidence (or strong grammar match) before rescuing unrecognized phrases
    if confidence is not None and confidence < MIN_CORRECTION_CONFIDENCE and not grammar_ok:
        return VoiceNormalizationResult(
            raw_text=raw_text,
            normalized_text=raw_text,
            confidence=confidence,
            low_confidence_rejected=True,
        )

    if len(resolved_alts) > 1:
        return VoiceNormalizationResult(
            raw_text=raw_text,
            normalized_text=raw_text,
            confidence=confidence,
            ambiguous_candidates=tuple(c for c, _i in resolved_alts),
        )

    if len(resolved_alts) == 1:
        alt_text, alt_intent = resolved_alts[0]
        if (
            alt_intent.requires_confirmation
            and confidence is not None
            and confidence < MIN_SENSITIVE_RESCUE_CONFIDENCE
            and not grammar_ok
        ):
            return VoiceNormalizationResult(
                raw_text=raw_text,
                normalized_text=raw_text,
                confidence=confidence,
                low_confidence_rejected=True,
            )
        return VoiceNormalizationResult(
            raw_text=raw_text,
            normalized_text=alt_text,
            confidence=confidence,
            correction_applied=True,
            correction_reason="nbest_alternative",
        )

    # Dual-pass Vosk command-grammar candidate (checked with safety + phonetic compatibility)
    if grammar_ok and gram_intent is not None:
        gram_clean = convert_spoken_numbers_for_brightness(" ".join(grammar_text.strip().split()))
        if (
            gram_intent.requires_confirmation
            and grammar_confidence is not None
            and grammar_confidence < MIN_SENSITIVE_RESCUE_CONFIDENCE
        ):
            return VoiceNormalizationResult(
                raw_text=raw_text,
                normalized_text=raw_text,
                confidence=confidence,
                low_confidence_rejected=True,
            )
        return VoiceNormalizationResult(
            raw_text=raw_text,
            normalized_text=gram_clean,
            confidence=confidence,
            correction_applied=True,
            correction_reason="vosk_command_grammar",
        )

    # Dynamic same-context phonetic matcher over the full CAP AI command vocabulary
    phonetic_match, _tid, ambiguous_phonetic = _match_phonetic_vocabulary(
        raw_text,
        word_confidences,
    )
    if ambiguous_phonetic:
        return VoiceNormalizationResult(
            raw_text=raw_text,
            normalized_text=raw_text,
            confidence=confidence,
            ambiguous_candidates=ambiguous_phonetic,
        )
    if phonetic_match is not None:
        phon_intent = _resolve_direct_intent(phonetic_match, "voice")
        if phon_intent is not None:
            if (
                phon_intent.requires_confirmation
                and confidence is not None
                and confidence < MIN_SENSITIVE_RESCUE_CONFIDENCE
            ):
                return VoiceNormalizationResult(
                    raw_text=raw_text,
                    normalized_text=raw_text,
                    confidence=confidence,
                    low_confidence_rejected=True,
                )
            return VoiceNormalizationResult(
                raw_text=raw_text,
                normalized_text=phonetic_match,
                confidence=confidence,
                correction_applied=True,
                correction_reason="phonetic_vocabulary",
            )

    # Anchored context+confidence fallback rules across raw and alternative phrases
    candidate_pool = [raw_text]
    for alt in alternatives:
        cleaned_alt = " ".join((alt or "").strip().split())
        if cleaned_alt and cleaned_alt.lower() not in {c.lower() for c in candidate_pool}:
            candidate_pool.append(cleaned_alt)

    for cand in candidate_pool:
        for pattern, repl, anchor_words, reason in _VOICE_PHRASE_CORRECTIONS:
            if not pattern.match(cand):
                continue
            if not _anchor_confidence_ok(word_confidences, anchor_words):
                return VoiceNormalizationResult(
                    raw_text=raw_text,
                    normalized_text=raw_text,
                    confidence=confidence,
                    low_confidence_rejected=True,
                )
            corrected = " ".join(pattern.sub(repl, cand).split())
            if _BLOCKED_COMMAND_PATTERN.search(corrected):
                continue
            corrected_intent = _resolve_direct_intent(corrected, "voice")
            if corrected_intent is not None:
                if (
                    corrected_intent.requires_confirmation
                    and confidence is not None
                    and confidence < MIN_SENSITIVE_RESCUE_CONFIDENCE
                ):
                    return VoiceNormalizationResult(
                        raw_text=raw_text,
                        normalized_text=raw_text,
                        confidence=confidence,
                        low_confidence_rejected=True,
                    )
                return VoiceNormalizationResult(
                    raw_text=raw_text,
                    normalized_text=corrected,
                    confidence=confidence,
                    correction_applied=True,
                    correction_reason=reason,
                )

    return VoiceNormalizationResult(
        raw_text=raw_text,
        normalized_text=raw_text,
        confidence=confidence,
    )


def recognize_command_intent(
    text: str,
    source: str = "text",
    *,
    confidence: float | None = None,
    word_confidences: tuple[tuple[str, float], ...] = (),
    alternatives: tuple[str, ...] = (),
    grammar_text: str = "",
    grammar_confidence: float | None = None,
    grammar_min_confidence: float | None = None,
) -> CommandIntent:
    """
    Recognize local user intent across File Search, App Control, and Laptop Automation.

    Always enforces strict allowlists and marks sensitive actions for user confirmation.
    Voice commands ("voice") for allowlisted applications execute immediately without
    confirmation, while sensitive laptop actions always require confirmation.
    """
    normalized_source = "voice" if source == "voice" else "text"
    cleaned = " ".join((text or "").strip().split())
    if _is_empty_or_unclear_input(cleaned):
        return CommandIntent(
            intent_type="unrecognized",
            reply=UNRECOGNIZED_COMMAND_REPLY,
            spoken_reply=SHORT_UNCLEAR_INPUT_SPOKEN,
            source=normalized_source,
            raw_transcript=cleaned,
            normalized_transcript=cleaned,
            confidence=confidence,
        )

    # 1. Explicit security blocklist check (must always happen before any voice normalization)
    if _BLOCKED_COMMAND_PATTERN.search(cleaned):
        return CommandIntent(
            intent_type="blocked",
            reply=BLOCKED_COMMAND_REPLY,
            spoken_reply=SHORT_UNSUPPORTED_SPOKEN,
            source=normalized_source,
            raw_transcript=cleaned,
            normalized_transcript=cleaned,
            confidence=confidence,
        )

    effective_text = cleaned
    was_normalized = False
    norm_reason = ""
    if normalized_source == "voice":
        norm = normalize_voice_command(
            cleaned,
            confidence=confidence,
            word_confidences=word_confidences,
            alternatives=alternatives,
            grammar_text=grammar_text,
            grammar_confidence=grammar_confidence,
            grammar_min_confidence=grammar_min_confidence,
        )
        if norm.low_confidence_rejected:
            return CommandIntent(
                intent_type="unrecognized",
                reply="Speech recognition confidence was too low to run safely. Please repeat your command.",
                spoken_reply=SHORT_UNCLEAR_INPUT_SPOKEN,
                source=normalized_source,
                raw_transcript=norm.raw_text,
                normalized_transcript=norm.raw_text,
                confidence=confidence,
            )
        if norm.ambiguous_candidates:
            return CommandIntent(
                intent_type="unrecognized",
                reply=(
                    f"Voice command '{norm.raw_text}' was ambiguous. "
                    "Please repeat your command clearly."
                ),
                spoken_reply=SHORT_UNCLEAR_INPUT_SPOKEN,
                source=normalized_source,
                raw_transcript=norm.raw_text,
                normalized_transcript=norm.raw_text,
                confidence=confidence,
                is_ambiguous=True,
            )
        effective_text = norm.normalized_text
        was_normalized = norm.correction_applied
        norm_reason = norm.correction_reason

    direct_intent = _resolve_direct_intent(effective_text, normalized_source)
    if direct_intent is not None:
        return replace(
            direct_intent,
            raw_transcript=cleaned,
            normalized_transcript=effective_text,
            confidence=confidence,
            was_normalized=was_normalized,
            normalization_reason=norm_reason,
        )

    return CommandIntent(
        intent_type="unrecognized",
        reply=UNRECOGNIZED_COMMAND_REPLY,
        spoken_reply=SHORT_UNRECOGNIZED_SPOKEN,
        source=normalized_source,
        raw_transcript=cleaned,
        normalized_transcript=effective_text,
        confidence=confidence,
        was_normalized=was_normalized,
        normalization_reason=norm_reason,
    )
