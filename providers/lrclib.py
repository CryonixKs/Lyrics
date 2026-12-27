import re

import requests

from .base import LyricsProvider, LyricsResult
from .lyricsfile import parse_lyricsfile


def parse_lrc(text):
    """Convert LRC into an ordered list of (seconds, text)."""
    lines = []

    for raw in (text or "").splitlines():
        stamps = re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", raw)
        phrase = re.sub(r"\[[^\]]*\]", "", raw).strip()

        for minutes, seconds in stamps:
            timestamp = int(minutes) * 60 + float(seconds)
            lines.append((timestamp, phrase or "♪"))

    return sorted(lines)


class LRCLibProvider(LyricsProvider):
    name = "LRCLIB"
    BASE_URL = "https://lrclib.net/api/"

    @staticmethod
    def _duration_gap(item, duration):
        item_duration = item.get("duration")
        if not duration or not item_duration:
            return 0.0
        return abs(float(item_duration) - float(duration))

    @staticmethod
    def _matching(items, duration):
        """Avoid selecting a different recording when duration is known."""
        if not duration:
            return list(items)
        return [
            item for item in items
            if item.get("duration")
            and abs(float(item["duration"]) - float(duration)) <= 4
        ]

    @staticmethod
    def _word_synced(item):
        if item.get("hasWordSync") and item.get("lyricsfile"):
            lines, word_lines = parse_lyricsfile(item["lyricsfile"])
            if lines and any(word_lines):
                return lines, word_lines
        return [], []

    def fetch(self, track):
        duration = float(getattr(track, "duration", 0) or 0)
        title = (getattr(track, "title", "") or "").strip()
        artist = (getattr(track, "artist", "") or "").strip()
        album = (getattr(track, "album", "") or "").strip()

        if not title or not artist:
            return LyricsResult(found=False, provider=self.name)

        params = {"track_name": title, "artist_name": artist}
        if album:
            params["album_name"] = album
        if duration > 0:
            params["duration"] = round(duration)

        found = []

        with requests.Session() as http:
            http.headers.update({
                "User-Agent": "Lyrics/1.0 (https://github.com/CryonixKs/Lyrics)"
            })

            response = http.get(
                self.BASE_URL + "get",
                timeout=10,
                params=params,
            )
            if response.status_code == 200:
                item = response.json()
                if isinstance(item, dict):
                    found.append(item)
            elif response.status_code != 404:
                response.raise_for_status()

            # Word-synced Lyricsfile records are preferred over line-only LRC.
            if not any(self._word_synced(item)[0] or item.get("syncedLyrics") for item in found):
                clean = re.sub(r"\s*(\(.*?\)|\[.*?\]| - .*)", "", title).strip()
                response = http.get(
                    self.BASE_URL + "search",
                    timeout=10,
                    params={
                        "track_name": clean or title,
                        "artist_name": artist,
                    },
                )
                response.raise_for_status()
                results = response.json()
                if isinstance(results, list):
                    found.extend(item for item in results if isinstance(item, dict))

        word_synced = [
            (item, *self._word_synced(item))
            for item in found
            if item.get("hasWordSync") and item.get("lyricsfile")
        ]
        word_synced = [
            entry for entry in word_synced
            if entry[1] and self._matching([entry[0]], duration)
        ]
        if word_synced:
            best, lines, word_lines = min(
                word_synced,
                key=lambda entry: self._duration_gap(entry[0], duration),
            )
            return LyricsResult(
                lines=lines,
                synced=True,
                found=True,
                provider=self.name,
                word_lines=word_lines,
            )

        synced = [item for item in found if item.get("syncedLyrics")]
        synced = self._matching(synced, duration)
        if synced:
            best = min(synced, key=lambda item: self._duration_gap(item, duration))
            return LyricsResult(
                lines=parse_lrc(best["syncedLyrics"]),
                synced=True,
                found=True,
                provider=self.name,
            )

        instrumental = [item for item in found if item.get("instrumental")]
        if self._matching(instrumental, duration):
            return LyricsResult(
                message="Canción instrumental. Disfrútala ♪",
                found=True,
                provider=self.name,
            )

        plain = [item for item in found if item.get("plainLyrics")]
        plain = self._matching(plain, duration)
        if plain:
            best = min(plain, key=lambda item: self._duration_gap(item, duration))
            return LyricsResult(
                lines=[
                    (0, line.strip())
                    for line in best["plainLyrics"].splitlines()
                    if line.strip()
                ],
                synced=False,
                found=True,
                provider=self.name,
            )

        return LyricsResult(found=False, provider=self.name)
