"""Provider selection, automatic fallback and short-lived lyric cache."""
from collections import OrderedDict
import time

from .bini import BiniLyricsProvider
from .lyricsplus import LyricsPlusProvider
from .lrclib import LRCLibProvider
from .remote import (
    BetterLyricsKugouProvider, BetterLyricsPortatoProvider, BetterLyricsProvider,
)


class LyricsProviderManager:
    """Tries providers in priority order and preserves the legacy tuple API."""

    def __init__(self, providers=None, selected_provider="Auto", cache_ttl=600, cache_size=128):
        self.providers = list(providers) if providers is not None else [
            LyricsPlusProvider(),
            BetterLyricsProvider(),
            BiniLyricsProvider(),
            BetterLyricsKugouProvider(),
            BetterLyricsPortatoProvider(),
            LRCLibProvider(),
        ]
        self.selected_provider = selected_provider
        self.current_provider = None
        self.last_attempts = []
        self.cache_ttl = max(0, float(cache_ttl))
        self.cache_size = max(1, int(cache_size))
        self._cache = OrderedDict()

    def register(self, provider):
        if all(p.name.lower() != provider.name.lower() for p in self.providers):
            self.providers.append(provider)
            self._cache.clear()

    def available_providers(self):
        return ["Auto"] + [p.name for p in self.providers]

    def select(self, name):
        if name not in self.available_providers():
            raise ValueError(f"Proveedor desconocido: {name}")
        self.selected_provider = name

    def set_priority(self, provider_names):
        order = {name.lower(): i for i, name in enumerate(provider_names)}
        self.providers.sort(key=lambda p: order.get(p.name.lower(), len(order)))
        self._cache.clear()

    def _ordered(self):
        if self.selected_provider == "Auto":
            return list(self.providers)
        chosen = next((p for p in self.providers
                       if p.name.lower() == self.selected_provider.lower()), None)
        if chosen is None:
            raise ValueError(f"Proveedor no disponible: {self.selected_provider}")
        # Manual preference is tried first; automatic fallback remains enabled.
        return [chosen] + [p for p in self.providers if p is not chosen]

    @staticmethod
    def _track_key(track):
        return (
            getattr(track, "title", ""),
            getattr(track, "artist", ""),
            getattr(track, "album", ""),
            round(float(getattr(track, "duration", 0) or 0)),
        )

    def _cache_get(self, key):
        entry = self._cache.get(key)
        if not entry:
            return None
        expires, result = entry
        if time.monotonic() >= expires:
            self._cache.pop(key, None)
            return None
        self._cache.move_to_end(key)
        return result

    def _cache_put(self, key, result):
        if self.cache_ttl <= 0 or not result or not result.found:
            return
        self._cache[key] = (time.monotonic() + self.cache_ttl, result)
        self._cache.move_to_end(key)
        while len(self._cache) > self.cache_size:
            self._cache.popitem(last=False)

    def fetch_result(self, track):
        cache_key = (self._track_key(track), self.selected_provider)
        cached = self._cache_get(cache_key)
        if cached is not None:
            self.current_provider = cached.provider
            self.last_attempts = [cached.provider] if cached.provider else []
            return cached

        errors, attempts = [], []
        self.current_provider = None
        for provider in self._ordered():
            try:
                result = provider.fetch(track)
                if result and result.found:
                    self.current_provider = provider.name
                    self.last_attempts = attempts + [provider.name]
                    result.provider = result.provider or provider.name
                    self._cache_put(cache_key, result)
                    return result
                attempts.append(provider.name)
            except Exception as exc:
                errors.append((provider.name, exc))
                attempts.append(provider.name)
        self.last_attempts = attempts
        if errors and len(errors) == len(self.providers):
            raise errors[-1][1]
        from .base import LyricsResult
        message = (
            "No encontré la letra de esta canción"
            if not attempts else
            "No se encontró la letra. Proveedores consultados: " + ", ".join(attempts)
        )
        return LyricsResult(found=False, message=message)

    def fetch(self, track):
        """Compatibility with Lyrics.py: (lines, synced, message)."""
        return self.fetch_result(track).legacy_tuple()
