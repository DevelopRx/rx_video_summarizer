"""Background jobs. Each job is a plain function that gets everything it needs when it starts
(a SummaryRequest or QuestionRequest, a post() function and a CancelToken) and sends its
results back as messages; it never touches the window or the window's data. The JobRunner
starts jobs, numbers them so a stopped job's late messages are ignored, and hands each
message to the window thread through a queue."""
import logging
import queue
import threading
from dataclasses import dataclass

from ..ai_client import CancelToken, detect_context, list_models, resolve_model
from ..config import ASSUMED_CONTEXT, TRANSLATE_WITH_AI
from ..download import fetch_thumbnail, fetch_transcript
from ..errors import AIError, Canceled, NoTranscript, RxError
from ..links import site_name
from ..stylebook import with_style_suffix
from ..summarize import (
    ask_question,
    suggest_short_name,
    summarize,
    translate_transcript,
    written_language,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SummaryDone:
    video: object        # the Video, with its note name chosen
    summary: object      # the Answer
    note_name: str
    translating: bool    # the AI translates the transcript next
    style: str           # the style's name


@dataclass(frozen=True)
class ContextFound:
    tokens: int
    how: str             # "your setting", "detected", "typical for this service", "assumed"
    cache_key: tuple     # (server, model)
    detected: object     # what detection found (None: nothing), for the window's cache


def find_context(endpoint, known, tried, cancel=None):
    """(context_tokens, how, detected) for the endpoint. known: the context detected before
    for this server and model (or None); tried: detection was tried before."""
    preset = endpoint.preset
    if endpoint.context:
        return endpoint.context, "your setting", known
    if preset.get("router") and endpoint.model == preset.get("model") and preset.get("context"):
        # A router reports the largest context it can route to, but the model it picks
        # may read much less, so stay with the service's typical size.
        return preset["context"], "typical for this service", known
    detected = known
    if not detected:
        # The first time, a local model may need loading before it reports its context.
        # If that didn't help, later jobs just ask again (quickly) in case it changed.
        detected = detect_context(endpoint, warm_up=endpoint.local and not tried, cancel=cancel)
    if detected:
        return detected, "detected", detected
    if preset.get("context"):
        return preset["context"], "typical for this service", None
    return ASSUMED_CONTEXT, "assumed", None


def _context(endpoint, contexts, post, token):
    cache_key = (endpoint.server, endpoint.model)
    known, tried = contexts.get(cache_key), cache_key in contexts
    tokens, how, detected = find_context(endpoint, known, tried, token)
    post("context", ContextFound(tokens, how, cache_key, detected))
    return tokens


def run_summary(request, contexts, post, token):
    """Download (unless request.cached has the video), summarize, name and, if
    request.translate asks for it, translate. contexts: a copy of the window's {(server, model): context} cache."""
    try:
        endpoint = request.endpoint
        endpoint = endpoint.replace(model=resolve_model(endpoint))   # also checks the server
        video = request.cached
        if video is None:
            post("step", f"Downloading captions from {site_name(request.url)}")
            video = fetch_transcript(request.url, cancel=token, translate=request.translate)
            thumb, thumb_url = fetch_thumbnail(video)
            video = video.replace(thumb_bytes=thumb, thumb_url=thumb_url)
            old = request.previous
            if old is not None:
                video = video.replace(show_notes=old.show_notes)   # your edits stay
                if old.translated and not video.translated and old.text == video.text:
                    # the same transcript: the AI needn't translate it again
                    video = video.replace(text_en=old.text_en, paras_en=old.paras_en,
                                          translated_by=old.translated_by)
                if not thumb and old.thumb_bytes:
                    video = video.replace(thumb_bytes=old.thumb_bytes, thumb_url=old.thumb_url)
        token.check()  # Stop clicked during the download
        post("video", (video, request.cached is not None))
        post("step", f"Checking the context length of {endpoint.model}")
        tokens = _context(endpoint, contexts, post, token)
        language = written_language(video, request.translate)
        summary = summarize(video, request.style, endpoint, language=language, progress=lambda msg: post("step", msg),
                            stream=lambda kind, value: post("live_" + kind, value),
                            temperature=request.temperature, context_tokens=tokens,
                            chunk_chars=endpoint.preset.get("chunk_chars"), cancel=token)
        base = request.name_hint or video.base_name
        if not base:  # ask the AI only once per video
            post("step", "Choosing a short name for the files")
            # local servers: reasoning off for speed; cloud: leave it to the service
            quick = endpoint.replace(reasoning="off" if endpoint.local else None)
            base = suggest_short_name(video, summary.text, quick, language, cancel=token)
        video = video.replace(base_name=base)
        translating = (request.translate and TRANSLATE_WITH_AI
                       and not video.is_english and not video.translated)
        post("summary", SummaryDone(video, summary, with_style_suffix(base, request.style), translating,
                                       request.style.name))
        if translating:  # YouTube had no English translation: let the AI translate it
            _translate(video, endpoint, tokens, post, token)
    except Canceled:
        pass  # the window already shows "Stopped"
    except NoTranscript as e:
        post("no_transcript", str(e))
    except Exception as e:  # show any failure in the window
        log.warning("Summary failed: %s", e, exc_info=not isinstance(e, RxError))
        post("error", str(e))


def _translate(video, endpoint, tokens, post, token):
    try:
        quick = endpoint.replace(reasoning="off" if endpoint.local else None)
        paras = translate_transcript(
            video.paras or ((0, video.text),), video.language, quick,
            progress=lambda msg: post("step", msg),
            on_part=lambda so_far, i, n: post("translation_part", (tuple(so_far), i, n)),
            context_tokens=tokens, cancel=token)
        post("translation", (video.key, tuple(paras), endpoint.label))
    except Canceled:
        raise
    except Exception as e:  # the summary is done; just report the translation problem
        log.warning("Translation failed: %s", e, exc_info=not isinstance(e, RxError))
        post("translation_failed", str(e))


def run_question(request, contexts, post, token):
    """Answer a question about the video."""
    try:
        endpoint = request.endpoint.replace(model=resolve_model(request.endpoint))
        post("step", f"Checking the context length of {endpoint.model}")
        tokens = _context(endpoint, contexts, post, token)
        post("step", "Reading the transcript to answer")
        answer = ask_question(
            request.video, request.question, request.history, endpoint, summary=request.summary,
            language=written_language(request.video, request.translate),
            on_text=lambda piece: post("ask_text", piece), on_thinking=lambda: post("live_thinking"),
            on_reset=lambda: post("ask_reset"),
            on_wait=lambda message: post("step", message),
            context_tokens=tokens, cancel=token)
        post("ask_done", (request.video.key, request.question, answer))
    except Canceled:
        pass
    except Exception as e:
        log.warning("Question failed: %s", e, exc_info=not isinstance(e, AIError))
        post("ask_error", str(e))


def run_test(endpoint, post, token):
    """Test connection: the models the server offers."""
    try:
        post("test_done", (endpoint, list_models(endpoint), None))
    except Exception as e:
        post("test_done", (endpoint, None, str(e)))


def run_doctor(post, token):
    """Help > Check Setup: the --doctor checks (they run other programs, so not on the window's time)."""
    from .. import compat
    try:
        post("doctor_done", compat.doctor())
    except Exception as e:
        log.warning("The setup check failed", exc_info=True)
        post("doctor_done", [("FAIL", "The setup check itself", f"{type(e).__name__}: {e}")])


def run_rebuild(folder, recent_dir, mode, post, token):
    """Read the notes in a folder into the library, in the background. mode: "first" (the
    first run of 0.70 or later) and "rebuild" (File > Rebuild Library from Folder) replace the
    library; "rescan" (the Library window, or a new output folder) only adds to it. Posts
    ("rebuild_progress", (done, total, mode)) as it reads, then ("rebuild_done", (result or
    None, error message or None, mode)): result is a Report, or (Report, Merged) for "rescan"."""
    from ..library_import import rebuild, rescan
    progress = lambda done, total: post("rebuild_progress", (done, total, mode))
    try:
        if mode == "rescan":
            result = rescan(folder, progress=progress, cancel=token.canceled)
        else:
            result = rebuild(folder, recent_dir, progress=progress, cancel=token.canceled)
        post("rebuild_done", (result, None if result else "Stopped.", mode))
    except Exception as e:
        log.warning("The library couldn't be read from %s", folder, exc_info=True)
        post("rebuild_done", (None, f"{type(e).__name__}: {e}", mode))


class JobRunner:
    """Starts jobs in background threads and passes their messages to the window thread.
    handlers maps a message kind to the window's function for it."""

    def __init__(self, root, handlers, on_error):
        self.root, self.handlers, self.on_error = root, handlers, on_error
        self.q = queue.Queue()
        self.job_id = 0        # messages from a stopped job are ignored
        self.token = None      # the running job's CancelToken
        self.kind = None       # "summary" or "ask"

    def start(self, kind, function, *args):
        """Start function(*args, post, token) in a thread for a new job."""
        self.job_id += 1
        self.kind = kind
        self.token = CancelToken()
        job, token = self.job_id, self.token

        def post(message, value=None):
            self.q.put((message, value, job))

        threading.Thread(target=function, args=(*args, post, token), daemon=True).start()
        return token

    def start_side_job(self, function, *args):
        """A job that isn't the running job (Test connection): its messages always arrive."""
        def post(message, value=None):
            self.q.put((message, value, None))

        threading.Thread(target=function, args=(*args, post, CancelToken()), daemon=True).start()

    def stop(self):
        """Stop the running job, and ignore anything it still sends."""
        if self.token is not None:
            self.token.cancel()   # also cuts the connection, so the AI server stops generating
        self.job_id += 1

    def poll(self):
        """Hand waiting messages to their handlers, then look again shortly. An error while
        handling one message is reported and the loop carries on, so the window never
        stops listening to its jobs."""
        try:
            while True:
                try:
                    kind, value, job = self.q.get_nowait()
                except queue.Empty:
                    break
                if job is not None and job != self.job_id:
                    continue  # from a job that was stopped
                try:
                    self.handlers[kind](value)
                except Exception as e:  # keep the window working, whatever went wrong
                    log.exception("Error while handling %r", kind)
                    self.on_error(kind, e)
        finally:
            try:
                self.root.after(50, self.poll)
            except Exception:
                pass  # the window is closing
