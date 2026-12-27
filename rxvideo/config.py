"""Settings you may want to change, file locations, the service presets and the log file."""
import contextlib
import json
import logging
import logging.handlers
import os
import sys
from pathlib import Path

from . import APP_NAME, VERSION

log = logging.getLogger("rxvideo")   # every module's logger is a child of this one

# How the app introduces itself to AI services. Python's own default ("Python-urllib")
# is turned away by Cloudflare, which protects Groq and others (HTTP 403, "error code: 1010").
USER_AGENT = f"Mozilla/5.0 (compatible; RxVideoSummarizer/{VERSION}; +https://github.com/DevelopRx)"

# ==========================================================================
# Settings you may want to change
# ==========================================================================
DEFAULT_API_KEY = "local"   # local servers accept any key unless started with one
DEFAULT_MODEL = "auto"      # "auto" uses the model the server has loaded; or type an exact model ID
CAPTION_LANG = "en"         # preferred caption language
LANGUAGE = "English"        # language of the summaries and answers (without Translate in Settings,
                            # a video in another language gets them in its own: 0.90)
TEMPERATURE = 0.3
REGEN_TEMPERATURE = 0.6     # a little more variety when you click Regenerate
REQUEST_TIMEOUT = 900       # seconds to wait for the AI server
TRANSLATE_WITH_AI = True    # with Translate checked in Settings: if YouTube has no English translation, use the AI

# How much transcript goes into one request. It is worked out from the model's
# context length (detected automatically, or set in the Context box):
CHARS_PER_TOKEN = 3.0       # conservative; English is closer to 4
# A server that says it read fewer tokens than one per this many characters must have cut
# the request short (real text is 2-5 characters per token, even with efficient tokenizers).
TRUNCATED_CHARS_PER_TOKEN = 8.0
ASSUMED_CONTEXT = 8192      # used when a local server doesn't report its context length
MAX_CHUNK_CHARS = 200_000   # never send more than this in one request
MIN_CHUNK_CHARS = 2_000
TRANSLATE_CHUNK_CHARS = 8_000
PARAGRAPH_SECONDS = 35      # the Transcript tab starts a new timestamped paragraph about this often
PAUSE_SECONDS = 12          # ... and always after a gap this long between captions

CONTEXT_CHOICES = ["auto", "4096", "8192", "16384", "32768", "65536", "131072"]
REASONING_CHOICES = ["auto", "off", "low", "medium", "high"]
# What Reasoning "auto" asks for: low. Summaries gain little from long thinking, and long
# thinking is where small local reasoning models can go round in circles and never answer.
# Services and models that don't take a reasoning setting simply get none (see ai_client).
AUTO_REASONING = "low"

ASSETS_DIR = "assets"   # the window icon, the "done" sound and the service presets


# ==========================================================================
# Where the program keeps its own files: the app_data folder next to it
# ==========================================================================
DATA_FOLDER_NAME = "app_data"   # settings.json, recent_videos/ and the log file


def program_folder():
    """The folder the program runs from: the one holding rx_video_summarizer.py and the
    rxvideo folder, or the .exe's own folder (not the temporary folder it unpacks into)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _fallback_data_folder():
    """Where to keep the files when the program's folder can't be written to (for example
    in C:\\Program Files): the system's usual place for a program's files."""
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / "Rx Video Summarizer"
    elif sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Rx Video Summarizer"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "rx-video-summarizer"


def _writable_folder(folder):
    """Check a file can be written in folder. A folder made only for the check is removed
    again (0.73): it's made when the program first writes there (the lock, the log, the
    settings), so reading the program's code (the tests, a script) leaves no empty app_data."""
    if not folder.exists():   # a folder you can make is one you can write in
        try:
            folder.mkdir(parents=True)
        except OSError:
            return False
        with contextlib.suppress(OSError):
            folder.rmdir()
        return True
    try:
        probe = folder / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def choose_data_folder():
    """(folder, problem): the app_data folder next to the program; or, if that folder can't be
    written to, the fallback folder and the reason. Neither is created here (0.73)."""
    portable = program_folder() / DATA_FOLDER_NAME
    if _writable_folder(portable):
        return portable, None
    fallback = _fallback_data_folder()
    _writable_folder(fallback)
    return fallback, (f"Couldn't write to {portable}, so settings, recent videos and the log "
                      f"are kept in {fallback} instead.")


DATA_FOLDER, DATA_FOLDER_PROBLEM = choose_data_folder()
LOG_FILE = DATA_FOLDER / "rx_video_summarizer.log"   # errors and a few measurements, for troubleshooting


def asset_path(name):
    """A file the program comes with: in the package's assets folder (inside the .exe when
    running as one), or next to the launcher (where RxVideoSummarizer.ico may be). None if
    it isn't there (the program then does without it)."""
    package = Path(__file__).resolve().parent
    places = [package / ASSETS_DIR / name, package / name, package.parent / name]
    if getattr(sys, "_MEIPASS", None):   # inside the .exe
        bundle = Path(sys._MEIPASS)
        places[:0] = [bundle / "rxvideo" / ASSETS_DIR / name, bundle / "rxvideo" / name, bundle / name]
    return next((p for p in places if p.is_file()), None)


# Used when services.json is missing or can't be read, so the program always starts.
# The same presets as the services.json that comes with the program.
BUILTIN_SERVICES = {
    "Strata": {"server": "http://127.0.0.1:47831/v1", "model": "auto", "local": True},
    "LM Studio": {"server": "http://localhost:1234/v1", "model": "auto", "local": True},
    "Ollama": {"server": "http://localhost:11434/v1", "model": "auto", "local": True},
    "Gemini": {"server": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-3.8-flash",
               "key_env": "GEMINI_API_KEY", "key_site": "aistudio.google.com", "context": 128000},
    "Groq": {"server": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b",
             "key_env": "GROQ_API_KEY", "key_site": "console.groq.com", "context": 128000,
             "chunk_chars": 20000},
    "OpenRouter": {"server": "https://openrouter.ai/api/v1", "model": "openrouter/free", "router": True,
                   "key_env": "OPENROUTER_API_KEY", "key_site": "openrouter.ai", "context": 32000,
                   "auto_filter": ":free"},
    "Custom": {"server": "", "model": "auto", "local": True},
}


def _clean_preset(preset):
    """A preset with the fields the program relies on, or None if it isn't usable."""
    if not isinstance(preset, dict) or not isinstance(preset.get("server", ""), str):
        return None
    preset = dict(preset)
    preset["server"] = preset.get("server") or ""
    if not isinstance(preset.get("model"), str) or not preset["model"].strip():
        preset["model"] = "auto"
    for name in ("context", "chunk_chars"):   # whole numbers only: anything else is left out
        value = preset.get(name)
        if name in preset and not (isinstance(value, int) and not isinstance(value, bool) and value > 0):
            del preset[name]
    for name in ("key_env", "key_site", "auto_filter"):
        if name in preset and not isinstance(preset[name], str):
            del preset[name]
    if preset.get("key_env") and not preset.get("key_site"):
        preset["key_site"] = "the service's website"
    return preset


def load_services():
    """(presets, problem): the Service list's presets from services.json (see the "_about"
    entry there), and why the built-in ones are used instead, or None. A missing, damaged or
    hand-edited file never stops the program: it falls back to the built-in presets, and
    "Custom" is always there."""
    path = asset_path("services.json")
    if path is None:
        return dict(BUILTIN_SERVICES), ("services.json is missing from the assets folder, so the "
                                        "built-in service presets are used.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("it isn't a list of services ({...})")
    except (OSError, ValueError) as e:
        return dict(BUILTIN_SERVICES), (f"{path} couldn't be read ({e}), so the built-in service "
                                        "presets are used. Fix or restore the file and restart.")
    services, skipped = {}, []
    for name, preset in data.items():
        if str(name).startswith("_"):
            continue
        cleaned = _clean_preset(preset)
        if cleaned is None:
            skipped.append(str(name))
        else:
            services[str(name)] = cleaned
    services.setdefault("Custom", dict(BUILTIN_SERVICES["Custom"]))
    problem = (f"These entries in {path} aren't usable and were left out: {', '.join(skipped)}."
               if skipped else None)
    return services, problem


SERVICES, SERVICES_PROBLEM = load_services()


def first_service(preferred="Strata"):
    """The service to start with when none is saved: preferred if it's in the list."""
    return preferred if preferred in SERVICES else next(iter(SERVICES))


def documents_folder():
    """The real Documents folder. On Windows it is asked from the system, because
    OneDrive can move Documents away from C:\\Users\\<you>\\Documents."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            import uuid
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                            ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

            g = uuid.UUID("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}")  # FOLDERID_Documents
            guid = GUID(g.fields[0], g.fields[1], g.fields[2], (ctypes.c_ubyte * 8)(*g.bytes[8:]))
            path_ptr = ctypes.c_wchar_p()
            shell32 = ctypes.windll.shell32
            shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD,
                                                     wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
            if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path_ptr)) == 0:
                found = Path(path_ptr.value)
                ctypes.windll.ole32.CoTaskMemFree(path_ptr)
                if found.is_dir():
                    return found
        except Exception:
            pass
    docs = Path.home() / "Documents"
    return docs if docs.is_dir() else Path.home()


def default_output_dir():
    return str(documents_folder() / "Video Summaries")


def setup_logging():
    """Keep a small log file in the app_data folder (errors and a few measurements, never
    API keys), so a problem leaves a trace even when no message box showed it."""
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=500_000, backupCount=1,
                                                       encoding="utf-8")
    except OSError:
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.DEBUG)
    log.info("%s started (Python %s on %s)", APP_NAME, sys.version.split()[0], sys.platform)
    if DATA_FOLDER_PROBLEM:
        log.warning(DATA_FOLDER_PROBLEM)
    if SERVICES_PROBLEM:
        log.warning(SERVICES_PROBLEM)
