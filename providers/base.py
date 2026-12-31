from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class LyricsResult:
    # Legacy line format remains unchanged for the existing Qt renderer.
    lines: list[tuple[float, str]] = field(default_factory=list)
    synced: bool = False
    message: str = ""
    found: bool = False
    provider: str = ""
    # Optional word/syllable timing: one list per lyric line, each part is
    # (start_seconds, duration_seconds, text).
    parts: list[list[tuple[float, float, str]]] = field(default_factory=list)
    sync_level: str = "none"
    attribution: str = ""
    source_url: str = ""

    def legacy_tuple(self):
        """Keep compatibility with Lyrics.py and older tests."""
        return self.lines, self.synced, self.message


class LyricsProvider(ABC):
    name = "Unknown"

    @abstractmethod
    def fetch(self, track) -> LyricsResult:
        """Fetch lyrics for a track."""
        raise NotImplementedError
