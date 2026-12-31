"""Defensive TTML parser preserving line and word/syllable timing."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET


def _seconds(value):
    value = (value or "").strip()
    if not value:
        return None
    try:
        if value.endswith("ms"):
            return float(value[:-2]) / 1000.0
        if value.endswith("s"):
            return float(value[:-1])
        parts = value.split(":")
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        return float(value)
    except ValueError:
        return None


def _tag(node):
    return node.tag.rsplit("}", 1)[-1]


def parse_ttml_detailed(source):
    """Return (line tuples, word parts, sync level) from TTML."""
    if not source or len(source) > 2_000_000:
        return [], [], "none"
    try:
        root = ET.fromstring(source)
    except ET.ParseError:
        return [], [], "none"

    rows, all_parts = [], []
    has_parts = False
    for paragraph in root.iter():
        if _tag(paragraph) != "p":
            continue
        line_start = _seconds(paragraph.attrib.get("begin"))
        if line_start is None:
            continue

        text_pieces, parts = [], []
        for node in paragraph.iter():
            if _tag(node) not in {"span", "p"}:
                continue
            value = "".join(node.itertext()) if _tag(node) == "span" else ""
            if not value:
                continue
            begin = _seconds(node.attrib.get("begin"))
            end = _seconds(node.attrib.get("end"))
            if begin is not None and end is not None and end >= begin:
                parts.append((begin, end - begin, value))
                has_parts = True
            text_pieces.append(value)

        line_text = re.sub(r"\s+", " ", "".join(text_pieces)).strip()
        if line_text:
            rows.append((line_start, line_text))
            all_parts.append(parts)

    order = sorted(range(len(rows)), key=lambda i: rows[i][0])
    rows = [rows[i] for i in order]
    all_parts = [all_parts[i] for i in order]
    return rows, all_parts, "syllable" if has_parts else "line"


def parse_ttml(source):
    """Backward-compatible line-only TTML parser."""
    return parse_ttml_detailed(source)[0]
