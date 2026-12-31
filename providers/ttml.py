"""Small, defensive TTML parser for line-level rendering.

The current Lyrics renderer consumes (seconds, text) pairs. This parser keeps
that contract while preserving the timing of each TTML paragraph. Word-level
timing can be added to LyricsResult without changing this provider's HTTP layer.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET


def _seconds(value):
    value = (value or "").strip()
    if not value:
        return None
    if value.endswith("ms"):
        return float(value[:-2]) / 1000.0
    if value.endswith("s") and not value.endswith("ms"):
        return float(value[:-1])
    parts = value.split(":")
    try:
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        return float(value)
    except ValueError:
        return None


def parse_ttml(source):
    if not source or len(source) > 2_000_000:
        return []
    try:
        root = ET.fromstring(source)
    except ET.ParseError:
        return []

    rows = []
    for paragraph in root.iter():
        if paragraph.tag.rsplit("}", 1)[-1] != "p":
            continue
        begin = _seconds(paragraph.attrib.get("begin"))
        if begin is None:
            continue
        pieces = []
        for node in paragraph.iter():
            if node.text:
                pieces.append(node.text)
            if node.tail:
                pieces.append(node.tail)
        text = re.sub(r"\\s+", " ", "".join(pieces)).strip()
        if text:
            rows.append((begin, text))
    return sorted(rows)
