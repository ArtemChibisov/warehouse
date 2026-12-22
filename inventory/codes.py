"""Normalisation of hand-typed inventory codes.

The customer's sheet mixes Cyrillic and Latin look-alike letters (``11А`` vs ``11A``), stray
spaces (``WBDBL+ - 1``) and trailing dots (``CH-YLW-4...``). Every code is stored in one canonical
form so that search and sync compare like with like.
"""

import re

# Cyrillic letters that look like Latin ones, after upper-casing.
_LOOKALIKES = str.maketrans("АВСЕНКМОРТХУ", "ABCEHKMOPTXY")
_CYRILLIC = re.compile(r"[\u0400-\u04FF]")
_SPACES_AROUND_DASH = re.compile(r"\s*-\s*")
_MULTISPACE = re.compile(r"\s+")
_TRAILING_DOTS = re.compile(r"(\.\.\.|…)+$")


def _has_only_lookalike_cyrillic(code: str) -> bool:
    return all(ch in "АВСЕНКМОРТХУ" for ch in _CYRILLIC.findall(code))


def normalize_code(raw: str | None) -> str:
    """Return the canonical form of a code; empty string for empty input.

    Look-alike Cyrillic letters become Latin only when the code has no other Cyrillic letters:
    a code such as ``ОГ-12`` (fire extinguishers) is Cyrillic by design and stays as is.
    """
    if raw is None:
        return ""
    # Each step can expose work for another (dropping "..." can leave a trailing " ..." or "- "),
    # so repeat until the code stops changing: the result must be a fixed point.
    code, previous = raw, None
    while code != previous:
        previous = code
        code = _MULTISPACE.sub(" ", code).strip().upper()
        code = _TRAILING_DOTS.sub("", code).rstrip()
        code = _SPACES_AROUND_DASH.sub("-", code)
        if _has_only_lookalike_cyrillic(code):
            code = code.translate(_LOOKALIKES)
    return code


def split_code(code: str, room_prefixes: list[str]) -> tuple[str | None, str]:
    """Split a normalised code into (room prefix, rest) using the longest matching prefix.

    A prefix matches when the code equals it or continues with ``-``. Returns ``(None, code)``
    when no prefix matches.
    """
    best = None
    for prefix in room_prefixes:
        if (code == prefix or code.startswith(prefix + "-")) and (
            best is None or len(prefix) > len(best)
        ):
            best = prefix
    if best is None:
        return None, code
    return best, code[len(best) :].lstrip("-")
