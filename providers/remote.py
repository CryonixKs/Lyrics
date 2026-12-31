"""Public, documented HTTP lyrics providers."""
from __future__ import annotations

import requests

from .base import LyricsProvider, LyricsResult
from .lrclib import parse_lrc
from .ttml import parse_ttml, parse_ttml_detailed
from .qrc import parse_qrc_detailed


class BetterLyricsProvider(LyricsProvider):
    """Better Lyrics API; cached TTML results do not require an API key."""

    name = "BetterLyrics"
    BASE_URL = "https://api.betterlyrics.org"

    def __init__(self, timeout=10, api_key=None):
        self.timeout = timeout
        self.api_key = api_key

    def fetch(self, track):
        title = (getattr(track, "title", "") or "").strip()
        artist = (getattr(track, "artist", "") or "").strip()
        if not title or not artist:
            return LyricsResult(provider=self.name)
        params = {"s": title, "a": artist}
        album = (getattr(track, "album", "") or "").strip()
        duration = int(getattr(track, "duration", 0) or 0)
        if album:
            params["al"] = album
        if duration > 0:
            params["d"] = duration
        headers = {"User-Agent": "Lyrics/1.0 (open-source desktop lyrics client)"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        response = requests.get(
            self.BASE_URL + "/getLyrics",
            params=params,
            headers=headers,
            timeout=self.timeout,
        )
        if response.status_code == 404:
            return LyricsResult(provider=self.name)
        response.raise_for_status()
        payload = response.json()
        lines, parts, sync_level = parse_ttml_detailed(payload.get("ttml", ""))
        if not lines:
            return LyricsResult(provider=self.name)
        return LyricsResult(
            lines=lines,
            parts=parts,
            sync_level=sync_level,
            synced=True,
            found=True,
            provider=self.name,
            source_url="https://docs.betterlyrics.org/",
        )


class BetterLyricsKugouProvider(LyricsProvider):
    """KuGou line-synced endpoint documented by Better Lyrics API."""

    name = "KuGou"
    BASE_URL = "https://api.betterlyrics.org"

    def __init__(self, timeout=10):
        self.timeout = timeout

    def fetch(self, track):
        title = (getattr(track, "title", "") or "").strip()
        artist = (getattr(track, "artist", "") or "").strip()
        if not title or not artist:
            return LyricsResult(provider=self.name)
        params = {"s": title, "a": artist}
        album = (getattr(track, "album", "") or "").strip()
        duration = int(getattr(track, "duration", 0) or 0)
        if album:
            params["al"] = album
        if duration > 0:
            params["d"] = duration
        response = requests.get(
            self.BASE_URL + "/kugou/getLyrics",
            params=params,
            headers={"User-Agent": "Lyrics/1.0 (open-source desktop lyrics client)"},
            timeout=self.timeout,
        )
        if response.status_code == 404:
            return LyricsResult(provider=self.name)
        response.raise_for_status()
        payload = response.json()
        raw = payload.get("lyrics", "")
        lines = parse_lrc(raw)
        if not lines:
            # Some provider responses may contain untagged text.
            lines = [(0.0, line.strip()) for line in raw.splitlines() if line.strip()]
        return LyricsResult(
            lines=lines,
            synced=bool(parse_lrc(raw)),
            found=bool(lines),
            provider=self.name,
        )



def parse_qrc(source, title="", artist=""):
    """Backward-compatible line-only QRC parser."""
    return parse_qrc_detailed(source, title, artist)[0]


class BetterLyricsPortatoProvider(LyricsProvider):
    """QQ Music word-timed QRC, flattened to line starts for legacy UI."""

    name = "BetterLyrics Portato"
    BASE_URL = "https://api.betterlyrics.org"

    def __init__(self, timeout=10):
        self.timeout = timeout

    def fetch(self, track):
        title = (getattr(track, "title", "") or "").strip()
        artist = (getattr(track, "artist", "") or "").strip()
        if not title or not artist:
            return LyricsResult(provider=self.name)
        params = {"s": title, "a": artist}
        album = (getattr(track, "album", "") or "").strip()
        duration = int(getattr(track, "duration", 0) or 0)
        if album:
            params["al"] = album
        if duration > 0:
            params["d"] = duration
        response = requests.get(
            self.BASE_URL + "/qq/getLyrics",
            params=params,
            headers={"User-Agent": "Lyrics/1.0 (open-source desktop lyrics client)"},
            timeout=self.timeout,
        )
        if response.status_code == 404:
            return LyricsResult(provider=self.name)
        response.raise_for_status()
        payload = response.json()
        lines, parts = parse_qrc_detailed(payload.get("lyrics", ""), title, artist)
        return LyricsResult(
            lines=lines,
            parts=parts,
            sync_level="word" if any(parts) else "line",
            synced=bool(lines),
            found=bool(lines),
            provider=self.name,
            source_url="https://docs.betterlyrics.org/",
        )
