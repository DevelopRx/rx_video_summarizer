"""The data the program passes around. All of it is frozen (it can't be changed in place):
a job gets its own copy when it starts, and changes are made with .replace(), which gives a
new object. So the window and a job running in the background never change the same data."""
from __future__ import annotations

import dataclasses
import ipaddress
import urllib.parse
from dataclasses import dataclass, field

from .config import DEFAULT_MODEL


@dataclass(frozen=True)
class Answer:
    """An answer from the AI, with what the server reported about it."""
    text: str = ""
    cut_off: bool = False          # stopped at the server's output limit
    incomplete: bool = False       # the stream ended without the server saying it was finished
    prompt_tokens: int | None = None   # how many tokens of the request the server read
    notes_cut: bool = False        # long videos: some notes were cut short, so details may be missing
    created: str = ""              # summaries: the day it was written, '2026-12-18' ('' if not known)
    edited: bool = False           # summaries: you edited it (0.80), so it's shown exactly as you left it

    def __str__(self):
        return self.text

    def with_text(self, text):
        """The same answer with other text: every flag is kept."""
        return dataclasses.replace(self, text=text)

    def replace(self, **changes):
        return dataclasses.replace(self, **changes)


Paragraphs = tuple   # ((start_seconds, text), ...)


def _pairs(value, text_type=str):
    """((number, text), ...) from saved lists, skipping damaged entries; None if not a list."""
    if not isinstance(value, (list, tuple)):
        return None
    return tuple((p[0], p[1]) for p in value
                 if isinstance(p, (list, tuple)) and len(p) == 2
                 and isinstance(p[0], (int, float)) and isinstance(p[1], text_type))


@dataclass(frozen=True)
class Video:
    """A video's details and transcript, as downloaded (and kept for Recent)."""
    key: str                      # the video's ID ('rumble-<ID>' for Rumble): one per video
    url: str
    title: str = "Untitled video"
    id: str = ""
    site: str = "YouTube"
    channel: str = ""
    date: str = ""                # 'March 15, 2026'
    date_iso: str = ""            # '2026-03-15'
    duration: int = 0             # seconds
    views: int = 0                # the view count when it was downloaded (0: not known)
    thumbnail: str = ""           # the site's thumbnail link
    thumb_url: str = ""           # the link the thumbnail was downloaded from
    thumb_bytes: bytes | None = field(default=None, repr=False)
    source: str = ""              # 'creator captions', 'auto-generated captions', 'Rumble captions'
    language_code: str = ""
    language: str = ""
    is_english: bool = True
    text: str = ""                # the transcript in the video's language
    paras: Paragraphs = ()        # the same, as timestamped paragraphs
    chapters: Paragraphs = ()     # the creator's chapters: ((start_seconds, title), ...)
    text_en: str | None = None    # English translation (None if not needed or not made yet)
    paras_en: Paragraphs | None = None
    translated_by: str | None = None
    base_name: str | None = None  # the short name for its notes, chosen once
    description: str = ""         # the creator's description, for its show notes (shownotes.py)
    show_notes: str | None = None   # the show notes as you edited them (0.81; None: the description)

    def replace(self, **changes):
        return dataclasses.replace(self, **changes)

    @property
    def translated(self):
        return bool(self.paras_en or self.text_en)

    # ----- kept for Recent (the thumbnail is kept in a file of its own) -----
    def to_record(self):
        record = {f.name: getattr(self, f.name) for f in dataclasses.fields(self) if f.name != "thumb_bytes"}
        for name in ("paras", "chapters", "paras_en"):
            if record[name] is not None:
                record[name] = [list(p) for p in record[name]]
        return record

    @classmethod
    def from_record(cls, record, key, thumb_bytes=None, need_text=True):
        """A Video from a kept record, or None if it has no transcript (need_text=False: a
        video brought in from an old note without one is allowed). Fields of the wrong
        type (a damaged file) are left at their defaults."""
        if not isinstance(record, dict):
            return None
        if need_text and (not isinstance(record.get("text"), str) or not record["text"]):
            return None
        values = {"key": key, "thumb_bytes": thumb_bytes}
        for f in dataclasses.fields(cls):
            if f.name in values or f.name not in record:
                continue
            value = record[f.name]
            if f.name in ("paras", "chapters", "paras_en"):
                value = _pairs(value)
                if value is None and f.name != "paras_en":
                    value = ()
            elif f.name in ("duration", "views"):
                value = int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0
            elif f.name == "is_english":
                value = bool(value)
            elif not isinstance(value, str) and value is not None:
                continue
            values[f.name] = value
        values.setdefault("url", "")
        return cls(**values)


_LOCAL_SUFFIXES = (".localhost", ".local", ".lan", ".home", ".home.arpa", ".internal")
_SHARED = ipaddress.ip_network("100.64.0.0/10")   # carrier-grade NAT and Tailscale addresses


def is_local_server(server):
    """True for a server on this PC or the home network (localhost, 127.0.0.1, 192.168.x.x,
    a computer name such as 'mypc' or 'mypc.local'); False for one on the internet, such
    as api.openai.com. Local servers load models on demand and are asked for their context."""
    text = (server or "").strip()
    try:
        host = (urllib.parse.urlsplit(text if "://" in text else "http://" + text).hostname or "").lower()
    except ValueError:
        return False
    if not host:
        return False
    if host == "localhost" or host.endswith(_LOCAL_SUFFIXES) or ("." not in host and ":" not in host):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False   # a name on the internet
    return (address.is_loopback or address.is_private or address.is_link_local
            or (address.version == 4 and address in _SHARED))


@dataclass(frozen=True)
class Endpoint:
    """Where and how to ask the AI, as the Settings were when a job started."""
    service: str                  # 'Strata', 'Groq', 'Custom', ...
    server: str                   # the server's address
    api_key: str = field(default="", repr=False)   # never in a repr, a log line or a traceback
    model: str = DEFAULT_MODEL    # 'auto' until the job has chosen the model
    reasoning: str | None = None  # None: the service's default
    context: int | None = None    # the Context box, or None for 'auto'
    preset: dict = field(default_factory=dict, compare=False)   # the service's preset (config.SERVICES)

    @property
    def label(self):
        """How the service is named in messages."""
        return "the server" if self.service == "Custom" else self.service

    @property
    def local(self):
        """A local server (Strata, LM Studio, Ollama, or Custom) at a local address. Custom
        set to a cloud address, such as api.openai.com, is not local."""
        return bool(self.preset.get("local")) and is_local_server(self.server)

    def replace(self, **changes):
        return dataclasses.replace(self, **changes)


@dataclass(frozen=True)
class SummaryRequest:
    """Everything a summary job needs, fixed when it starts."""
    url: str
    key: str
    style: object                 # a stylebook.StyleSpec
    endpoint: Endpoint
    temperature: float
    name_hint: str | None = None  # a note name you typed for this video, kept over the AI's
    cached: Video | None = None   # the video, to use its transcript again (Regenerate)
    previous: Video | None = None  # Summarize downloads again: the video as it was, for its translation
    translate: bool = False       # Translate in Settings: a video in another language, into English (0.90)


@dataclass(frozen=True)
class QuestionRequest:
    """Everything an Ask video job needs, fixed when it starts."""
    video: Video
    question: str
    history: tuple                # ((question, Answer), ...) asked before
    endpoint: Endpoint
    summary: str = ""             # the summary shown, as extra context
    translate: bool = False       # as in SummaryRequest
