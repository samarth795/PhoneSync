"""Filename templates for cable saves and Wi-Fi receives.

A template renders the *stem* of the saved filename; the extension of the
produced file is always kept (so format=both shares one stem across the
original and the JPG). Tokens:

    {original}  original stem, e.g. IMG_0001
    {date}      photo date, YYYY-MM-DD
    {time}      photo time, HHMMSS
    {index}     1-based position, zero-padded to 3 (001, 002, ...)

Any other text is literal, e.g. "Trip {date} {index}". Unknown tokens and
unbalanced braces are rejected (ValueError -> HTTP 422 at the API layer).
The rendered stem is sanitized for Windows (``<>:"/\\|?*`` and control
characters become ``_``, trailing dots/spaces are stripped) and capped at
120 characters. Collision suffixes ("name (1).JPG" / "name_1.JPG") are
applied afterwards by the save/upload services, unchanged.
"""

from __future__ import annotations

import posixpath
import re
from datetime import datetime

DEFAULT_TEMPLATE = "{original}"
MAX_STEM_CHARS = 120
TOKENS = ("original", "date", "time", "index")

_TOKEN_RE = re.compile(r"\{([^{}]*)\}")
_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')


def validate_filename_template(template: object) -> str:
    """Return the template unchanged, or raise ValueError (API -> 422)."""
    if not isinstance(template, str) or not template.strip():
        raise ValueError("Filename template must be a non-empty string.")
    seen: list[str] = []
    pos = 0
    for match in _TOKEN_RE.finditer(template):
        literal = template[pos : match.start()]
        if "{" in literal or "}" in literal:
            raise ValueError("Filename template has unbalanced braces.")
        token = match.group(1)
        if token not in TOKENS:
            raise ValueError(
                f"Unknown filename template token {{{token}}}. "
                f"Use one of: {', '.join('{' + t + '}' for t in TOKENS)}."
            )
        seen.append(token)
        pos = match.end()
    tail = template[pos:]
    if "{" in tail or "}" in tail:
        raise ValueError("Filename template has unbalanced braces.")
    return template


def sanitize_stem(stem: str) -> str:
    """Windows-safe stem: illegal/control chars -> '_', capped at 120."""
    cleaned = _ILLEGAL.sub("_", stem).strip()
    cleaned = cleaned.rstrip(". ")
    if len(cleaned) > MAX_STEM_CHARS:
        cleaned = cleaned[:MAX_STEM_CHARS].rstrip(". ")
    # A stem of only dots/spaces (or empty) is not a usable filename.
    if not cleaned.strip(". "):
        return "file"
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]",cleaned.split(".")[0],re.I):
        cleaned="_"+cleaned
    return cleaned


def render_stem(
    template: str,
    original_stem: str,
    *,
    when: datetime | None = None,
    index: int = 1,
) -> str:
    """Render + sanitize the stem for one file."""
    validate_filename_template(template)
    moment = when.astimezone() if when is not None else datetime.now().astimezone()
    values = {
        "original": original_stem,
        "date": moment.strftime("%Y-%m-%d"),
        "time": moment.strftime("%H%M%S"),
        "index": f"{max(int(index), 1):03d}",
    }
    rendered = _TOKEN_RE.sub(lambda m: values[m.group(1)], template)
    return sanitize_stem(rendered)


def render_filename(
    template: str,
    original_name: str,
    *,
    when: datetime | None = None,
    index: int = 1,
) -> str:
    """Apply the template to a filename, keeping its extension as-is."""
    stem, dot, ext = original_name.rpartition(".")
    if not dot or not stem:
        stem, ext = original_name, ""
    rendered = render_stem(template, stem, when=when, index=index)
    return f"{rendered}.{ext}" if ext else rendered


def split_name(name: str) -> tuple[str, str]:
    """(stem, extension-with-dot) for a POSIX-style media name."""
    stem, ext = posixpath.splitext(name)
    return stem, ext
