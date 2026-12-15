"""Small readers shared by the feed-based boards (Teamtailor, Personio, JSON-LD sitemaps).

External content is untrusted: an XML document declaring a DOCTYPE (where entity tricks
live) or larger than `MAX_XML_BYTES` is refused before it is parsed, and nothing in it is
ever executed. The bundled expat also caps entity expansion on its own.
"""
import calendar
import email.utils
import hashlib
import xml.etree.ElementTree as ET
from datetime import UTC, datetime

MAX_XML_BYTES = 8_000_000


def parse_xml(content: bytes) -> ET.Element:
    """The document's root; ValueError when it is not XML this module accepts."""
    if len(content) > MAX_XML_BYTES:
        raise ValueError("XML document too large")
    head = content[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in content.lower():
        raise ValueError("XML with a DOCTYPE is refused")
    try:
        return ET.fromstring(content)
    except ET.ParseError as exc:
        raise ValueError(f"not XML: {exc}") from None


def local(tag: str) -> str:
    """`{namespace}name` → `name`."""
    return tag.rsplit("}", 1)[-1]


def child_text(element: ET.Element, name: str) -> str:
    """The text of the first direct child named `name` (any namespace), "" when none."""
    for child in element:
        if local(child.tag) == name:
            return (child.text or "").strip()
    return ""


def children(element: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in element if local(child.tag) == name]


def rfc822_iso(value: str) -> str | None:
    """`Fri, 04 Dec 2026 22:43:09 +0100` → ISO 8601 in UTC, None when unreadable."""
    try:
        parsed = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return datetime.fromtimestamp(calendar.timegm(parsed.utctimetuple()), tz=UTC).isoformat()


def url_id(url: str) -> str:
    """A short stable id for a posting known by its URL only (no `/`, the tracking key)."""
    return hashlib.sha1(url.strip().encode("utf-8")).hexdigest()[:16]


__all__ = ["MAX_XML_BYTES", "child_text", "children", "local", "parse_xml", "rfc822_iso",
           "url_id"]
