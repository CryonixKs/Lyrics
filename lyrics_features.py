"""Small, dependency-free helpers for Lyrics seasonal UI and tests."""
from datetime import date, datetime
from urllib.parse import urlparse


def get_greeting(hour=None):
    """Return a Spanish greeting for the local hour."""
    hour = datetime.now().hour if hour is None else int(hour)
    if not 0 <= hour <= 23:
        raise ValueError("hour must be between 0 and 23")
    if 5 <= hour < 12:
        return "Buenos días"
    if 12 <= hour < 19:
        return "Buenas tardes"
    return "Buenas noches"


def get_welcome_message(hour=None):
    """A short companion message for the startup greeting."""
    greeting = get_greeting(hour)
    messages = {
        "Buenos días": "Que este día venga acompañado de buena música.",
        "Buenas tardes": "Haz una pausa, encuentra tu ritmo y disfruta cada canción.",
        "Buenas noches": "Baja el ritmo, deja que la música ilumine tu noche.",
    }
    return messages[greeting]


def is_christmas_day(value=None):
    """The Christmas theme runs from December 24 through January 1, inclusive."""
    if value is None:
        value = date.today()
    if isinstance(value, datetime):
        value = value.date()
    if not isinstance(value, date):
        return False
    return (value.month == 12 and value.day >= 24) or (value.month == 1 and value.day <= 1)


def effective_theme(base_theme, value=None):
    """Temporarily override the selected theme without changing the saved choice."""
    return "Christmas" if is_christmas_day(value) else base_theme


def theme_accent(theme):
    """Return the accent color used by a theme."""
    palette = {
        "Sakura": "#e879d5",
        "Midnight": "#9b8cff",
        "Lavender": "#bd9cff",
        "Ocean": "#70cfe0",
        "Christmas": "#d8b46a",
    }
    return palette.get(theme, palette["Sakura"])


def format_clock(value=None):
    """Format local time as a compact 24-hour clock."""
    value = datetime.now() if value is None else value
    return value.strftime("%H:%M")


def frame_interval_ms(animations_enabled=True):
    """30 FPS normally; 15 FPS when optional UI animations are disabled."""
    return 33 if animations_enabled else 66



def valid_update_download_url(version, url):
    """Accept only the official versioned Windows ZIP from this repository."""
    version = str(version or "").strip()
    if not version or any(not part.isdigit() for part in version.split(".")):
        return False
    if len(version.split(".")) < 2 or len(version.split(".")) > 4:
        return False
    parsed = urlparse(str(url or "").strip())
    expected_path = (
        f"/CryonixKs/Lyrics/releases/download/{version}/"
        f"Lyrics-{version}-Windows.zip"
    )
    return (
        parsed.scheme == "https"
        and parsed.netloc.lower() == "github.com"
        and parsed.path == expected_path
        and not parsed.query
        and not parsed.fragment
    )
