"""QQ QRC parser retaining word-level timing, even when XML normalizes newlines."""
import html
import re
import xml.etree.ElementTree as ET


def parse_qrc_detailed(source, title="", artist=""):
    if not source or len(source) > 2_000_000:
        return [], []
    try:
        root = ET.fromstring(source)
        source = next(
            (node.attrib.get("LyricContent", "") for node in root.iter()
             if node.tag.rsplit("}", 1)[-1] == "Lyric_1"),
            "",
        )
    except ET.ParseError:
        match = re.search(r'LyricContent="(.*?)"', source, re.DOTALL)
        if match:
            source = match.group(1)
    source = html.unescape(source)

    rows, all_parts = [], []
    # XML parsers normalize literal newlines inside attributes to spaces.
    # Match timestamp blocks globally instead of relying on splitlines().
    blocks = re.finditer(
        r"\[(\d+),(\d+)\](.*?)(?=\[\d+,\d+\]|$)",
        source,
        re.DOTALL,
    )
    for header in blocks:
        line_start, rest = int(header.group(1)), header.group(3)
        tokens = list(re.finditer(r"\((\d+),(\d+)\)", rest))
        words, parts = [], []
        for index, token in enumerate(tokens):
            end = tokens[index + 1].start() if index + 1 < len(tokens) else len(rest)
            word = rest[token.end():end]
            if word:
                offset, duration = int(token.group(1)), int(token.group(2))
                parts.append(((line_start + offset) / 1000, duration / 1000, word))
                words.append(word)
        if not words and rest.strip():
            words.append(rest.strip())
        line = "".join(words).strip()
        normalized = re.sub(r"[^a-z0-9]", "", line.lower())
        if not line:
            continue
        if title and normalized == re.sub(r"[^a-z0-9]", "", title.lower()):
            continue
        if artist and normalized == re.sub(r"[^a-z0-9]", "", artist.lower()):
            continue
        if parts:
            start, duration, final_word = parts[-1]
            parts[-1] = (start, duration, final_word.rstrip())
        rows.append((line_start / 1000, line))
        all_parts.append(parts)

    order = sorted(range(len(rows)), key=lambda i: rows[i][0])
    return [rows[i] for i in order], [all_parts[i] for i in order]
