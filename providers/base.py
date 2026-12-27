from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class LyricsResult:
    lines: list[tuple[float, str]] = field(default_factory=list)
    synced: bool = False
    message: str = ""
    found: bool = False
    provider: str = ""
    # Each line contains (word text, start seconds, optional end seconds).
    # Empty when the provider only has line-level synchronization.
    word_lines: list[list[tuple[str, float, float | None]]] = field(default_factory=list)

    def legacy_tuple(self):
        """Maintains compatibility with the current Lyrics.py interface."""
        return self.lines, self.synced, self.message


class LyricsProvider(ABC):
    name = "Unknown"

    @abstractmethod
    def fetch(self, track) -> LyricsResult:
        """Search for lyrics for a track."""
        raise NotImplementedError
