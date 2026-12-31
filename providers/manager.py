"""Fallback and manual-selection orchestration for lyrics providers."""
from .bini import BiniLyricsProvider
from .lrclib import LRCLibProvider
from .remote import (
    BetterLyricsKugouProvider, BetterLyricsPortatoProvider, BetterLyricsProvider,
)


class LyricsProviderManager:
    """Tries providers in priority order and keeps the legacy UI tuple API."""

    def __init__(self, providers=None, selected_provider="Auto"):
        self.providers = list(providers) if providers is not None else [
            BetterLyricsProvider(),
            BiniLyricsProvider(),
            BetterLyricsKugouProvider(),
            BetterLyricsPortatoProvider(),
            LRCLibProvider(),
        ]
        self.selected_provider = selected_provider
        self.current_provider = None
        self.last_attempts = []

    def register(self, provider):
        if all(p.name.lower() != provider.name.lower() for p in self.providers):
            self.providers.append(provider)

    def available_providers(self):
        return ["Auto"] + [p.name for p in self.providers]

    def select(self, name):
        if name not in self.available_providers():
            raise ValueError(f"Proveedor desconocido: {name}")
        self.selected_provider = name

    def set_priority(self, provider_names):
        order = {name.lower(): i for i, name in enumerate(provider_names)}
        self.providers.sort(key=lambda p: order.get(p.name.lower(), len(order)))

    def _ordered(self):
        if self.selected_provider == "Auto":
            return list(self.providers)
        chosen = next((p for p in self.providers
                       if p.name.lower() == self.selected_provider.lower()), None)
        if chosen is None:
            raise ValueError(f"Proveedor no disponible: {self.selected_provider}")
        # Manual choice is tried first; automatic fallback still checks the rest.
        return [chosen] + [p for p in self.providers if p is not chosen]

    def fetch_result(self, track):
        errors, attempts = [], []
        self.current_provider = None
        for provider in self._ordered():
            try:
                result = provider.fetch(track)
                if result and result.found:
                    self.current_provider = provider.name
                    self.last_attempts = attempts + [provider.name]
                    result.provider = result.provider or provider.name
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
