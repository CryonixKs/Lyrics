
import re
import requests

from .base import LyricsProvider, LyricsResult


def parse_lrc(text):
    """Convierte LRC en una lista de (segundos, texto)."""
    lines = []

    for raw in text.splitlines():
        stamps = re.findall(
            r"\[(\d+):(\d+(?:\.\d+)?)\]",
            raw
        )

        phrase = re.sub(r"\[[^\]]*\]", "", raw).strip()

        for minutes, seconds in stamps:
            timestamp = int(minutes) * 60 + float(seconds)
            lines.append((timestamp, phrase or "♪"))

    return sorted(lines)


class LRCLibProvider(LyricsProvider):
    name = "LRCLIB"

    def fetch(self, track):
        http = requests.Session()

        http.headers["User-Agent"] = (
            "Lyrics/1.0 (personal desktop application)"
        )

        base = "https://lrclib.net/api/"
        params = {
            "track_name": track.title,
            "artist_name": track.artist
        }

        found = []

        # Primera búsqueda: coincidencia exacta.
        response = http.get(
            base + "get",
            timeout=10,
            params={
                **params,
                "album_name": track.album,
                "duration": round(track.duration)
            }
        )

        if response.status_code == 200:
            found.append(response.json())

        # Segunda búsqueda: título simplificado.
        if not any(x.get("syncedLyrics") for x in found):
            clean = re.sub(
                r"\s*(\(.*?\)|\[.*?\]| - .*)",
                "",
                track.title
            ).strip()

            response = http.get(
                base + "search",
                timeout=10,
                params={
                    **params,
                    "track_name": clean or track.title
                }
            )

            response.raise_for_status()
            found.extend(response.json())

        def gap(item):
            return abs(
                (item.get("duration") or 0) - track.duration
            )

        # Preferir letras sincronizadas de la misma versión.
        synced = [
            item for item in found
            if item.get("syncedLyrics")
            and (
                not track.duration
                or gap(item) <= 4
            )
        ]

        if synced:
            best = min(synced, key=gap)

            return LyricsResult(
                lines=parse_lrc(best["syncedLyrics"]),
                synced=True,
                found=True,
                provider=self.name
            )

        # Detectar canciones instrumentales.
        if any(
            item.get("instrumental") and gap(item) <= 4
            for item in found
        ):
            return LyricsResult(
                message="Canción instrumental. Disfrútala ♪",
                found=True,
                provider=self.name
            )

        # Último recurso: letras sin sincronización.
        plain = [
            item for item in found
            if item.get("plainLyrics")
        ]

        if plain:
            best = min(plain, key=gap)

            return LyricsResult(
                lines=[
                    (0, line.strip())
                    for line in best["plainLyrics"].splitlines()
                ],
                synced=False,
                found=True,
                provider=self.name
            )

        return LyricsResult(
            found=False,
            provider=self.name
        )
