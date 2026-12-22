"""Google Drive photo links: the admin pastes a share link, the app shows the image.

A share link (``/file/d/<id>/view``) opens an HTML page, not an image, so the file id is
extracted and turned into a direct image URL. The file must be shared "anyone with the link".
"""

import re
from urllib.parse import parse_qs, urlparse

_DRIVE_HOSTS = {"drive.google.com", "docs.google.com"}
_FILE_ID = re.compile(r"^[A-Za-z0-9_-]{10,}$")
_PATH_ID = re.compile(r"/file/d/([A-Za-z0-9_-]+)")


def extract_file_id(url: str) -> str | None:
    """Return the Drive file id from a share link, or None if the link is not a Drive file."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in _DRIVE_HOSTS:
        return None
    match = _PATH_ID.search(parsed.path)
    candidate = match.group(1) if match else parse_qs(parsed.query).get("id", [None])[0]
    if candidate and _FILE_ID.match(candidate):
        return candidate
    return None


def image_url(file_id: str, width: int = 1000) -> str:
    """Direct image URL for an <img> tag."""
    return f"https://drive.google.com/thumbnail?id={file_id}&sz=w{width}"


def photo_src(url: str, width: int = 1000) -> str | None:
    file_id = extract_file_id(url) if url else None
    return image_url(file_id, width) if file_id else None
