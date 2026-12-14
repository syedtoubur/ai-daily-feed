"""Parse RSS 2.0, RSS 1.0 (RDF) and Atom feeds with xml.etree.

Why not feedparser: it is a good library, but this tool aims for zero runtime
dependencies, and the three feed formats share a small, regular structure.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass


@dataclass
class FeedEntry:
    title: str
    link: str
    published: str | None
    summary: str
    author: str


def _local(tag: str) -> str:
    """'{http://www.w3.org/2005/Atom}entry' -> 'entry'."""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _child_text(el: ET.Element, *names: str) -> str:
    for child in el:
        if _local(child.tag) in names:
            text = "".join(child.itertext()).strip()
            if text:
                return text
    return ""


def _atom_link(entry: ET.Element) -> str:
    fallback = ""
    for child in entry:
        if _local(child.tag) != "link":
            continue
        href = child.get("href", "")
        rel = child.get("rel", "alternate")
        if rel == "alternate" and href:
            return href
        fallback = fallback or href
    return fallback


def parse_feed(data: bytes) -> list[FeedEntry]:
    root = ET.fromstring(data)
    entries: list[FeedEntry] = []
    for el in root.iter():
        name = _local(el.tag)
        if name == "item":  # RSS 2.0 and RSS 1.0
            link = _child_text(el, "link") or _child_text(el, "guid")
            entries.append(FeedEntry(
                title=_child_text(el, "title"),
                link=link,
                published=_child_text(el, "pubDate", "date", "published", "updated") or None,
                summary=_child_text(el, "description", "encoded", "summary"),
                author=_child_text(el, "creator", "author"),
            ))
        elif name == "entry":  # Atom
            author = ""
            for child in el:
                if _local(child.tag) == "author":
                    author = _child_text(child, "name")
            entries.append(FeedEntry(
                title=_child_text(el, "title"),
                link=_atom_link(el),
                published=_child_text(el, "published", "updated") or None,
                summary=_child_text(el, "summary", "content"),
                author=author,
            ))
    return [e for e in entries if e.title and e.link]
