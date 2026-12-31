"""LyricsPlus / KPOE API provider with mirror failover and word timing."""
from __future__ import annotations

import requests

from .base import LyricsProvider, LyricsResult


class LyricsPlusProvider(LyricsProvider):
    name = "LyricsPlus"
    BASE_URLS = (
        "https://lyricsplus.binimum.org",
        "https://lyricsplus.atomix.one",
        "https://lyricsplus-seven.vercel.app",
        "https://lyricsplus.prjktla.workers.dev",
        "https://lyrics-plus-backend.vercel.app",
    )
    SOURCES = "apple,lyricsplus,musixmatch,spotify,musixmatch-word"

    def __init__(self, timeout=8, base_urls=None, session=None):
        self.timeout = timeout
        self.base_urls = tuple(
            str(url).rstrip("/") for url in (base_urls or self.BASE_URLS)
        )
        self.session = session or requests

    @staticmethod
    def _number(value):
        try:
            number = float(value)
            return number if number >= 0 else None
        except (TypeError, ValueError):
            return None

    @classmethod
    def parse_payload(cls, payload):
        if not isinstance(payload, dict) or payload.get("type") not in {"Word", "Line"}:
            return [], [], "none"
        raw = payload.get("lyrics")
        if not isinstance(raw, list):
            return [], [], "none"

        rows, all_parts = [], []
        for item in raw:
            if not isinstance(item, dict):
                continue
            start_ms = cls._number(item.get("time"))
            text = item.get("text")
            if start_ms is None or not isinstance(text, str) or not text.strip():
                continue
            duration_ms = cls._number(item.get("duration"))
            parts = []
            syllabus = item.get("syllabus")
            if isinstance(syllabus, list):
                for word in syllabus:
                    if not isinstance(word, dict):
                        continue
                    word_start = cls._number(word.get("time"))
                    word_duration = cls._number(word.get("duration"))
                    word_text = word.get("text")
                    if (word_start is not None and word_duration is not None
                            and isinstance(word_text, str) and word_text):
                        parts.append((word_start / 1000, word_duration / 1000, word_text))
            rows.append((start_ms / 1000, text.strip()))
            if parts:
                all_parts.append(parts)
            else:
                all_parts.append([])
        if not rows:
            return [], [], "none"
        level = "word" if any(all_parts) or payload.get("type") == "Word" else "line"
        return rows, all_parts, level

    def fetch(self, track):
        title = (getattr(track, "title", "") or "").strip()
        artist = (getattr(track, "artist", "") or "").strip()
        if not title or not artist:
            return LyricsResult(provider=self.name)

        params = {
            "title": title,
            "artist": artist,
            "source": self.SOURCES,
        }
        album = (getattr(track, "album", "") or "").strip()
        duration = self._number(getattr(track, "duration", 0))
        if album:
            params["album"] = album
        if duration:
            params["duration"] = round(duration)

        errors = []
        for base_url in self.base_urls:
            try:
                response = self.session.get(
                    base_url + "/v2/lyrics/get",
                    params=params,
                    headers={"User-Agent": "Lyrics/1.0 (open-source desktop lyrics client)"},
                    timeout=self.timeout,
                )
                if response.status_code == 404:
                    continue
                response.raise_for_status()
                payload = response.json()
                lines, parts, level = self.parse_payload(payload)
                if not lines:
                    continue
                metadata = payload.get("metadata") or {}
                source = metadata.get("source", "LyricsPlus")
                return LyricsResult(
                    lines=lines,
                    parts=parts,
                    sync_level=level,
                    synced=True,
                    found=True,
                    provider=self.name,
                    attribution=f"LyricsPlus · {source}",
                    source_url=base_url,
                )
            except (requests.RequestException, ValueError, TypeError) as exc:
                errors.append(exc)
                continue
        # A mirror outage or a miss is not fatal: the manager tries the next provider.
        return LyricsResult(provider=self.name, message="LyricsPlus: sin resultados")
