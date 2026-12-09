"""File categories: which folder each file type is filed into."""

from __future__ import annotations

import json
from pathlib import Path

DEFAULT_CATEGORIES: dict[str, list[str]] = {
    "Images": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".tif", ".webp",
               ".heic", ".heif", ".svg", ".ico", ".raw", ".cr2", ".nef", ".arw", ".dng"],
    "Design": [".psd", ".ai", ".indd", ".xd", ".fig", ".sketch", ".aep", ".prproj",
               ".blend", ".c4d", ".eps", ".afdesign", ".afphoto"],
    "Videos": [".mp4", ".mov", ".avi", ".mkv", ".wmv", ".flv", ".webm", ".m4v",
               ".mpg", ".mpeg", ".3gp", ".mts", ".m2ts"],
    "Audio": [".mp3", ".wav", ".aac", ".flac", ".ogg", ".m4a", ".wma", ".aiff", ".aif",
              ".mid", ".midi"],
    "Documents": [".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".pages",
                  ".epub", ".mobi"],
    "Spreadsheets": [".xls", ".xlsx", ".ods", ".csv", ".tsv", ".numbers"],
    "Presentations": [".ppt", ".pptx", ".odp", ".key"],
    "Archives": [".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz"],
    "Installers": [".dmg", ".pkg", ".exe", ".msi", ".deb", ".rpm", ".appimage", ".apk",
                   ".iso"],
    "Code": [".py", ".js", ".ts", ".html", ".css", ".json", ".xml", ".yml", ".yaml",
             ".sh", ".bat", ".ps1", ".java", ".c", ".cpp", ".h", ".go", ".rs", ".rb",
             ".php", ".sql", ".ipynb"],
    "Fonts": [".ttf", ".otf", ".woff", ".woff2"],
}

OTHER = "Other"

# Files still downloading (or abandoned mid-download). Never touched.
PARTIAL_SUFFIXES = {".crdownload", ".part", ".partial", ".download", ".tmp", ".opdownload"}

# System clutter that should never be filed.
IGNORED_NAMES = {".DS_Store", "desktop.ini", "Thumbs.db", ".localized"}


def load_categories(config_path: Path | None) -> dict[str, list[str]]:
    """Return the category map, merged with a user JSON config if given.

    Config format: {"categories": {"Receipts": [".pdf"], "Images": [".png"]}}
    A category listed in the config replaces the default list for that name,
    and an extension can only belong to one category (the config wins).
    """
    categories = {k: list(v) for k, v in DEFAULT_CATEGORIES.items()}
    if config_path is None:
        return categories
    data = json.loads(Path(config_path).read_text(encoding="utf-8"))
    custom = data.get("categories", {})
    custom_exts = {e.lower() for exts in custom.values() for e in exts}
    for name in categories:
        categories[name] = [e for e in categories[name] if e not in custom_exts]
    for name, exts in custom.items():
        categories[name] = [e.lower() if e.startswith(".") else "." + e.lower() for e in exts]
    return categories


def category_for(path: Path, categories: dict[str, list[str]]) -> str:
    suffix = path.suffix.lower()
    for name, exts in categories.items():
        if suffix in exts:
            return name
    return OTHER


def is_partial(path: Path) -> bool:
    return path.suffix.lower() in PARTIAL_SUFFIXES


def is_ignored(path: Path) -> bool:
    return path.name in IGNORED_NAMES or path.name.startswith(".")
