"""BiniLyrics provider based on the public Braccato provider contract."""
from __future__ import annotations

import requests

from .base import LyricsProvider, LyricsResult
from .ttml import parse_ttml_detailed


class BiniLyricsProvider(LyricsProvider):
    name = "BiniLyrics"
    BASE_URL = "https://lyrics-api.binimum.org/"

    def __init__(self, timeout=10):
        self.timeout = timeout

    def fetch(self, track):
        title = (getattr(track, "title", "") or "").strip()
        artist = (getattr(track, "artist", "") or "").strip()
        if not title or not artist:
            return LyricsResult(provider=self.name)
        params = {
            "track": title,
            "artist": artist,
            "duration": str(round(float(getattr(track, "duration", 0) or 0))),
        }
        album = (getattr(track, "album", "") or "").strip()
        if album:
            params["album"] = album
        response = requests.get(self.BASE_URL, params=params, timeout=self.timeout)
        if response.status_code == 404:
            return LyricsResult(provider=self.name)
        response.raise_for_status()
        results = response.json().get("results") or []
        selected = next((item for item in results if item.get("lyricsUrl")), None)
        if not selected:
            return LyricsResult(provider=self.name)
        lyric_response = requests.get(selected["lyricsUrl"], timeout=self.timeout)
        if lyric_response.status_code == 404:
            return LyricsResult(provider=self.name)
        lyric_response.raise_for_status()
        lines, parts, sync_level = parse_ttml_detailed(lyric_response.text)
        return LyricsResult(
            lines=lines,
            parts=parts,
            sync_level=sync_level,
            synced=bool(lines),
            found=bool(lines),
            provider=self.name,
            source_url=self.BASE_URL,
        )
