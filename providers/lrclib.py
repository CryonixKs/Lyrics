import re

import requests

from .base import LyricsProvider, LyricsResult


def parse_lrc(text):
    """Convierte LRC en una lista ordenada de (segundos, texto)."""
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
        """Evita elegir otra versión cuando conocemos la duración."""
        if not duration:
            return list(items)
        close = [
            item for item in items
            if item.get("duration")
            and abs(float(item["duration"]) - float(duration)) <= 4
        ]
        return close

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
                "User-Agent": "Lyrics/1.0 (personal desktop application)"
            })

            # Primero intenta la coincidencia exacta. Un 404 solo significa
            # que no hubo coincidencia exacta; otros errores sí se notifican.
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

            # Si no hay letra sincronizada, busca por título simplificado.
            if not any(item.get("syncedLyrics") for item in found):
                clean = re.sub(
                    r"\s*(\(.*?\)|\[.*?\]| - .*)",
                    "",
                    title,
                ).strip()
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
                    found.extend(
                        item for item in results if isinstance(item, dict)
                    )

        synced = [
            item for item in found
            if item.get("syncedLyrics")
        ]
        synced = self._matching(synced, duration)

        if synced:
            best = min(
                synced,
                key=lambda item: self._duration_gap(item, duration),
            )
            return LyricsResult(
                lines=parse_lrc(best["syncedLyrics"]),
                synced=True,
                found=True,
                provider=self.name,
            )

        instrumental = [
            item for item in found if item.get("instrumental")
        ]
        if self._matching(instrumental, duration):
            return LyricsResult(
                message="Canción instrumental. Disfrútala ♪",
                found=True,
                provider=self.name,
            )

        plain = [
            item for item in found if item.get("plainLyrics")
        ]
        plain = self._matching(plain, duration)

        if plain:
            best = min(
                plain,
                key=lambda item: self._duration_gap(item, duration),
            )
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
