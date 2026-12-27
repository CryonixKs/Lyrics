
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class LyricsResult:
    lines: list[tuple[float, str]] = field(default_factory=list)
    synced: bool = False
    message: str = ""
    found: bool = False
    provider: str = ""

    def legacy_tuple(self):
        """Mantiene compatibilidad con el Lyrics.py actual."""
        return self.lines, self.synced, self.message


class LyricsProvider(ABC):
    name = "Unknown"

    @abstractmethod
    def fetch(self, track) -> LyricsResult:
        """Busca las letras de una canción."""
        raise NotImplementedError
