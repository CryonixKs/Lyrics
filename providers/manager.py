from .lrclib import LRCLibProvider


class LyricsProviderManager:
    def __init__(self, providers=None):
        self.providers = providers or [
            LRCLibProvider()
        ]

    def fetch(self, track):
        errors = []

        for provider in self.providers:
            try:
                result = provider.fetch(track)

                if result.found:
                    return result.legacy_tuple()

            except Exception as exc:
                errors.append(exc)
                continue

        if errors:
            raise errors[-1]

        return (
            [],
            False,
            "No encontre la letra de esta cancion"
        )

    def register(self, provider):
        self.providers.append(provider)

    def set_priority(self, provider_names):
        order = {
            name.lower(): index
            for index, name in enumerate(provider_names)
        }

        self.providers.sort(
            key=lambda provider: order.get(
                provider.name.lower(),
                len(order)
            )
        )

    def available_providers(self):
        return [
            provider.name
            for provider in self.providers
        ]
