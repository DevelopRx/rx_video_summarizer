"""The errors the program raises. Each says what happened, with the facts as attributes;
the words you see are written in messages.py (str(error) gives them)."""
import re


class Cancelled(Exception):
    """The user clicked Stop."""


class RxError(Exception):
    """An error to show to the user. detail is the other side's own words, if any."""
    detail = ""

    def __init__(self, detail="", **facts):
        super().__init__(detail)
        self.detail = str(detail or "")
        self.__dict__.update(facts)

    def __str__(self):
        from .messages import describe  # (messages imports this module)
        return describe(self)


# ----- setup -----
class SetupProblem(RxError):
    """yt-dlp is missing or too old. kind: 'missing' or 'old'; version: yt-dlp's; error: why it
    didn't load; old_python: this Python is too old for current yt-dlp; python: its path and version."""
    kind, version, error, old_python, python, python_version = "missing", "", "", False, "", ""


# ----- videos and captions -----
class PlaylistLink(RxError):
    """The link is a playlist or a channel, not one video."""


class NotAVideoLink(RxError):
    """The link isn't a YouTube or Rumble video link (another site, or not a link at all)."""


class NoTranscript(RxError):
    """The video has no usable captions. reason: 'none', 'live', 'js' (YouTube's JavaScript
    check failed), 'empty_files' (the site sent them empty) or 'empty'."""
    title, site, reason, js_problem, warnings = "This video", "YouTube", "none", None, ()


class CaptionsFailed(RxError):
    """The video has captions, but they couldn't be downloaded (detail: the last reason)."""
    title, site, warnings = "This video", "YouTube", ()


class SiteError(RxError):
    """yt-dlp couldn't read the video's page. status: the HTTP status, if known."""
    site, status = "YouTube", None


class RumbleBlocked(SiteError):
    """Rumble refused the download (HTTP 403). problem: why yt-dlp can't connect like a
    browser here, as compat.impersonation_problem() reports it, or None."""
    site, status, problem = "Rumble", 403, None


class EmptyCaptions(Exception):
    """The site sent an empty caption file (internal: the next track is tried)."""


class NotCaptions(ValueError):
    """A downloaded caption file isn't captions. kind: 'html' (a web page, such as a bot
    check) or 'unreadable' (internal: the next track is tried)."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


# ----- the AI -----
class AIError(RxError):
    """A problem with the AI service. service: its name for messages; status: HTTP status."""
    service, status = "the server", None


class Unreachable(AIError):
    """The server can't be reached. base: its address; local: on this PC; reason."""
    base, local, reason = "", False, ""


class TooSlow(AIError):
    """The server took longer than the time allowed."""


class Blocked(AIError):
    """The service's network protection (Cloudflare) turned the request away."""


class KeyRejected(AIError):
    """The service rejected the API key."""


class RateLimited(AIError):
    """Too many requests for now. retry_after: seconds the service asked to wait, if it said."""
    retry_after = None


class UsageLimit(AIError):
    """The usage limit is reached. wait: seconds the service asked to wait, if it said."""
    wait = None


class ContextOverflow(AIError):
    """The request didn't fit in the model's context. read: the tokens the server says it
    read, when it cut the request short without saying so."""
    read = None


class ContextTooSmall(AIError):
    """Even the smallest parts of the transcript don't fit in the model's context."""


class ModelNotFound(AIError):
    """The server has no model of that name."""
    model = ""


class NotAChatModel(AIError):
    """The model can't write text (a speech, safety or tool-call-only model)."""
    model = ""


class Rejected(AIError):
    """The server kept rejecting the request, even without the optional settings."""


class ServerError(AIError):
    """The server answered with an HTTP error, or reported one in its answer.
    retry_after: seconds the server asked to wait (a busy server's 503), if it said."""
    retry_after = None


class BadResponse(AIError):
    """The server's answer couldn't be read. kind: 'json' (not JSON) or 'unexpected'."""
    kind = "unexpected"


class EmptyAnswer(AIError):
    """The model returned an empty answer."""


class NoModel(AIError):
    """The server didn't report a model to use."""


# ----- Claude Code -----
class ClaudeCodeError(AIError):
    """A problem with Claude Code."""
    service = "Claude Code"


class ClaudeNotInstalled(ClaudeCodeError):
    """Claude Code wasn't found. desktop_app: only the Claude desktop app is installed."""
    command, desktop_app = "claude", False


class ClaudeNotSignedIn(ClaudeCodeError):
    """Claude Code isn't signed in. bundled: only the desktop app's copy was found."""
    bundled = False


class ClaudeTooOld(ClaudeCodeError):
    """This Claude Code is too old for the options the program uses."""


class ClaudeNotResponding(ClaudeCodeError):
    """Claude Code didn't answer within `timeout` seconds."""
    timeout = 60


class ClaudeWontStart(ClaudeCodeError):
    """Claude Code couldn't be started. exe: its path; reinstall: suggest reinstalling."""
    exe, reinstall = "", False


class ClaudeNotClaude(ClaudeCodeError):
    """The program found didn't answer like Claude Code (detail: what it said)."""
    exe = ""


class ClaudeUsageLimit(ClaudeCodeError):
    """The Claude plan's usage limit is reached."""


class ClaudeModelUnavailable(ClaudeCodeError):
    """That model isn't available with this Claude plan."""


class ClaudeBadModelName(ClaudeCodeError):
    """The Model box doesn't hold a model name Claude Code could take (model: what it holds)."""
    model = ""


class ClaudeStopped(ClaudeCodeError):
    """Claude Code stopped without an answer: exit code, or the time limit."""
    exit_code, timeout = None, 0


class ClaudeFailed(ClaudeCodeError):
    """Claude Code reported a problem (detail: what it said)."""


# What servers say when a request is longer than the model's context
OVERFLOW_RE = re.compile(
    r"context (length|window|size)|n_ctx|maximum context|context_length_exceeded|"
    r"too many tokens|prompt is too long|input is too long|exceeds? (the )?(available )?context|"
    r"reduce the length|request too large", re.I)


def http_status(error):
    """The HTTP status code behind an error from yt-dlp or urllib, or None. It's read from
    the error itself where possible, because '403' can also appear in a link or a video ID."""
    seen, current = set(), error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        for attr in ("status", "code"):
            value = getattr(current, attr, None)
            if isinstance(value, int) and 100 <= value < 600:
                return value
        exc_info = getattr(current, "exc_info", None)
        inner = exc_info[1] if isinstance(exc_info, tuple) and len(exc_info) > 1 else None
        current = inner or current.__cause__ or current.__context__
    m = re.search(r"\bHTTP Error (\d{3})\b", str(error))
    return int(m.group(1)) if m else None
