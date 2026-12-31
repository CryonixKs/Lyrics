"""Optional lyric translation via MyMemory's public translation endpoint.

Translation is separate from lyric retrieval: original lines and timestamps remain
untouched. The service has usage limits and requires an internet connection.
"""
from __future__ import annotations

import requests


class TranslationError(RuntimeError):
    pass


class MyMemoryTranslator:
    BASE_URL = "https://api.mymemory.translated.net/get"

    def __init__(self, timeout=12):
        self.timeout = timeout

    def translate(self, text: str, target_language="es", source_language="en"):
        text = (text or "").strip()
        if not text:
            return ""
        params = {
            "q": text,
            "langpair": f"{source_language}|{target_language}",
        }
        response = requests.get(self.BASE_URL, params=params, timeout=self.timeout)
        response.raise_for_status()
        payload = response.json()
        translated = (payload.get("responseData") or {}).get("translatedText")
        if not translated:
            raise TranslationError("El servicio no devolvió una traducción.")
        return translated

    def translate_lines(self, lines, target_language="es", source_language="en"):
        """Return translated (timestamp, text) pairs without changing source lines."""
        return [
            (timestamp, self.translate(text, target_language, source_language))
            for timestamp, text in lines
        ]
