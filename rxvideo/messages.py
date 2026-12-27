"""Every message the program shows about a problem, in one place. Errors (errors.py) carry the
facts; describe(error) turns them into words. To change what a message says, change it here."""
import math
import sys

from . import compat, errors


INSTALL_CMD = f'"{sys.executable}" -m pip install -U "yt-dlp[default,curl-cffi]" pillow fpdf2'
ALREADY_OPEN = ("Rx Video Summarizer is already open. Look for its window on the taskbar.\n\n"
                "Only one window can be open at a time, so the two can't overwrite each other's "
                "settings and Recent videos.")
NOT_A_VIDEO_LINK = ("That isn't a link to a YouTube or Rumble video.\n\nPaste the link of a single "
                    "video on YouTube or Rumble (from the address bar or the Share button).")
PDF_INSTALL_CMD = f'"{sys.executable}" -m pip install -U fpdf2'
PDF_MISSING = ("The note was saved, but not the PDF: saving PDFs needs fpdf2, which isn't installed "
               f"in this Python. Install it, then restart this program:\n    {PDF_INSTALL_CMD}")

NEW_ENV_STEPS = (
    "Create a new Python environment for this program (one time):\n"
    "    conda create -n rxvideo python=3.12 -y\n"
    "    conda activate rxvideo\n"
    '    python -m pip install -U "yt-dlp[default,curl-cffi]" pillow fpdf2\n'
    "Then start the program from that environment:\n"
    "    python rx_video_summarizer.py")

def _restart_hint():
    if getattr(sys, "frozen", False):
        return "close this program and start it again"
    return ("close PyCharm (or the window you started this program from) and this program, "
            "then start them again")


def _python_here():
    py = ".".join(map(str, sys.version_info[:3]))
    return f"{sys.executable} (version {py})"


def wait_text(seconds):
    """300 -> 'about 5 minutes', 7200 -> 'about 2 hours'."""
    if seconds == float("inf"):
        return "a long time"
    minutes = max(1, math.ceil(seconds / 60))
    if minutes < 90:
        return f"about {minutes} minute{'s' if minutes != 1 else ''}"
    return f"about {round(minutes / 60)} hours"


# ----- yt-dlp, JavaScript runtimes, curl_cffi -----
def js_runtime_help(problem):
    """What to do about a missing or old JavaScript runtime (compat.js_runtime_problem())."""
    kind, detail = problem
    head = ("For some videos, YouTube makes yt-dlp solve a JavaScript check before it gives out "
            "captions. Most work without it; the others show \"no transcript\".\n\n")
    if kind == "ejs":
        return (head + "yt-dlp's helper package for that check (yt-dlp-ejs) is missing. Reinstall "
                f"yt-dlp with it, then restart this program:\n    {INSTALL_CMD}")
    if kind == "old":
        runtime = detail.split(" ")[0].lower()
        update = ("winget upgrade OpenJS.NodeJS.LTS" if runtime == "node" else "winget upgrade DenoLand.Deno")
        return (head + f"The JavaScript runtime found ({detail}) is too old for yt-dlp. Update it:\n"
                f"    {update}\n\nThen {_restart_hint()}, so they use the new one.")
    if sys.platform.startswith("win"):
        how = ("This program comes with one (QuickJS, qjs.exe), but it's missing or can't run: a virus "
               "scanner may have blocked it. Get the program again, or install Deno once (a free "
               "JavaScript runtime). In PowerShell or Command Prompt:\n"
               "    winget install DenoLand.Deno\n"
               "or in PowerShell:  irm https://deno.land/install.ps1 | iex  \n\n")
    else:
        how = ("Install Deno (a free JavaScript runtime): "
               "https://docs.deno.com/runtime/getting_started/installation/\n\n")
    return (head + "No JavaScript runtime was found on this PC (Deno, or Node 22 or newer).\n\n"
            + how + f"Then {_restart_hint()}, so they find it.")


def impersonation_help(kind, detail):
    """Rumble's 403 when yt-dlp can't connect like a web browser (compat.impersonation_problem())."""
    head = ("Rumble turned the download away (HTTP 403). Rumble only lets in programs that connect "
            "like a web browser. yt-dlp can do that with the curl_cffi package, but ")
    if kind == "exe":
        return (head + "this .exe was built without it.\n\nTo fix it: run build_exe.bat again "
                "(it installs curl_cffi before building).")
    where = f"Python running this program:\n{_python_here()}"
    if kind == "restart":
        return (head + "it was installed after this program started, so yt-dlp hasn't loaded it "
                "yet.\n\nClose this program and start it again.")
    if kind == "unsupported":
        return (head + f"the installed curl_cffi {detail} is a version this yt-dlp won't use "
                f"(it needs {compat.CURL_CFFI_SUPPORTED}).\n\n{where}\n\nThis command installs a "
                f"matching version. Run it, then restart this program:\n    {INSTALL_CMD}")
    if kind == "broken":
        return (head + f"it couldn't be loaded ({detail}).\n\n{where}\n\nReinstall it, then restart "
                f"this program:\n    {INSTALL_CMD}")
    return (head + "it isn't installed in the Python this program runs with.\n\n"
            f"{where}\n\nRun this in a Command Prompt or in PyCharm's Terminal (it names this exact "
            f"Python, so it installs to the right place), then restart this program:\n    {INSTALL_CMD}\n\n"
            "If you already ran  pip install  and still see this, it went into a different Python.")


def notes_text(warnings):
    """yt-dlp's warnings, for the end of a message."""
    shown = [w if len(w) <= 300 else w[:297] + "..." for w in list(warnings)[:3]]
    return ("\n\nyt-dlp said:\n" + "\n".join(f"• {w}" for w in shown)) if shown else ""


def caption_error_text(error, site):
    """Why one caption file couldn't be downloaded, in a few words."""
    if isinstance(error, errors.NotCaptions):
        if error.kind == "html":
            return ("the site sent a web page instead of the captions (its bot protection "
                    "may have stepped in). Try again in a few minutes, or without a VPN")
        return "the caption file couldn't be read (it isn't in a caption format)"
    text, status = compat.plain(error), errors.http_status(error)
    if status == 429 or "Too Many Requests" in text:
        return (f"{site} is temporarily limiting caption downloads from your internet "
                "connection (HTTP 429). Wait a few minutes and try again.")
    if status == 403:
        return f"{site} refused the caption download (HTTP 403). Updating yt-dlp may help."
    return text


def _setup(e):
    where = f"Python used by this program: {e.python}"
    if e.kind == "missing":
        fix = NEW_ENV_STEPS if e.old_python else f"Install it into this Python:\n    {INSTALL_CMD}"
        return (f"yt-dlp couldn't be loaded.\n\n{where}\nError: {e.error}\n\n"
                "pip may have installed yt-dlp into a different Python than the one running "
                f"this program.\n\n{fix}")
    if e.old_python:
        needed = ".".join(map(str, compat.MIN_PYTHON))
        fix = (f"This Python ({e.python_version}) is too old for current yt-dlp, which needs Python "
               f"{needed} or newer, so pip can't update it here. Install a newer Python first, then "
               f"yt-dlp:\n\n{NEW_ENV_STEPS}")
    else:
        fix = f"Update it with:\n    {INSTALL_CMD}"
    return f"yt-dlp {e.version} is too old to download from YouTube today.\n\n{where}\n\n{fix}"


def _no_transcript(e):
    said = notes_text(e.warnings)
    if e.reason == "js":
        if e.js_problem:
            why = js_runtime_help(e.js_problem)
        else:
            why = ("yt-dlp couldn't pass YouTube's JavaScript check, although a JavaScript runtime is "
                   f"installed. Updating yt-dlp usually fixes this:\n    {INSTALL_CMD}" + said)
        return f"\"{e.title}\" came back from YouTube without captions, most likely because of this:\n\n{why}"
    if e.reason == "empty_files":
        return (f"\"{e.title}\" has captions on {e.site}, but {e.site} sent them empty, so there's "
                f"nothing to summarize.\n\nThis usually means yt-dlp needs an update:\n    {INSTALL_CMD}\n"
                f"Then restart this program and try again.{said}")
    if e.reason == "empty":
        return (f"\"{e.title}\" has captions on {e.site}, but they're empty, so there's no transcript to "
                f"summarize.{said}")
    live = e.reason == "live"
    if e.site == "YouTube":
        why = ("no captions from the creator and no auto-generated ones.\n\n"
               + ("It's a live stream or premiere. YouTube usually adds captions after it ends." if live else
                  "This is common for music videos, very new uploads (auto-captions can take "
                  "a while to appear) and videos where the creator turned captions off."))
    else:
        why = ("it has no captions.\n\n"
               + ("It's a live stream: Rumble doesn't caption those." if live else
                  "Rumble adds captions to new videos within about 10 minutes of upload, "
                  "so if it's very new, try again soon. Some older videos have none yet."))
    return f"\"{e.title}\" has no transcript on {e.site}: {why}{said}"


def _rumble_blocked(e):
    if e.problem:
        return impersonation_help(*e.problem)
    return ("Rumble turned the download away (HTTP 403), even when connecting like Chrome, "
            "Firefox, Safari and Edge.\n\nRumble changes its bot protection now and then, and "
            "yt-dlp usually catches up within days. Update it:\n"
            f"    {INSTALL_CMD}\n\n"
            "If that doesn't help, Rumble may be blocking your internet connection for a while "
            "(VPNs often are). Try again later, or without a VPN.\n\n"
            f"yt-dlp said: {e.detail}")


def _unreachable(e):
    hint = "Is it running?" if e.local else "Check your internet connection and the server address."
    return f"Can't reach {e.service} at {e.base}.\n{hint} ({e.reason})"


def _disconnected(e):
    if e.local:
        hint = ("A server on this PC usually does that when it runs out of memory or crashes: check "
                "its window or log, then try again. A smaller model, or a smaller Context, can help.")
    else:
        hint = "Try again in a moment. If it keeps happening, check your internet connection."
    who = e.service[:1].upper() + e.service[1:]   # "The server" for Custom
    return f"{who} closed the connection before it answered.\n{hint} ({e.reason})"


def _usage_limit(e):
    if e.wait is not None:
        return (f"{e.service} says you've reached its usage limit and asks to wait {wait_text(e.wait)} "
                f"before the next request. Try again then, or pick another service.\n\n{e.detail}")
    return (f"{e.service} says you've reached its usage limit. This is probably the free "
            f"tier's daily limit; try again later or pick another service.\n\n{e.detail}")


def _context_overflow(e):
    if e.read:
        return f"{e.service} only read part of the request ({e.read:,} tokens)."
    return f"The request didn't fit in the model's context: {e.detail[:200]}"


_DESCRIBE = [   # most specific first
    (errors.SetupProblem, _setup),
    (errors.PlaylistLink, lambda e: "That link is a playlist or channel. Paste a link to a single video."),
    (errors.NotAVideoLink, lambda e: NOT_A_VIDEO_LINK),
    (errors.NoTranscript, _no_transcript),
    (errors.CaptionsFailed, lambda e: (f"\"{e.title}\" has captions on {e.site}, but they couldn't be "
                                       f"downloaded:\n\n{e.detail}{notes_text(e.warnings)}")),
    (errors.RumbleBlocked, _rumble_blocked),
    (errors.SiteError, lambda e: (f"{e.site} error: {e.detail}\n\nIf this keeps happening, update "
                                  f"yt-dlp:\n    {INSTALL_CMD}")),
    # the AI
    (errors.Unreachable, _unreachable),
    (errors.Disconnected, _disconnected),
    (errors.TooSlow, lambda e: (f"{e.service} took too long to answer. Try a shorter style or a lower "
                                "reasoning setting.")),
    (errors.Blocked, lambda e: (f"{e.service}'s network protection (Cloudflare) turned the request away. "
                                "This isn't about your API key.\n\nTry again in a few minutes. If you use a "
                                f"VPN, try without it.\n\n{e.detail[:200]}")),
    (errors.KeyRejected, lambda e: f"{e.service} rejected the API key. Check the API key box.\n\n{e.detail[:200]}"),
    (errors.RateLimited, lambda e: f"{e.service} says too many requests: {e.detail[:200]}"),
    (errors.UsageLimit, _usage_limit),
    (errors.ContextOverflow, _context_overflow),
    (errors.ContextTooSmall, lambda e: (
        "The transcript doesn't fit in the model's context, even in small parts.\n\n"
        "Load the model with a larger context length (for example 16384 or more) "
        "and set the Context box to match.")),
    (errors.ModelNotFound, lambda e: (f"The server doesn't have a model called '{e.model}'.\n\n"
                                      "Click 'Test connection' and pick a model from the Model list, "
                                      "or type the exact model name.")),
    (errors.NotAChatModel, lambda e: (f"The model '{e.model}' can't write summaries: {e.service} says it's a "
                                      "speech, safety, tool-call-only or other special model.\n\nClick 'Test "
                                      "connection' and pick a model from the Model list, or set Model to "
                                      f"'auto'.\n\n{e.detail}")),
    (errors.Rejected, lambda e: (f"{e.service} kept rejecting the request, even without the optional "
                                 f"settings.\n\n{e.service} said: {e.detail}\n\nCheck the Model box (click "
                                 "'Test connection' and pick a model from the list) and the Server address.")),
    (errors.BadResponse, lambda e: (f"{e.service} sent a response that isn't valid JSON. Check the server "
                                    "address." if e.kind == "json" else
                                    f"Unexpected answer from {e.service}: {e.detail[:300]}")),
    (errors.EmptyAnswer, lambda e: "The model returned an empty answer. Try setting Reasoning to 'low' or 'off'."),
    (errors.NoModel, lambda e: (f"{e.service} didn't report a model to use. Load a model, or type one in "
                                "the Model box.")),
    (errors.ServerError, lambda e: (f"{e.service} returned HTTP {e.status}: {e.detail}" if e.status else
                                    f"{e.service} reported an error: {e.detail}")),
    # anything more general last
    (errors.AIError, lambda e: f"{e.service} reported a problem: {e.detail}"),
]


def describe(error):
    """What to tell the user about an error, in plain words."""
    for cls, words in _DESCRIBE:
        if isinstance(error, cls):
            return words(error)
    if isinstance(error, errors.RxError):
        return error.detail or type(error).__name__
    return str(error)
