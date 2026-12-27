"""Safe parser for LRCLIB's Lyricsfile 1.0 word-synchronized format."""
from __future__ import annotations

import yaml


MAX_DOCUMENT_CHARS = 1_000_000
MAX_LINES = 20_000
MAX_WORDS_PER_LINE = 2_000


def parse_lyricsfile(source):
    """Return (line timestamps, word timings); reject malformed/unknown versions.

    Line timestamps are (seconds, text). Word timings are per-line lists of
    (text, start_seconds, end_seconds). No timing is guessed or synthesized.
    """
    if not isinstance(source, str):
        return [], []
    # Enforce the size cap before checking for blank content, including
    # whitespace-only input, so oversized payloads cannot bypass the limit.
    if len(source) > MAX_DOCUMENT_CHARS:
        raise ValueError("Lyricsfile exceeds the size limit")
    if not source.strip():
        return [], []

    try:
        document = yaml.safe_load(source)
    except yaml.YAMLError as exc:
        raise ValueError("Malformed Lyricsfile YAML") from exc
    if not isinstance(document, dict) or document.get("version") != "1.0":
        return [], []

    raw_lines = document.get("lines")
    if not isinstance(raw_lines, list) or len(raw_lines) > MAX_LINES:
        return [], []

    lines = []
    word_lines = []
    for item in raw_lines:
        if not isinstance(item, dict):
            continue
        text = item.get("text")
        start = item.get("start_ms")
        if not isinstance(text, str) or not isinstance(start, int) or isinstance(start, bool) or start < 0:
            continue

        lines.append((start / 1000.0, text))
        raw_words = item.get("words")
        parsed_words = []
        if isinstance(raw_words, list) and len(raw_words) <= MAX_WORDS_PER_LINE:
            for word in raw_words:
                if not isinstance(word, dict):
                    continue
                word_text = word.get("text")
                word_start = word.get("start_ms")
                word_end = word.get("end_ms")
                if (not isinstance(word_text, str)
                        or not isinstance(word_start, int)
                        or isinstance(word_start, bool)
                        or word_start < 0):
                    continue
                if word_end is not None and (
                    not isinstance(word_end, int)
                    or isinstance(word_end, bool)
                    or word_end < word_start
                ):
                    word_end = None
                parsed_words.append((
                    word_text,
                    word_start / 1000.0,
                    word_end / 1000.0 if word_end is not None else None,
                ))
        word_lines.append(parsed_words)

    paired = sorted(zip(lines, word_lines), key=lambda pair: pair[0][0])
    return [pair[0] for pair in paired], [pair[1] for pair in paired]
