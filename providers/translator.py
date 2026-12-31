"""Optional, cached lyric translation via MyMemory's public endpoint."""
from __future__ import annotations

from functools import lru_cache

import requests


class TranslationError(RuntimeError):
    pass


class MyMemoryTranslator:
    BASE_URL = "https://api.mymemory.translated.net/get"

    def __init__(self, timeout=12):
        self.timeout = timeout

    @lru_cache(maxsize=512)
    def _translate_cached(self, text, target_language, source_language):
        response = requests.get(
            self.BASE_URL,
            params={
                "q": text,
                "langpair": f"{source_language}|{target_language}",
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        translated = (payload.get("responseData") or {}).get("translatedText")
        if not translated:
            raise TranslationError("El servicio no devolvió una traducción.")
        return translated

    def translate(self, text: str, target_language="es", source_language="en"):
        text = (text or "").strip()
        if not text:
            return ""
        if len(text) > 450:
            raise TranslationError("Texto demasiado largo para una sola solicitud.")
        return self._translate_cached(text, target_language, source_language)

    def translate_lines(self, lines, target_language="es", source_language="en"):
        """Translate lines independently and preserve their original timestamps."""
        translated = []
        for timestamp, text in lines:
            translated.append((
                timestamp,
                self.translate(text, target_language, source_language),
            ))
        return translated

    def clear_cache(self):
        self._translate_cached.cache_clear()
