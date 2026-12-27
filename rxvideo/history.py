"""Your settings, kept in the app_data folder next to the program between sessions."""

import json
import logging
import os

from .config import DATA_FOLDER

log = logging.getLogger(__name__)


SETTINGS_FILE = DATA_FOLDER / "settings.json"  # remembers your choices
RECENT_FOLDER_NAME = "recent_videos"           # next to the settings file


def load_settings():
    """The saved settings as a dict: {} if the file is missing or damaged."""
    try:
        settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return settings if isinstance(settings, dict) else {}


def int_setting(value, default, lowest, highest):
    """A whole number from the settings file, kept between lowest and highest; default
    if it isn't a number (the file may have been edited by hand)."""
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return min(highest, max(lowest, number))


def choice_setting(value, choices, default):
    """A value from the settings file if it's one of choices, else default."""
    return value if isinstance(value, str) and value in choices else default


def save_settings(settings):
    """Write the settings in one step, so a crash can't leave a half-written file."""
    tmp = SETTINGS_FILE.with_name(SETTINGS_FILE.name + ".tmp")
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(settings, indent=2), encoding="utf-8")
        os.replace(tmp, SETTINGS_FILE)
    except OSError:
        log.warning("Couldn't save the settings to %s", SETTINGS_FILE, exc_info=True)


def history_dir():
    """Where 0.61 and earlier kept the Recent videos (library_import reads them once)."""
    return SETTINGS_FILE.parent / RECENT_FOLDER_NAME
