"""Settings and recent videos, kept in the app_data folder next to the program between sessions."""

import contextlib
import json
import logging
import os
import re
import tempfile
import time
from typing import NamedTuple

from .config import DATA_FOLDER
from .models import Answer, Video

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
        tmp.write_text(json.dumps(settings, indent=2), encoding="utf-8")
        os.replace(tmp, SETTINGS_FILE)
    except OSError:
        log.warning("Couldn't save the settings to %s", SETTINGS_FILE, exc_info=True)


# --------------------------------------------------------------------------
# Recent videos: transcripts, summaries and questions kept between sessions
# --------------------------------------------------------------------------
HISTORY_LIMIT = 30   # videos kept; the oldest is removed when a new one comes in




def history_dir():
    """The folder for recent videos, next to the settings file."""
    return SETTINGS_FILE.parent / RECENT_FOLDER_NAME


def _history_name(key):
    return re.sub(r"[^\w-]", "_", str(key))[:100] or "video"


def _write_atomic(path, data):
    """Write a file in one step, so a crash can't leave half a file behind. The temporary
    file has a name of its own, so two windows saving at once can't write into each other's."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _write_json(path, data):
    _write_atomic(path, json.dumps(data, ensure_ascii=False).encode("utf-8"))


def _answer_record(answer):
    """What is kept of an Answer: its text and every flag the window shows a note for."""
    return {"text": answer.text, "cut_off": answer.cut_off, "incomplete": answer.incomplete,
            "notes_cut": answer.notes_cut}


def _answer_from(record):
    """An Answer from a kept record, or None if the record is damaged."""
    if isinstance(record, dict) and isinstance(record.get("text"), str):
        return Answer(record["text"], cut_off=bool(record.get("cut_off")),
                      incomplete=bool(record.get("incomplete")), notes_cut=bool(record.get("notes_cut")))
    return None


class KeptVideo(NamedTuple):
    """A video kept for Recent, with what was written about it."""
    video: Video
    summaries: dict      # style name -> Answer
    questions: list      # [(question, Answer), ...]
    style: str | None    # the style shown last


def recent_videos():
    """The kept videos, newest first: list of {"key", "title", "channel", "saved"}."""
    try:
        index = json.loads((history_dir() / "index.json").read_text(encoding="utf-8"))
        return [e for e in index if isinstance(e, dict) and e.get("key")]
    except (OSError, ValueError):
        return []


def _save_index(entries):
    """Write the index: newest first, one entry per video, at most HISTORY_LIMIT videos.
    The files of the videos that drop off the end are deleted, never those of one that's kept."""
    saved_at = lambda e: e.get("saved") if isinstance(e.get("saved"), (int, float)) else 0
    unique = {}
    for e in sorted(entries, key=saved_at, reverse=True):
        unique.setdefault(e["key"], e)
    entries = list(unique.values())
    keep, drop = entries[:HISTORY_LIMIT], entries[HISTORY_LIMIT:]
    kept_names = {_history_name(e["key"]) for e in keep}
    for e in drop:   # the oldest videos make room for new ones
        if _history_name(e["key"]) in kept_names:
            continue
        for ext in (".json", ".thumb"):
            try:
                (history_dir() / (_history_name(e["key"]) + ext)).unlink()
            except OSError:
                pass
    _write_json(history_dir() / "index.json", keep)


def save_video(video, summaries=None, questions=None, style=None):
    """Keep a video for next time: its transcript and translation, thumbnail, note name,
    the latest summary in each style, and the questions and answers. Returns True if saved."""
    if not video.key:
        return False
    folder, name = history_dir(), _history_name(video.key)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        record = {
            "video": video.to_record(),
            "summaries": {st: _answer_record(a) for st, a in (summaries or {}).items()},
            "questions": [[q, a.text, a.cut_off, a.incomplete] for q, a in questions or []],
            "style": style,
        }
        _write_json(folder / f"{name}.json", record)
        thumb, data = folder / f"{name}.thumb", video.thumb_bytes
        if data and (not thumb.is_file() or thumb.stat().st_size != len(data)):
            _write_atomic(thumb, data)   # also repairs a thumbnail cut short by an earlier crash
        entries = [e for e in recent_videos() if e["key"] != video.key]
        entries.append({"key": video.key, "title": video.title or "Untitled video",
                        "channel": video.channel or "", "saved": time.time()})
        _save_index(entries)
        return True
    except OSError:
        log.warning("Couldn't keep %s in %s", video.key, folder, exc_info=True)
        return False


def load_video(key):
    """A kept video as a KeptVideo, or None if it can't be read. Damaged parts of a kept
    copy are left out; one without its transcript is refused."""
    folder, name = history_dir(), _history_name(key)
    try:
        record = json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
        saved_video = record["video"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    try:
        thumb = (folder / f"{name}.thumb").read_bytes()
    except OSError:
        thumb = None
    video = Video.from_record(saved_video, key, thumb)
    if video is None:
        return None   # without the transcript there's nothing to show
    saved = record.get("summaries")
    summaries = {st: a for st, a in ((st, _answer_from(r)) for st, r in
                                     (saved.items() if isinstance(saved, dict) else ()))
                 if isinstance(st, str) and a is not None}
    saved = record.get("questions")
    # [question, answer, cut_off, incomplete] (copies kept by 0.50 and earlier have no "incomplete")
    questions = [(q[0], Answer(q[1], cut_off=bool(q[2]), incomplete=bool(q[3]) if len(q) == 4 else False))
                 for q in (saved if isinstance(saved, list) else ())
                 if isinstance(q, list) and len(q) in (3, 4) and isinstance(q[0], str) and isinstance(q[1], str)]
    style = record.get("style")
    return KeptVideo(video, summaries, questions, style if isinstance(style, str) else None)


def kept_video_files():
    """The kept videos' record files, from the folder itself, so a damaged index can't hide them."""
    try:
        return [f for f in history_dir().glob("*.json") if f.name != "index.json"]
    except OSError:
        return []


def forget_video(key):
    """Delete one kept video: its record, its thumbnail and its entry in the index."""
    name = _history_name(key)
    for ext in (".json", ".thumb"):
        with contextlib.suppress(OSError):
            (history_dir() / f"{name}{ext}").unlink()
    with contextlib.suppress(OSError):
        _save_index([e for e in recent_videos() if e["key"] != key])


def forget_videos():
    """Delete every kept video. Returns how many were deleted."""
    folder, count = history_dir(), len(kept_video_files())
    if folder.is_dir():
        for f in folder.iterdir():
            if f.suffix in (".json", ".thumb", ".tmp"):
                try:
                    f.unlink()
                except OSError:
                    pass
    return count
