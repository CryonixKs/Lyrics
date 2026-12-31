"""Unison community lyrics provider with mandatory contributor attribution."""
from __future__ import annotations

import requests

from .base import LyricsProvider, LyricsResult
from .lrclib import parse_lrc
from .ttml import parse_ttml_detailed


class UnisonProvider(LyricsProvider):
    name = "Unison"
    BASE_URL = "https://unison.betterlyrics.org/lyrics"
    SOURCE_BASE = "https://unison.betterlyrics.org"

    def __init__(self, timeout=10):
        self.timeout = timeout

    def fetch(self, track):
        title = (getattr(track, "title", "") or "").strip()
        artist = (getattr(track, "artist", "") or "").strip()
        if not title or not artist:
            return LyricsResult(provider=self.name)
        params = {
            "song": title,
            "artist": artist,
            "duration": str(round(float(getattr(track, "duration", 0) or 0))),
        }
        album = (getattr(track, "album", "") or "").strip()
        video_id = getattr(track, "video_id", None) or getattr(track, "videoId", None)
        if album:
            params["album"] = album
        if video_id:
            params["v"] = video_id
        response = requests.get(self.BASE_URL, params=params, timeout=self.timeout)
        if response.status_code == 404:
            return LyricsResult(provider=self.name)
        response.raise_for_status()
        envelope = response.json()
        if not envelope.get("success"):
            return LyricsResult(provider=self.name)
        data = envelope.get("data") or {}
        raw = data.get("lyrics") or ""
        fmt = (data.get("format") or "").lower()
        parts, sync_level = [], "none"
        if fmt == "ttml":
            lines, parts, sync_level = parse_ttml_detailed(raw)
        elif fmt == "lrc":
            lines = parse_lrc(raw)
            sync_level = "line"
        elif fmt == "plain":
            lines = [(0.0, line.strip()) for line in raw.splitlines() if line.strip()]
        else:
            return LyricsResult(provider=self.name)
        if not lines:
            return LyricsResult(provider=self.name)
        submitter = data.get("submitter") or {}
        display_name = submitter.get("displayName") or "Comunidad Unison"
        key_id = submitter.get("keyId")
        attribution = f"Lyrics from Unison · submitted by {display_name}"
        if key_id:
            attribution = (
                f"Lyrics from Unison ({self.SOURCE_BASE}/song/{video_id}) · "
                f"submitted by {display_name} "
                f"({self.SOURCE_BASE}/curator/{key_id})"
            )
        return LyricsResult(
            lines=lines,
            parts=parts,
            sync_level=sync_level,
            synced=sync_level != "none",
            found=True,
            provider=self.name,
            attribution=attribution,
            source_url=f"{self.SOURCE_BASE}/song/{video_id}" if video_id else self.SOURCE_BASE,
        )
