"""The AI client: talking to OpenAI-compatible servers (Strata, LM Studio, Ollama, Gemini, Groq,
OpenRouter, ...), streaming answers, choosing the model and finding its context length."""
import contextlib
import datetime
import email.utils
import http.client
import json
import logging
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import compat
from .config import (
    DEFAULT_MODEL,
    REQUEST_TIMEOUT,
    TEMPERATURE,
    TRUNCATED_CHARS_PER_TOKEN,
    USER_AGENT,
)
from .errors import (
    OVERFLOW_RE,
    AIError,
    BadResponse,
    Blocked,
    Canceled,
    ContextOverflow,
    Disconnected,
    EmptyAnswer,
    KeyRejected,
    ModelNotFound,
    NoModel,
    NotAChatModel,
    RateLimited,
    Rejected,
    ServerError,
    TooSlow,
    Unreachable,
    UsageLimit,
)
from .mdtext import whole_characters
from .models import Answer, is_local_server

log = logging.getLogger(__name__)


class CancelToken:
    """Shared between the window and a running job. cancel() also cuts the connection
    to the AI server, so a local server stops generating instead of finishing unseen."""

    def __init__(self):
        self.event = threading.Event()
        self.lock = threading.Lock()
        self.resp = None

    def canceled(self):
        return self.event.is_set()

    def check(self):
        if self.event.is_set():
            raise Canceled()

    def wait(self, seconds):
        """Sleep, but wake up (and raise Canceled) as soon as Stop is clicked."""
        if self.event.wait(seconds):
            raise Canceled()

    def attach(self, resp):
        """resp: an HTTP response, or anything with close()."""
        with self.lock:
            self.resp = resp
        if self.event.is_set():
            compat.force_close(resp)

    def detach(self):
        with self.lock:
            self.resp = None

    def cancel(self):
        self.event.set()
        with self.lock:
            resp = self.resp
        if resp is not None:
            compat.force_close(resp)


# ----- HTTP -----
class _SafeRedirects(urllib.request.HTTPRedirectHandler):
    """Follows redirects like urllib does, but leaves the API key out when one leads to
    another server, or from https to plain http (urllib would send it along)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            old, target = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(new.full_url)
            if ((old.hostname, old.port) != (target.hostname, target.port)
                    or (old.scheme == "https" and target.scheme != "https")):
                new.remove_header("Authorization")
        return new


_OPENER = urllib.request.build_opener(_SafeRedirects)

# The server hung up after the request was sent (a local server that ran out of memory or
# crashed, say). urllib passes these on as they are, not as a URLError.
_DROPPED = (http.client.HTTPException, ConnectionError)


def retry_after_seconds(value):
    """Seconds to wait, from a Retry-After header: a number of seconds or an HTTP date.
    None if it's missing or can't be read; never negative."""
    value = str(value or "").strip()
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = email.utils.parsedate_to_datetime(value)
        except (TypeError, ValueError, IndexError):
            return None
        if when is None:
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=datetime.timezone.utc)
        seconds = (when - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
    return seconds if seconds > 0 else 0.0   # also turns NaN into 0


def _open(url, api_key, payload=None, timeout=REQUEST_TIMEOUT, service="the server"):
    """Send a request to the AI server and return the open response. HTTP and network
    problems become the matching AIError; `service` names the server in its message."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", f"Bearer {api_key or 'local'}")
    req.add_header("User-Agent", USER_AGENT)
    base = url.split("/v1")[0]
    try:
        return _OPENER.open(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        with contextlib.closing(e):
            body = e.read(4096).decode("utf-8", errors="replace")[:500]
        if e.code == 403 and re.search(r"error code: 1\d{3}|cloudflare", body, re.I):
            raise Blocked(body, service=service, status=403) from None
        if e.code in (401, 403):
            raise KeyRejected(body, service=service, status=e.code) from None
        if e.code in (400, 413, 422) and OVERFLOW_RE.search(body):
            raise ContextOverflow(body, service=service, status=e.code) from None
        if e.code == 429:
            wait = retry_after_seconds(e.headers.get("Retry-After") if e.headers else None)
            raise RateLimited(body, service=service, status=429, retry_after=wait) from None
        wait = retry_after_seconds(e.headers.get("Retry-After") if e.headers else None)
        raise ServerError(body, service=service, status=e.code, retry_after=wait) from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            raise TooSlow(service=service) from None
        local = is_local_server(url)
        raise Unreachable(service=service, base=base, local=local, reason=e.reason) from None
    except (socket.timeout, TimeoutError):
        raise TooSlow(service=service) from None
    except _DROPPED as e:
        raise Disconnected(service=service, local=is_local_server(url), reason=_reason(e)) from None


def _reason(error):
    """A dropped connection's error in a few words, e.g. 'RemoteDisconnected'."""
    text = str(error).strip()
    return f"{type(error).__name__}: {text}" if text else type(error).__name__


def _request(url, api_key, payload=None, timeout=REQUEST_TIMEOUT, service="the server"):
    """Send a request and return the JSON answer."""
    resp = _open(url, api_key, payload, timeout, service)
    try:
        with resp:
            return json.loads(resp.read().decode("utf-8"))
    except (socket.timeout, TimeoutError):
        raise TooSlow(service=service) from None
    except _DROPPED as e:
        raise Disconnected(service=service, local=is_local_server(url), reason=_reason(e)) from None
    except json.JSONDecodeError:
        raise BadResponse(service=service, kind="json") from None


def _get_json(url, api_key, payload=None, timeout=5):
    """_request, or None if anything goes wrong (for optional questions to the server)."""
    try:
        return _request(url, api_key, payload, timeout=timeout)
    except Exception:
        return None


# ----- answers -----
def strip_think(text):
    """A finished answer without its <think>...</think> reasoning, including an unclosed
    <think> (an answer cut off while the model was still reasoning)."""
    return re.sub(r"<think>.*?(?:</think>|\Z)", "", text or "", flags=re.S).strip()


class ThinkFilter:
    """Hides <think>...</think> reasoning that some models put in their answer,
    even when the tags arrive split across streamed pieces."""
    OPEN, CLOSE = "<think>", "</think>"

    def __init__(self):
        self.buf, self.inside = "", False

    def feed(self, text):
        self.buf += text
        out = []
        while True:
            if self.inside:
                i = self.buf.find(self.CLOSE)
                if i == -1:
                    self.buf = self.buf[-(len(self.CLOSE) - 1):]
                    break
                self.buf, self.inside = self.buf[i + len(self.CLOSE):], False
            else:
                i = self.buf.find(self.OPEN)
                if i == -1:  # hold back a possible half-arrived "<think"
                    keep = next((k for k in range(len(self.OPEN) - 1, 0, -1)
                                 if self.buf.endswith(self.OPEN[:k])), 0)
                    out.append(self.buf[:len(self.buf) - keep])
                    self.buf = self.buf[len(self.buf) - keep:]
                    break
                out.append(self.buf[:i])
                self.buf, self.inside = self.buf[i + len(self.OPEN):], True
        return "".join(out)

    def flush(self):
        out = "" if self.inside else self.buf
        self.buf = ""
        return out


def _as_dict(value):
    return value if isinstance(value, dict) else {}


def _first_choice(obj):
    """The first of a streamed event's choices, or {} if it has none (or they're malformed)."""
    choices = obj.get("choices")
    return _as_dict(choices[0]) if isinstance(choices, list) and choices else {}


def _stream_error(error, service):
    if OVERFLOW_RE.search(str(error)):
        return ContextOverflow(str(error), service=service)
    return ServerError(str(error), service=service)


def _read_stream(resp, on_text, on_thinking=None, cancel=None, service="the server", local=False):
    """Read a streamed (server-sent events) answer, passing new text to on_text as it
    arrives. If the server sends a normal answer instead, it is passed on all at once.
    Returns an Answer. If the server hangs up part-way, the text so far is returned as an
    incomplete answer; with no text yet, Disconnected is raised."""
    filt, parts, started = ThinkFilter(), [], False
    finish, usage = None, None
    streamed = ended = False   # streamed: server-sent events; ended: the [DONE] line arrived
    dropped = False            # the server hung up part-way

    def emit(text, final=False):
        nonlocal started
        text = (text if final else filt.feed(text))
        if not started:
            text = text.lstrip()
            started = bool(text)
        if text:
            parts.append(text)
            on_text(text)

    try:
        with resp:
            if "event-stream" in resp.headers.get("Content-Type", ""):
                streamed = True
                lines = (raw.decode("utf-8", errors="replace") for raw in resp)
            else:
                body = resp.read().decode("utf-8", errors="replace")
                if body.lstrip().startswith("data:"):
                    streamed = True
                    lines = body.splitlines()
                else:  # the server didn't stream
                    data = None
                    try:
                        data = json.loads(body)
                        choice = data["choices"][0]
                        content = choice["message"].get("content") or ""
                        if not isinstance(content, str):
                            raise TypeError("content isn't text")
                        emit(content)
                        finish, usage = choice.get("finish_reason"), data.get("usage")
                    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                        if isinstance(data, dict) and data.get("error"):
                            raise _stream_error(data["error"], service) from None
                        raise BadResponse(body[:300], service=service) from None
                    lines = []
            for line in lines:
                if cancel is not None:
                    cancel.check()
                line = line.strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    ended = True
                    break
                try:
                    obj = json.loads(data)
                except ValueError:
                    continue
                if not isinstance(obj, dict):   # not an event this program knows: skip it
                    continue
                if obj.get("error"):
                    raise _stream_error(obj["error"], service)
                if obj.get("usage"):
                    usage = obj["usage"]
                choice = _first_choice(obj)
                finish = choice.get("finish_reason") or finish
                delta = _as_dict(choice.get("delta")) or _as_dict(choice.get("message"))
                if on_thinking and (delta.get("reasoning_content") or delta.get("reasoning")):
                    on_thinking()
                content = delta.get("content")
                if isinstance(content, str) and content:
                    emit(content)
    except (socket.timeout, TimeoutError):
        raise TooSlow(service=service) from None
    except _DROPPED as e:
        if cancel is not None and cancel.canceled():   # Stop cut the connection
            raise Canceled() from None
        if not "".join(parts).strip():
            raise Disconnected(service=service, local=local, reason=_reason(e)) from None
        log.warning("%s hung up part-way through its answer (%s)", service, _reason(e))
        dropped = True
    emit(filt.flush(), final=True)
    # Neither a reason to finish nor [DONE]: the connection dropped, or the server stopped
    incomplete = dropped or (streamed and not ended and finish is None)
    if incomplete and not dropped:
        log.warning("%s's answer stopped without a finish signal", service)
    return Answer(whole_characters("".join(parts)).strip(), cut_off=finish == "length", incomplete=incomplete,
                  prompt_tokens=usage.get("prompt_tokens") if isinstance(usage, dict) else None)


# ----- models -----
def _is_loaded(m):
    """True/False if the model entry says whether it is loaded, None if it doesn't say."""
    if isinstance(m.get("loaded"), bool):
        return m["loaded"]
    state = str(m.get("status") or m.get("state") or "").lower()
    if state:
        return state in ("loaded", "running", "ready", "active")
    return None


# Models that can't write summaries: embeddings, speech-to-text and text-to-speech (Groq's
# "orpheus"), safety classifiers ("prompt-guard", "safeguard") and tool-call-only models.
_NOT_CHAT_RE = re.compile(r"embed|rerank|whisper|tts|bge-|minilm|e5-|clip|moderation|"
                          r"orpheus|playai|speech|audio|guard|classif|tool-?call", re.I)
# A server saying the model can't do chat (it's a speech, safety or other special model)
_NOT_CHAT_MODEL_RE = re.compile(r"(does not|doesn't|not) support (the )?chat|not a chat model|"
                                r"chat completions? (is |are )?not supported|text-to-speech|"
                                r"only supports? (audio|speech|transcription)|"
                                r"requires? a non-empty .?tools.? (array|list)|"
                                r"can only respond with a tool", re.I)


def can_chat(model_id):
    """False for embedding, speech and other models that can't write a summary."""
    return not _NOT_CHAT_RE.search(model_id or "")


def _server_root(server):
    return re.sub(r"/v1/?$", "", server.rstrip("/"))


def _same_model(a, b):
    a, b = (a or "").lower(), (b or "").lower()
    if not a or not b:
        return False
    return (a == b or (a.split(":")[0] == b.split(":")[0] and ":latest" in a + b)
            or a.endswith("/" + b) or b.endswith("/" + a))


def _positive_int(value):
    return value if isinstance(value, int) and value > 0 else None


def list_models(endpoint):
    """The IDs of the models the server offers, loaded models first."""
    data = _request(endpoint.server.rstrip("/") + "/models", endpoint.api_key, timeout=10,
                    service=endpoint.label)
    entries = [m for m in (data.get("data", []) if isinstance(data, dict) else [])
               if isinstance(m, dict) and m.get("id")]
    if any(_is_loaded(m) is not None for m in entries):
        loaded = [m["id"] for m in entries if _is_loaded(m)]
        return loaded + [m["id"] for m in entries if not _is_loaded(m)]
    ids = [m["id"] for m in entries]
    # LM Studio (with just-in-time loading) and Ollama list every downloaded model here
    # without saying which one is loaded, so ask their own model lists.
    if len(ids) > 1 and endpoint.local:
        running = loaded_models(endpoint)
        if running:
            loaded = [i for i in ids if any(_same_model(i, r) for r in running)]
            return loaded + [i for i in ids if i not in loaded]
    return ids


def loaded_models(endpoint):
    """Names of the models a local server has loaded right now, from LM Studio's or
    Ollama's own model lists. Empty if the server doesn't have those lists."""
    root, key = _server_root(endpoint.server), endpoint.api_key
    for path in compat.LM_STUDIO_MODEL_LISTS:
        data = _get_json(root + path, key, timeout=3)
        entries = (data.get("data") or data.get("models") or []) if isinstance(data, dict) else []
        names = [m.get("id") or m.get("key") or m.get("model_key") for m in entries
                 if isinstance(m, dict) and (str(m.get("state") or "").lower() == "loaded"
                                             or m.get("loaded_instances"))]
        if any(names):
            return [n for n in names if n]
    data = _get_json(root + compat.OLLAMA_RUNNING_MODELS, key, timeout=3)
    models = data.get("models") if isinstance(data, dict) else None
    return [n for n in (m.get("name") or m.get("model") for m in models or [] if isinstance(m, dict)) if n]


def auto_choice(chat_models, auto_filter=None, prefer=None, router=False):
    """The model "auto" uses from a server's chat models: the service's recommended one
    (prefer) when the server has it, or always when it's a router that picks a model itself
    (OpenRouter's openrouter/free); otherwise the first (the loaded one, for local servers)."""
    if prefer and prefer.lower() != DEFAULT_MODEL and (router or prefer in chat_models):
        return prefer
    if auto_filter:
        chat_models = [m for m in chat_models if m.endswith(auto_filter)]
    return chat_models[0] if chat_models else None


def resolve_model(endpoint):
    """The model to use: the Model box, or for "auto" (or an empty box) the service's
    recommended model if the server has it, else the one it has loaded. The preset's
    auto_filter (e.g. ":free") limits "auto" to models whose names end with it."""
    model = (endpoint.model or "").strip()
    if model and model.lower() != DEFAULT_MODEL:
        return model
    prefer, router = endpoint.preset.get("model"), endpoint.preset.get("router")
    if router and prefer and prefer.lower() != DEFAULT_MODEL:
        return prefer
    chosen = auto_choice([m for m in list_models(endpoint) if can_chat(m)],
                         endpoint.preset.get("auto_filter"), prefer)
    if not chosen:
        raise NoModel(service=endpoint.label)
    return chosen


def detect_context(endpoint, warm_up=True, cancel=None):
    """The context length (in tokens) the server has loaded the model with, or None.
    Asks, in turn: the OpenAI model list, LM Studio, Ollama, and llama.cpp-style /props.
    If nothing answers, a tiny request loads the model and the questions are asked again."""
    server, key, model = endpoint.server, endpoint.api_key, endpoint.model
    root = _server_root(server)

    def ask_servers():
        data = _get_json(server.rstrip("/") + "/models", key)
        for m in (data or {}).get("data", []) if isinstance(data, dict) else []:
            if isinstance(m, dict) and _same_model(m.get("id"), model):
                # (max_input_tokens: Anthropic's model list, for Claude as a Custom server)
                for name in ("loaded_context_length", "context_length", "n_ctx", "max_model_len",
                             "max_input_tokens"):
                    if _positive_int(m.get(name)):
                        return m[name]
        if not endpoint.local:   # LM Studio's, Ollama's and llama.cpp's own lists are local only
            return None
        for path in compat.LM_STUDIO_MODEL_LISTS:
            data = _get_json(root + path, key)
            entries = (data.get("data") or data.get("models") or []) if isinstance(data, dict) else []
            for m in entries:
                if not isinstance(m, dict):
                    continue
                if not _same_model(m.get("id") or m.get("key") or m.get("model_key"), model):
                    continue
                if _positive_int(m.get("loaded_context_length")):
                    return m["loaded_context_length"]
                for inst in m.get("loaded_instances") or []:
                    ctx = _positive_int(((inst or {}).get("config") or {}).get("context_length"))
                    if ctx:
                        return ctx
        data = _get_json(root + compat.OLLAMA_RUNNING_MODELS, key)
        for m in (data or {}).get("models", []) if isinstance(data, dict) else []:
            if _same_model(m.get("name") or m.get("model"), model) and _positive_int(m.get("context_length")):
                return m["context_length"]
        data = _get_json(root + compat.LLAMA_CPP_PROPS, key)
        if isinstance(data, dict):
            ctx = _positive_int((data.get("default_generation_settings") or {}).get("n_ctx")) \
                or _positive_int(data.get("n_ctx"))
            if ctx:
                return ctx
        return None

    ctx = ask_servers()
    if ctx is None and warm_up:   # many servers only load the model on the first request
        done = threading.Event()

        def load():
            _get_json(server.rstrip("/") + "/chat/completions", key,
                      {"model": model, "messages": [{"role": "user", "content": "Hi"}],
                       "max_tokens": 1, "stream": False}, timeout=300)
            done.set()

        threading.Thread(target=load, daemon=True).start()
        while not done.wait(0.2):  # loading a model can take minutes: let Stop interrupt
            if cancel is not None:
                cancel.check()
        ctx = ask_servers()
    return ctx


# ----- asking -----
class _RetryPolicy:
    """What to do when a request fails.
    - "Too many requests" (free tiers): wait as long as the service asks, then try again.
    - A busy server (HTTP 502, 503, 504, 529, such as Gemini's "overloaded" or llama.cpp's
      "Loading model"): wait a little and try again, twice at most. Not 500: local servers
      use it for real failures (not enough memory, say), which waiting doesn't fix.
    - Some servers refuse settings others accept (newer reasoning models refuse a custom
      temperature; some servers refuse reasoning_effort or stream_options). When the error
      names one of those settings, drop it and try again. When it names none, drop all of
      them at once and try once more, so a request that fails for another reason costs one
      extra request, not three.
    Anything else is raised."""
    MAX_WAITS = 4          # "too many requests" waits per request
    LONGEST_WAIT = 120     # seconds; a longer wait is reported instead
    DEFAULT_WAIT = 20      # when the service doesn't say how long
    BUSY_STATUSES = (502, 503, 504, 529)
    BUSY_WAITS = (5, 15)   # seconds before each new try at a busy server
    MAX_ADJUSTMENTS = 3    # settings dropped per request
    OPTIONAL = ("stream_options", "temperature", "reasoning_effort")
    # how servers name each optional setting in their error messages (spaces removed)
    NAMED_AS = {"stream_options": ("stream_options", "include_usage", "streamoptions"),
                "temperature": ("temperature",),
                "reasoning_effort": ("reasoning_effort", "reasoningeffort", "reasoning", "effort")}

    def __init__(self, service, model, payload, on_wait=None, cancel=None):
        self.service, self.model, self.payload = service, model, payload
        self.on_wait, self.cancel = on_wait, cancel
        self.waits = self.busy_tries = self.adjustments = 0
        self.dropped_all = False

    def handle(self, error):
        """Get ready to send the request again, or raise if it shouldn't be."""
        if isinstance(error, ContextOverflow):
            raise error
        if isinstance(error, RateLimited):
            self._wait(error)
        elif isinstance(error, ServerError) and error.status in self.BUSY_STATUSES:
            self._busy(error)
        else:
            self._adjust(error)

    def _sleep(self, seconds, message):
        if self.on_wait:
            self.on_wait(message)
        if self.cancel is not None:
            self.cancel.wait(seconds)
        else:
            time.sleep(seconds)

    def _wait(self, error):
        wait = error.retry_after if error.retry_after is not None else self.DEFAULT_WAIT
        if wait > self.LONGEST_WAIT:   # the service says how long: tell the user instead of guessing
            raise UsageLimit(str(error), service=self.service, status=429, wait=wait) from None
        if self.waits >= self.MAX_WAITS:
            raise UsageLimit(str(error), service=self.service, status=429) from None
        self.waits += 1
        self._sleep(wait + 1, f"{self.service}'s free-tier limit reached. Waiting {int(wait) + 1} seconds")

    def _busy(self, error):
        if self.busy_tries >= len(self.BUSY_WAITS):
            raise error
        wait = error.retry_after if error.retry_after is not None else self.BUSY_WAITS[self.busy_tries]
        if wait > self.LONGEST_WAIT:
            raise error
        self.busy_tries += 1
        self._sleep(wait, f"{self.service} is busy (HTTP {error.status}). Trying again in {int(wait)} seconds")

    def _adjust(self, error):
        self.adjustments += 1
        text = str(error)
        squashed = text.lower().replace(" ", "")
        if error.status in (400, 404) and ('"param":"model"' in squashed or "modelid" in squashed
                                           or "model_not_found" in squashed):
            raise ModelNotFound(service=self.service, status=error.status, model=self.model) from None
        if error.status in (400, 404, 422) and _NOT_CHAT_MODEL_RE.search(text):
            raise NotAChatModel(text, service=self.service, status=error.status, model=self.model) from None
        if error.status not in (400, 422):
            raise error
        payload = self.payload
        present = [k for k in self.OPTIONAL if k in payload]
        if self.adjustments > self.MAX_ADJUSTMENTS or not present:
            raise Rejected(text, service=self.service, status=error.status) from None
        named = [k for k in present if any(word in squashed for word in self.NAMED_AS[k])]
        if named:   # the server says which setting it refuses
            payload.pop(named[0])
        elif not self.dropped_all:   # it doesn't say: one more try without any of them
            for k in present:
                payload.pop(k)
            self.dropped_all = True
        else:
            raise Rejected(text, service=self.service, status=error.status) from None


def _send(url, endpoint, payload, on_text, on_thinking, cancel):
    """One request: streamed (and stoppable part-way) if payload says so."""
    service = endpoint.label
    if payload["stream"]:
        resp = _open(url, endpoint.api_key, payload, service=service)
        if cancel is None:
            return _read_stream(resp, on_text, on_thinking, service=service, local=endpoint.local)
        cancel.attach(resp)
        try:
            return _read_stream(resp, on_text, on_thinking, cancel, service, endpoint.local)
        except Exception:
            if cancel.canceled():
                raise Canceled() from None
            raise
        finally:
            cancel.detach()
    data = _request(url, endpoint.api_key, payload, service=service)
    try:
        choice = data["choices"][0]
        content = choice["message"].get("content") or ""
        if not isinstance(content, str):
            raise TypeError("content isn't text")
    except (KeyError, IndexError, TypeError, AttributeError):
        raise BadResponse(str(data)[:300], service=service) from None
    usage = data.get("usage")
    return Answer(whole_characters(strip_think(content)), cut_off=choice.get("finish_reason") == "length",
                  prompt_tokens=usage.get("prompt_tokens") if isinstance(usage, dict) else None)


def _check_read_all(answer, messages, context_tokens, service):
    """Some servers (Ollama) silently cut a request that is longer than the model's
    context. The number of tokens they say they read gives it away."""
    sent_chars = sum(len(m.get("content") or "") for m in messages)
    read = answer.prompt_tokens
    if not read or sent_chars <= 6000:
        return
    log.debug("%s read %s tokens of %s characters (%.2f characters per token; context %s)",
              service, read, sent_chars, sent_chars / read, context_tokens)
    if sent_chars / read > TRUNCATED_CHARS_PER_TOKEN or (context_tokens and read >= context_tokens * 0.97):
        log.info("Treating the request as cut short by %s", service)
        raise ContextOverflow(service=service, read=read)


def chat(endpoint, messages, *, on_text=None, on_thinking=None, temperature=TEMPERATURE,
         on_wait=None, cancel=None, context_tokens=None):
    """Ask the AI (endpoint: where and how). Returns an Answer. With on_text, the answer is
    streamed: on_text gets each new piece. on_wait(message) is called before waiting out a
    "too many requests" answer or a busy server; cancel (a CancelToken) stops the request
    part-way."""
    model = resolve_model(endpoint)   # (no request to the server if the model is already chosen)
    url = endpoint.server.rstrip("/") + "/chat/completions"
    if cancel is not None:
        cancel.check()
        if on_text is None:  # stream anyway: a streamed request can be stopped part-way
            on_text = lambda _piece: None
    payload = {"model": model, "messages": messages, "temperature": temperature, "stream": bool(on_text)}
    if on_text:
        payload["stream_options"] = {"include_usage": True}  # so we learn how much was read
    if endpoint.reasoning:
        payload["reasoning_effort"] = endpoint.reasoning
    policy = _RetryPolicy(endpoint.label, model, payload, on_wait, cancel)
    while True:
        try:
            answer = _send(url, endpoint, payload, on_text, on_thinking, cancel)
            break
        except AIError as e:
            if cancel is not None and cancel.canceled():
                raise Canceled() from None
            policy.handle(e)
    if not answer.text:
        raise EmptyAnswer(service=endpoint.label)
    _check_read_all(answer, messages, context_tokens, endpoint.label)
    return answer
