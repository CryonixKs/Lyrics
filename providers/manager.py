from .lrclib import LRCLibProvider


class LyricsProviderManager:
    """Coordinates providers and preserves the legacy tuple API."""

    def __init__(self, providers=None):
        self.providers = (
            list(providers) if providers is not None else [LRCLibProvider()]
        )

    def fetch_detailed(self, track):
        """Return the full LyricsResult, including optional word timings."""
        errors = []
        for provider in self.providers:
            try:
                result = provider.fetch(track)
                if result and result.found:
                    return result
            except Exception as exc:
                errors.append(exc)
        if errors:
            raise errors[-1]
        return None

    def fetch(self, track):
        result = self.fetch_detailed(track)
        if result is not None:
            return result.legacy_tuple()
        return [], False, "No encontré la letra de esta canción"

    def register(self, provider):
        if provider not in self.providers:
            self.providers.append(provider)

    def set_priority(self, provider_names):
        order = {name.lower(): index for index, name in enumerate(provider_names)}
        self.providers.sort(
            key=lambda provider: order.get(provider.name.lower(), len(order))
        )

    def available_providers(self):
        return [provider.name for provider in self.providers]
