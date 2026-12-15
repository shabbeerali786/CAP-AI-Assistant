"""Local file search engine and threaded worker for CAP AI Phase 2."""

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
from typing import Iterable

from PySide6.QtCore import QThread, Signal

MAX_SEARCH_RESULTS = 50
SKIP_DIR_NAMES = frozenset({".git", ".venv", "venv", "__pycache__", "node_modules", ".idea", ".vscode"})

# Natural-language file type aliases mapped to extensions
FILE_TYPE_EXTENSIONS: dict[str, tuple[str, ...]] = {
    "java": (".java",),
    "python": (".py",),
    "py": (".py",),
    "pdf": (".pdf",),
    "word": (".docx", ".doc"),
    "docx": (".docx",),
    "excel": (".xlsx", ".xls"),
    "xlsx": (".xlsx",),
    "spreadsheet": (".xlsx", ".xls", ".csv"),
    "text": (".txt",),
    "txt": (".txt",),
    "markdown": (".md",),
    "md": (".md",),
    "json": (".json",),
    "csv": (".csv",),
}

# Words stripped when extracting filename/folder keywords
STOP_WORDS = frozenset({
    "a", "all", "an", "can", "called", "directory", "doc", "docs", "document",
    "documents", "file", "files", "find", "folder", "folders", "for", "from",
    "get", "i", "in", "inside", "is", "it", "locate", "look", "looking", "me",
    "my", "named", "of", "on", "please", "search", "searching", "show", "the",
    "to", "where", "with",
})

SEARCH_TRIGGER_PATTERNS = (
    re.compile(r"^\s*(?:find|search|locate|look\s+for|show\s+me|list)\b", re.IGNORECASE),
    re.compile(r"\b(?:find|search|locate|look\s+for)\s+(?:my|the|all|for|files?|folders?|projects?)\b", re.IGNORECASE),
    re.compile(r"\b(?:files?|folders?|projects?)\s+in\s+(?:desktop|documents|downloads)\b", re.IGNORECASE),
)

LOCATION_ALIASES = {
    "desktop": "Desktop",
    "documents": "Documents",
    "downloads": "Downloads",
}


@dataclass(frozen=True)
class SearchQuery:
    """Structured representation of a parsed natural-language search command."""

    raw_text: str
    keywords: tuple[str, ...] = ()
    extensions: tuple[str, ...] = ()
    folder_scope: str | None = None
    include_folders: bool = True
    match_extension_or_keyword: bool = False


@dataclass(frozen=True)
class FileSearchResult:
    """Single matched file or folder returned by the search engine."""

    name: str
    path: Path
    folder: str
    file_type: str
    is_dir: bool = False


@dataclass
class SearchResponse:
    """Aggregated outcome of a file search run."""

    query: SearchQuery
    results: list[FileSearchResult] = field(default_factory=list)
    scanned_items: int = 0
    skipped_folders: int = 0
    truncated: bool = False
    error_message: str = ""


def get_default_approved_folders() -> list[Path]:
    """Return the default approved Windows user directories."""
    home = Path.home()
    defaults = [home / "Desktop", home / "Documents", home / "Downloads"]
    return [folder for folder in defaults if folder.exists() and folder.is_dir()]


def is_path_approved(target_path: Path, approved_roots: Iterable[Path]) -> bool:
    """Verify that target_path resolves inside at least one approved root directory."""
    try:
        resolved_target = target_path.resolve(strict=False)
    except OSError:
        return False

    for root in approved_roots:
        try:
            resolved_root = root.resolve(strict=False)
            if resolved_target == resolved_root or resolved_target.is_relative_to(resolved_root):
                return True
        except OSError:
            continue
    return False


def open_approved_file(target_path: Path, approved_roots: Iterable[Path]) -> tuple[bool, str]:
    """
    Open a single user-selected path with the Windows default application.

    Returns (success, message). Validates that the path belongs to an approved
    root directory and never invokes shell/terminal commands.
    """
    if not is_path_approved(target_path, approved_roots):
        return False, "Access denied: the selected item is outside approved search folders."

    try:
        resolved = target_path.resolve(strict=True)
    except OSError as exc:
        return False, f"Unable to access selected item: {exc}"

    try:
        os.startfile(str(resolved))  # Windows ShellExecute; no terminal command execution
        return True, f"Opened {resolved.name}"
    except OSError as exc:
        return False, f"Could not open '{resolved.name}': {exc}"


def parse_search_query(text: str) -> SearchQuery | None:
    """
    Detect whether a user message is a file-search request and extract filters.

    Returns None when the message is not recognized as a file-search command.
    """
    cleaned = text.strip()
    if not cleaned:
        return None

    if not any(pattern.search(cleaned) for pattern in SEARCH_TRIGGER_PATTERNS):
        return None

    lowered = cleaned.lower()

    # Detect explicit location scope like "in Downloads" or "in Documents"
    folder_scope: str | None = None
    in_loc_match = re.search(r"\b(?:in|inside|from)\s+([a-zA-Z0-9_\-\s]+?)\s*[.!?]*$", lowered)
    text_for_tokens = lowered
    if in_loc_match:
        candidate_loc = in_loc_match.group(1).strip()
        if candidate_loc in LOCATION_ALIASES:
            folder_scope = LOCATION_ALIASES[candidate_loc]
            text_for_tokens = lowered[: in_loc_match.start()].strip()
        elif candidate_loc:
            folder_scope = candidate_loc
            text_for_tokens = lowered[: in_loc_match.start()].strip()

    # Extract explicit dot-extensions like ".java" or ".py"
    extensions: list[str] = []
    explicit_exts = re.findall(r"(?<![\w])(\.[a-z0-9]{1,8})\b", text_for_tokens)
    for ext in explicit_exts:
        if ext not in extensions:
            extensions.append(ext)
        text_for_tokens = text_for_tokens.replace(ext, " ")

    raw_tokens = re.findall(r"[a-z0-9_\-]+", text_for_tokens)
    keywords: list[str] = []
    has_project_or_folder_hint = any(
        tok in ("project", "projects", "folder", "folders", "directory")
        for tok in raw_tokens
    )
    has_file_word = any(tok in ("file", "files") for tok in raw_tokens)

    for token in raw_tokens:
        if token in FILE_TYPE_EXTENSIONS and (has_file_word or has_project_or_folder_hint or len(raw_tokens) <= 4):
            for ext in FILE_TYPE_EXTENSIONS[token]:
                if ext not in extensions:
                    extensions.append(ext)
            # For queries like "Find my Java project", match either .java files or *java* folders/files
            if has_project_or_folder_hint and token not in keywords:
                keywords.append(token)
            continue

        if token in STOP_WORDS or token == "project" or token == "projects":
            continue
        if token not in keywords:
            keywords.append(token)

    return SearchQuery(
        raw_text=cleaned,
        keywords=tuple(keywords),
        extensions=tuple(extensions),
        folder_scope=folder_scope,
        include_folders=not has_file_word or has_project_or_folder_hint or not extensions,
        match_extension_or_keyword=has_project_or_folder_hint and bool(extensions and keywords),
    )


def _format_file_type(path: Path, is_dir: bool) -> str:
    if is_dir:
        return "Folder"
    suffix = path.suffix.lstrip(".").upper()
    return f"{suffix} File" if suffix else "File"


def _matches_query(entry_path: Path, is_dir: bool, query: SearchQuery) -> bool:
    name_lower = entry_path.name.lower()

    if is_dir and not query.include_folders:
        return False

    ext_match = False
    if query.extensions:
        ext_match = (not is_dir) and (entry_path.suffix.lower() in query.extensions)

    kw_match = False
    if query.keywords:
        kw_match = all(kw in name_lower for kw in query.keywords)

    if query.match_extension_or_keyword:
        return ext_match or kw_match

    if query.extensions and query.keywords:
        return ext_match and kw_match
    if query.extensions:
        return ext_match
    if query.keywords:
        return kw_match

    # Query scoped purely to a folder (e.g., "Find files in Downloads")
    return not is_dir


def _resolve_search_roots(approved_roots: list[Path], folder_scope: str | None) -> list[Path]:
    """Filter approved roots when the query targets a specific folder name."""
    valid_roots = [p for p in approved_roots if p.exists() and p.is_dir()]
    if not folder_scope:
        return valid_roots

    scope_lower = folder_scope.lower()
    direct_matches = [p for p in valid_roots if p.name.lower() == scope_lower]
    if direct_matches:
        return direct_matches

    partial_matches = [p for p in valid_roots if scope_lower in p.name.lower()]
    if partial_matches:
        return partial_matches

    # Also check immediate subdirectories of approved roots for matching folder scope
    sub_matches: list[Path] = []
    for root in valid_roots:
        try:
            for child in root.iterdir():
                if child.is_dir() and not child.is_symlink() and scope_lower in child.name.lower():
                    if is_path_approved(child, valid_roots):
                        sub_matches.append(child)
        except (PermissionError, OSError):
            continue
    return sub_matches


def search_files(
    query: SearchQuery,
    approved_roots: list[Path],
    max_results: int = MAX_SEARCH_RESULTS,
    progress_callback=None,
    is_cancelled=None,
) -> SearchResponse:
    """
    Search approved user folders safely using pathlib.

    Handles inaccessible folders without crashing, skips symlinks and heavy cache
    directories, caps excessive results, and supports cancellation and progress reporting.
    """
    response = SearchResponse(query=query)
    roots = _resolve_search_roots(approved_roots, query.folder_scope)

    if not roots:
        return response

    stack: list[Path] = list(reversed(roots))
    seen_dirs: set[Path] = set()

    while stack:
        if is_cancelled and is_cancelled():
            break

        current_dir = stack.pop()
        try:
            resolved_dir = current_dir.resolve(strict=False)
        except OSError:
            response.skipped_folders += 1
            continue

        if resolved_dir in seen_dirs:
            continue
        seen_dirs.add(resolved_dir)

        if not is_path_approved(resolved_dir, approved_roots):
            continue

        try:
            entries = list(current_dir.iterdir())
        except (PermissionError, OSError):
            response.skipped_folders += 1
            continue

        for entry in entries:
            if is_cancelled and is_cancelled():
                break

            try:
                if entry.is_symlink():
                    continue
                is_dir = entry.is_dir()
            except (PermissionError, OSError):
                response.skipped_folders += 1
                continue

            response.scanned_items += 1
            if progress_callback and response.scanned_items % 75 == 0:
                progress_callback(response.scanned_items, current_dir.name or str(current_dir))

            if _matches_query(entry, is_dir, query):
                try:
                    parent_label = str(entry.parent)
                except OSError:
                    parent_label = str(current_dir)

                response.results.append(
                    FileSearchResult(
                        name=entry.name,
                        path=entry,
                        folder=parent_label,
                        file_type=_format_file_type(entry, is_dir),
                        is_dir=is_dir,
                    )
                )
                if len(response.results) >= max_results:
                    response.truncated = True
                    return response

            if is_dir and entry.name not in SKIP_DIR_NAMES:
                stack.append(entry)

    return response


class FileSearchWorker(QThread):
    """Background QThread running file searches without freezing the PySide6 UI."""

    progress_updated = Signal(int, str)
    search_finished = Signal(object)

    def __init__(
        self,
        query: SearchQuery,
        approved_roots: list[Path],
        max_results: int = MAX_SEARCH_RESULTS,
        parent=None,
    ):
        super().__init__(parent)
        self.query = query
        self.approved_roots = list(approved_roots)
        self.max_results = max_results
        self._cancelled = False

    def cancel(self) -> None:
        """Request cooperative cancellation of the background search."""
        self._cancelled = True

    def run(self) -> None:
        try:
            response = search_files(
                query=self.query,
                approved_roots=self.approved_roots,
                max_results=self.max_results,
                progress_callback=self.progress_updated.emit,
                is_cancelled=lambda: self._cancelled,
            )
        except Exception as exc:  # Defensive fallback so thread never crashes app
            response = SearchResponse(
                query=self.query,
                error_message=f"Search encountered an unexpected error: {exc}",
            )
        self.search_finished.emit(response)
