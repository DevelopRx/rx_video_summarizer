"""Everything that depends on how other programs behave in the versions installed here: yt-dlp
and its JavaScript and curl_cffi helpers, Python, the way
LM Studio and Ollama list their loaded models, and the parts of other libraries' internals this
program relies on. When one of them changes, this is the module to look at, and `doctor()`
(python rx_video_summarizer.py --doctor) checks each of them against what's installed."""
import importlib
import importlib.util
import re
import shutil
import socket
import sys
import threading

from .config import asset_path
from .errors import SetupProblem

YT_DLP_ERROR = None
try:
    import yt_dlp
except Exception as e:  # not installed, or installed but broken
    yt_dlp = None
    YT_DLP_ERROR = f"{type(e).__name__}: {e}"

MIN_PYTHON = (3, 11)          # the oldest Python current yt-dlp releases install on
MIN_YT_DLP = (2025, 11, 12)   # first release with the JavaScript-runtime support YouTube now needs
CURL_CFFI_SUPPORTED = "0.10 to 0.17"   # what yt-dlp accepts (it says so when it refuses one)

# Only the captions are needed. "ignore_no_formats_error" stops yt-dlp from failing
# with "Requested format is not available" when YouTube offers no playable video.
YDL_OPTS = {
    "skip_download": True,
    "ignore_no_formats_error": True,
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    # No JavaScript runtime: captions nearly always come without one, and it's faster (js_options)
    "js_runtimes": {},
}
QUICKJS = "qjs.exe"   # the small JavaScript runtime the program comes with, for Windows (in assets)

# Rumble's bot protection (Cloudflare) only lets in programs that connect like a web browser.
# Which browsers get through changes over time, so several are tried.
IMPERSONATE_BROWSERS = ("chrome", "firefox", "safari", "edge")

# How local servers list the models they have loaded (their OpenAI-style list shows every
# downloaded model): LM Studio's own lists, then Ollama's.
LM_STUDIO_MODEL_LISTS = ("/api/v0/models", "/api/v1/models")
OLLAMA_RUNNING_MODELS = "/api/ps"
LLAMA_CPP_PROPS = "/props"



def plain(text):
    """yt-dlp's message without its terminal color codes and 'ERROR:' prefix."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(text))
    return re.sub(r"^\s*ERROR:\s*", "", text).strip()


def _version_tuple(text):
    try:
        return tuple(int(x) for x in str(text).split(".")[:3])
    except ValueError:
        return (0,)


def setup_problem():
    """A SetupProblem if yt-dlp is missing or too old for YouTube today, else None."""
    py_version = ".".join(map(str, sys.version_info[:3]))
    facts = {"old_python": tuple(sys.version_info[:2]) < MIN_PYTHON,
             "python": f"{sys.executable} (version {py_version})", "python_version": py_version}
    if yt_dlp is None:
        return SetupProblem(kind="missing", error=YT_DLP_ERROR, **facts)
    version = getattr(getattr(yt_dlp, "version", None), "__version__", "0")
    if _version_tuple(version) < MIN_YT_DLP:
        return SetupProblem(kind="old", version=version, **facts)
    return None


def js_options():
    """yt-dlp's settings for solving YouTube's JavaScript check, for a video whose captions don't
    come without it. yt-dlp uses Deno or Node if the PC has one (about 3 seconds), else the
    QuickJS that comes with the program (about 16 seconds)."""
    runtimes = {"deno": {}, "node": {}}
    quickjs = asset_path(QUICKJS) if sys.platform == "win32" else None
    if quickjs:
        runtimes["quickjs"] = {"path": str(quickjs)}
    return dict(YDL_OPTS, js_runtimes=runtimes)


def js_runtime_problem():
    """None if yt-dlp has a JavaScript runtime it can use for YouTube. Otherwise
    ("missing", ""), ("old", "Deno 2.1.0") for one that's too old, or ("ejs", "") when
    yt-dlp's own JavaScript helper package (yt-dlp-ejs) is missing."""
    if yt_dlp is None:
        return None
    if importlib.util.find_spec("yt_dlp_ejs") is None:
        return "ejs", ""
    try:
        with yt_dlp.YoutubeDL(js_options()) as ydl:   # yt-dlp's own check, as it will run
            found = [r.info for r in ydl._js_runtimes.values() if r is not None and r.info is not None]
        if any(i.supported for i in found):
            return None
        if found:
            return "old", f"{found[0].name.capitalize()} {found[0].version}"
        return "missing", ""
    except Exception:  # a yt-dlp without this check: look for the programs ourselves
        return None if (shutil.which("deno") or shutil.which("node")) else ("missing", "")


def has_curl_cffi():
    return importlib.util.find_spec("curl_cffi") is not None


def impersonate_target(browser):
    """yt-dlp's setting for connecting like `browser`, or None if this yt-dlp can't."""
    try:
        from yt_dlp.networking.impersonate import ImpersonateTarget
        return ImpersonateTarget.from_str(browser)
    except Exception:
        return None


def can_impersonate(browser):
    """True if this yt-dlp can connect like `browser` (it needs curl_cffi for that)."""
    target = impersonate_target(browser)
    if target is None:
        return False
    try:
        with yt_dlp.YoutubeDL(dict(YDL_OPTS, impersonate=target)):
            return True
    except Exception:
        return False


def impersonation_problem():
    """Why yt-dlp can't connect like a web browser here, as (kind, detail), or None if it can.
    kind: "exe" (built without curl_cffi), "missing", "unsupported" (a version yt-dlp
    won't use), "restart" (installed after this program started) or "broken"."""
    if can_impersonate("chrome"):
        return None
    if not has_curl_cffi():
        return ("exe", "") if getattr(sys, "frozen", False) else ("missing", "")
    try:
        import curl_cffi
    except Exception as e:  # installed, but it doesn't load (for example a damaged install)
        return "broken", f"{type(e).__name__}: {e}"
    version = str(getattr(curl_cffi, "__version__", "?")).replace(" (unsupported)", "")
    if "unsupported" in str(getattr(curl_cffi, "_yt_dlp__version", "")):
        return "unsupported", version
    try:
        loaded = importlib.import_module("yt_dlp.dependencies").curl_cffi is not None
    except Exception:
        loaded = True
    if not loaded:  # yt-dlp looked for it when this program started, before it was installed
        return "restart", version
    return "broken", f"curl_cffi {version} is installed, but yt-dlp can't use it"


def force_close(resp):
    """Close an HTTP response from another thread, interrupting a blocked read. Python's
    http.client has no public way to reach the socket, so this reaches inside it."""
    try:
        resp.fp.raw._sock.shutdown(socket.SHUT_RDWR)
    except Exception:
        pass
    try:
        resp.close()
    except Exception:
        pass


# --------------------------------------------------------------------------
# The doctor: python rx_video_summarizer.py --doctor
# --------------------------------------------------------------------------
def _check_http_socket_hook():
    """Can Stop reach the socket of an open HTTP response (see force_close)?"""
    import http.server
    import urllib.request

    class Quiet(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Quiet)
    threading.Thread(target=server.handle_request, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/", timeout=5) as resp:
            return isinstance(resp.fp.raw._sock, socket.socket)
    except Exception:
        return False
    finally:
        server.server_close()


def doctor():
    """Check every outside tool and internal the program relies on. Returns a list of
    (status, what, details) with status "OK", "WARN" or "FAIL"."""
    from . import messages  # (it imports this module)
    results = []

    def add(status, what, details=""):
        results.append((status, what, details))

    from .config import SERVICES_PROBLEM
    files = ("services.json", "ding.wav", "icon_16.png", "icon_32.png", "icon_48.png",
             "OpenSans-Regular.ttf", "OpenSans-Bold.ttf", "OpenSans-Italic.ttf", "OpenSans-BoldItalic.ttf")
    missing = [name for name in files if not asset_path(name)]
    if missing:
        add("WARN", "The program's own files",
            f"Missing from the assets folder: {', '.join(missing)}. Keep the rxvideo folder complete "
            "(and rebuild the .exe with build_exe.bat).")
    else:
        add("OK", "The program's own files (service list, icon, sound, PDF font)")
    if SERVICES_PROBLEM:
        add("WARN", "Service presets (services.json)", SERVICES_PROBLEM)
    from .config import DATA_FOLDER, DATA_FOLDER_PROBLEM
    if DATA_FOLDER_PROBLEM:
        add("WARN", "Data folder (settings, recent videos, log)",
            f"{DATA_FOLDER_PROBLEM} To keep them next to the program, move the program's folder somewhere "
            "you can write to, such as your Documents folder.")
    else:
        add("OK", f"Data folder: {DATA_FOLDER}")
    from . import library
    ok, details = library.check()
    if not ok:
        add("FAIL", "Library (app_data/library.db)", details + "\nUse File > Rebuild Library from Folder, "
            "or close the program and move library.db aside to start a new one.")
    elif not library.has_fts():
        add("WARN", "Library: plain search", details + "\nThis Python's SQLite has no full-text index (FTS5): "
            "search works, but more slowly and without ranking.")
    else:
        add("OK", f"Library: {details}")
    synced = next((name for name in ("OneDrive", "Dropbox", "Google Drive", "iCloud")
                   if name.lower() in str(DATA_FOLDER).lower()), None)
    if synced:
        add("WARN", f"The data folder is in {synced}",
            f"{synced} can damage the library (library.db) while the program has it open. Move the "
            "program's folder out of it if you can. Your notes folder can stay where it is; if the "
            "library is ever damaged, File > Rebuild Library from Folder makes it again.")
    py = ".".join(map(str, sys.version_info[:3]))
    if tuple(sys.version_info[:2]) >= MIN_PYTHON:
        add("OK", f"Python {py}")
    else:
        add("WARN", f"Python {py}", f"Current yt-dlp needs Python {'.'.join(map(str, MIN_PYTHON))} or newer: "
            "you can't update yt-dlp in this Python.")
    if importlib.util.find_spec("tkinter") is not None:
        add("OK", "Tkinter (the window)")
    else:
        add("FAIL", "Tkinter (the window)", "Run the Python installer again, choose Modify, and check "
            "'tcl/tk and IDLE' (Linux: sudo apt install python3-tk).")
    problem = setup_problem()
    if problem:
        add("FAIL", "yt-dlp", str(problem))
    else:
        add("OK", f"yt-dlp {yt_dlp.version.__version__}")
        js = js_runtime_problem()
        add("OK", "JavaScript runtime for YouTube") if js is None else \
            add("WARN", "JavaScript runtime for YouTube", messages.js_runtime_help(js))
        imp = impersonation_problem()
        add("OK", "curl_cffi (Rumble)") if imp is None else \
            add("WARN", "curl_cffi (Rumble)", messages.impersonation_help(*imp))
        try:
            with yt_dlp.YoutubeDL(dict(YDL_OPTS)) as ydl:
                hooked = isinstance(ydl._js_runtimes, dict)
        except Exception:
            hooked = False
        add("OK", "yt-dlp's JavaScript-runtime check") if hooked else add(
            "WARN", "yt-dlp's JavaScript-runtime check", "This yt-dlp changed the part the program reads "
            "(YoutubeDL._js_runtimes). The startup warning about a missing runtime may be wrong.")
        if impersonate_target("chrome") is None:
            add("WARN", "yt-dlp's browser imitation", "yt_dlp.networking.impersonate.ImpersonateTarget is "
                "gone: Rumble downloads will connect without imitating a browser.")
    try:
        import PIL
        add("OK", f"Pillow {PIL.__version__} (thumbnails)")
    except ImportError:
        add("WARN", "Pillow (thumbnails)", "Without it the thumbnail isn't shown in the window: "
            "pip install pillow")
    try:
        import fpdf
    except ImportError:
        add("WARN", "fpdf2 (Also save PDF)", "Without it, Export Markdown can't also save a PDF: pip install fpdf2")
    else:
        from . import pdf_export
        problem = pdf_export.self_check()   # makes a small test PDF with bookmarks
        if problem:
            add("WARN", f"fpdf2 {fpdf.__version__} (Also save PDF)",
                f"{problem}. The fpdf2 version listed in requirements.txt is known to work.")
        else:
            add("OK", f"fpdf2 {fpdf.__version__} (Also save PDF, test PDF with bookmarks made)")
    if _check_http_socket_hook():
        add("OK", "Stop can cut a running answer")
    else:
        add("WARN", "Stop can cut a running answer", "Python's http.client changed the part the program "
            "reaches into (resp.fp.raw._sock). Stop still works, but a server may finish its answer unseen.")
    return results


def doctor_report(results=None):
    """doctor()'s results as text, and the exit code (1 if anything failed)."""
    results = doctor() if results is None else results
    lines = []
    for status, what, details in results:
        lines.append(f"{status:5} {what}")
        lines += [f"      {line}" for line in details.splitlines()]
    return "\n".join(lines), 1 if any(status == "FAIL" for status, _, _ in results) else 0


def print_doctor_report():
    """Print doctor()'s results; returns the exit code (1 if anything failed)."""
    text, code = doctor_report()
    print(text)
    return code
