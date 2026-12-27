"""The library: every video you exported, in one SQLite file (app_data/library.db), since 0.70.

It holds what your notes hold, so it can always be built again from the notes folder
(library_import.py): each video's details, transcript and translation, description and
thumbnail; for each style, the summary as you exported it; and the
questions and answers. A video you summarize but never export isn't kept.

Each call opens its own short connection, so the window and a background rebuild never
share one. Writes happen in a transaction: a crash leaves the library as it was before.
Search uses SQLite's full-text index (FTS5) when this Python has it, else a plain search.
"""
import contextlib
import datetime
import itertools
import json
import logging
import os
import re
import sqlite3
import time
from typing import NamedTuple

from .models import Answer, Video

log = logging.getLogger(__name__)

DB_NAME = "library.db"
SCHEMA_VERSION = 1
RECENT_COUNT = 5   # videos in the Recent menu; the Library window has them all


def db_path():
    """app_data/library.db, next to the settings file (read when called, so tests can move it)."""
    from . import history
    return history.SETTINGS_FILE.parent / DB_NAME


def exists():
    return db_path().is_file()


_fts = None


def has_fts():
    """True if this Python's SQLite has the full-text index (FTS5)."""
    global _fts
    if _fts is None:
        try:
            with contextlib.closing(sqlite3.connect(":memory:")) as con:
                con.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
            _fts = True
        except sqlite3.Error:
            _fts = False
    return _fts


_SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    key TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL DEFAULT '',
    published TEXT NOT NULL DEFAULT '',       -- '2026-03-15'
    record TEXT NOT NULL,                     -- Video.to_record() as JSON
    thumb BLOB,
    has_transcript INTEGER NOT NULL DEFAULT 1,
    opened REAL NOT NULL DEFAULT 0            -- last opened or exported (for Recent)
);
CREATE TABLE IF NOT EXISTS notes (
    key TEXT NOT NULL REFERENCES videos(key) ON DELETE CASCADE,
    style TEXT NOT NULL,
    summary TEXT NOT NULL,                    -- the summary as exported, without the note's header
    summarized TEXT NOT NULL DEFAULT '',      -- the day the AI wrote it ('' if not known)
    exported TEXT NOT NULL DEFAULT '',        -- the day the note was written
    path TEXT NOT NULL DEFAULT '',            -- where the note is
    flags TEXT NOT NULL DEFAULT '{}',         -- cut_off, incomplete, notes_cut
    PRIMARY KEY (key, style)
);
CREATE TABLE IF NOT EXISTS questions (
    key TEXT NOT NULL REFERENCES videos(key) ON DELETE CASCADE,
    pos INTEGER NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    flags TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (key, pos)
);
CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value TEXT);
"""
_SEARCH_COLUMNS = ("title", "channel", "summary", "transcript", "shownotes")


def connect(path=None):
    """A connection to the library, created and upgraded if needed. Use it in a with block
    (commits, or rolls back on an error) and close it afterwards: see _db()."""
    path = path or db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=15)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA journal_mode = WAL")
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise sqlite3.DatabaseError(f"The library was made by a newer version of the program "
                                        f"(format {version}); this one reads format {SCHEMA_VERSION}.")
        if version < SCHEMA_VERSION:
            with con:
                con.executescript(_SCHEMA)
                if has_fts():
                    con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(key UNINDEXED, "
                                + ", ".join(_SEARCH_COLUMNS) + ", tokenize='unicode61 remove_diacritics 2')")
                else:
                    con.execute("CREATE TABLE IF NOT EXISTS search (key TEXT, "
                                + ", ".join(f"{c} TEXT" for c in _SEARCH_COLUMNS) + ")")
                con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    except BaseException:
        con.close()
        raise
    return con


@contextlib.contextmanager
def _db(path=None):
    con = connect(path)
    try:
        with con:   # one transaction
            yield con
    finally:
        con.close()


def _flags(answer):
    return json.dumps({"cut_off": answer.cut_off, "incomplete": answer.incomplete,
                       "notes_cut": answer.notes_cut, **({"edited": True} if answer.edited else {})})


def _answer(text, flags, created=""):
    try:
        f = json.loads(flags or "{}")
    except ValueError:
        f = {}
    f = f if isinstance(f, dict) else {}
    return Answer(text, cut_off=bool(f.get("cut_off")), incomplete=bool(f.get("incomplete")),
                  notes_cut=bool(f.get("notes_cut")), created=created or "", edited=bool(f.get("edited")))


def _put_video(con, video, opened=None):
    record = json.dumps(video.to_record(), ensure_ascii=False)
    con.execute(
        "INSERT INTO videos (key, title, channel, published, record, thumb, has_transcript, opened) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(key) DO UPDATE SET title=excluded.title, "
        "channel=excluded.channel, published=excluded.published, record=excluded.record, "
        "thumb=COALESCE(excluded.thumb, videos.thumb), has_transcript=excluded.has_transcript, "
        "opened=MAX(videos.opened, excluded.opened)",
        (video.key, video.title or "", video.channel or "", video.date_iso or "", record,
         video.thumb_bytes, int(bool(video.text)), opened if opened is not None else time.time()))


def _put_note(con, key, style, summary, path="", exported=""):
    con.execute(
        "INSERT OR REPLACE INTO notes (key, style, summary, summarized, exported, path, flags) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (key, style, summary.text, summary.created or "", exported, str(path or ""), _flags(summary)))


def _put_questions(con, key, questions):
    con.execute("DELETE FROM questions WHERE key = ?", (key,))
    con.executemany("INSERT INTO questions (key, pos, question, answer, flags) VALUES (?, ?, ?, ?, ?)",
                    [(key, i, q, a.text, _flags(a)) for i, (q, a) in enumerate(questions)])


def _reindex(con, key):
    """Write the video's row in the search index again from what the library holds."""
    con.execute("DELETE FROM search WHERE key = ?", (key,))
    row = con.execute("SELECT title, channel, record FROM videos WHERE key = ?", (key,)).fetchone()
    if not row:
        return
    try:
        record = json.loads(row[2])
    except ValueError:
        record = {}
    transcript = " ".join(t for t in (record.get("text"), record.get("text_en")) if isinstance(t, str))
    summaries = "\n\n".join(r[0] for r in con.execute(
        "SELECT summary FROM notes WHERE key = ? ORDER BY style", (key,)))
    answers = "\n\n".join(f"{q}\n{a}" for q, a in con.execute(
        "SELECT question, answer FROM questions WHERE key = ? ORDER BY pos", (key,)))
    description = next((record[f] for f in ("show_notes", "description") if isinstance(record.get(f), str)), "")
    con.execute("INSERT INTO search (key, " + ", ".join(_SEARCH_COLUMNS) + ") VALUES (?, ?, ?, ?, ?, ?)",
                (key, row[0], row[1], (summaries + "\n\n" + answers).strip(), transcript, description))


def today():
    return datetime.date.today().isoformat()


def save_export(video, style, summary, note_path, questions=None):
    """Keep an exported note: the video, the summary in this style as exported (an Answer
    whose text is the note's summary, edits included), where the note is, and, if given,
    the questions and answers. Raises sqlite3.Error or OSError if it can't be written."""
    with _db() as con:
        _put_video(con, video)
        _put_note(con, video.key, style, summary, note_path, today())
        if questions is not None:
            _put_questions(con, video.key, questions)
        _reindex(con, video.key)


class VideoImport(NamedTuple):
    """One video for replace_all(): what a rebuild found in the notes folder."""
    video: Video
    notes: list           # [(style, Answer, note path, exported 'YYYY-MM-DD', opened timestamp)]
    questions: list       # [(question, Answer)]


def replace_all(videos, path=None):
    """Rebuild: empty the library and fill it with these VideoImports, in one transaction (if
    anything fails, the library is left as it was)."""
    with _db(path) as con:
        for table in ("search", "questions", "notes", "videos"):
            con.execute(f"DELETE FROM {table}")
        for item in videos:
            opened = max((n[4] for n in item.notes), default=0)
            _put_video(con, item.video, opened)
            for style, answer, note, exported, _opened in item.notes:
                _put_note(con, item.video.key, style, answer, note, exported)
            _put_questions(con, item.video.key, item.questions)
            _reindex(con, item.video.key)
        con.execute("INSERT OR REPLACE INTO meta (name, value) VALUES ('built', ?)", (today(),))


class Merged(NamedTuple):
    """What merge() changed."""
    videos: int      # videos added
    notes: int       # notes added to videos already kept (a style the library didn't have)
    moved: int       # notes the library had lost, found again (moved or renamed)


def _edited_notes(con, key):
    """The show notes you edited of a video in the library, or None."""
    row = con.execute("SELECT record FROM videos WHERE key = ?", (key,)).fetchone()
    try:
        notes = json.loads(row[0]).get("show_notes")
    except (ValueError, AttributeError):   # a damaged record
        return None
    return notes if isinstance(notes, str) else None


def merge(videos, path=None):
    """Rescan: add what a folder holds without taking anything out. New videos are added
    whole. For a video already kept: a style the library doesn't have is added, and a note
    whose file is gone is replaced by the one found (it was moved or renamed). A note the
    library knows where to find is left as it is. One transaction."""
    added = notes = moved = 0
    with _db(path) as con:
        for item in videos:
            key = item.video.key
            row = con.execute("SELECT has_transcript FROM videos WHERE key = ?", (key,)).fetchone()
            if row is None:
                opened = max((n[4] for n in item.notes), default=0)
                _put_video(con, item.video, opened)
                for style, answer, note, exported, _opened in item.notes:
                    _put_note(con, key, style, answer, note, exported)
                _put_questions(con, key, item.questions)
                _reindex(con, key)
                added += 1
                continue
            kept = dict(con.execute("SELECT style, path FROM notes WHERE key = ?", (key,)).fetchall())
            changed = False
            for style, answer, note, exported, _opened in item.notes:
                if style not in kept:
                    notes += 1
                elif not kept[style] or not os.path.isfile(kept[style]):
                    moved += 1
                else:
                    continue
                _put_note(con, key, style, answer, note, exported)
                changed = True
            if not row[0] and item.video.text:   # the library had no transcript; the folder has
                video = item.video
                if video.show_notes is None:   # yours stay, if the folder's notes have none (0.82)
                    video = video.replace(show_notes=_edited_notes(con, key))
                _put_video(con, video, 0)
                changed = True
            if changed:
                _reindex(con, key)
    return Merged(added, notes, moved)


class KeptVideo(NamedTuple):
    """A video from the library, with what was exported about it."""
    video: Video
    summaries: dict      # style -> Answer (as exported)
    questions: list      # [(question, Answer), ...]
    style: str | None    # the style exported last
    paths: dict          # style -> note path


def load(key):
    """The video with this key as a KeptVideo, or None if it isn't in the library."""
    with _db() as con:
        row = con.execute("SELECT record, thumb FROM videos WHERE key = ?", (key,)).fetchone()
        if not row:
            return None
        try:
            video = Video.from_record(json.loads(row[0]), key, row[1], need_text=False)
        except ValueError:
            video = None
        if video is None:
            return None
        notes = con.execute("SELECT style, summary, summarized, path, flags FROM notes WHERE key = ? "
                            "ORDER BY exported DESC, rowid DESC", (key,)).fetchall()
        questions = [(q, _answer(a, f)) for q, a, f in con.execute(
            "SELECT question, answer, flags FROM questions WHERE key = ? ORDER BY pos", (key,))]
    summaries = {style: _answer(text, flags, created) for style, text, created, _p, flags in notes}
    paths = {style: p for style, _t, _c, p, _f in notes}
    return KeptVideo(video, summaries, questions, notes[0][0] if notes else None, paths)


def recent(limit=RECENT_COUNT):
    """The videos opened or exported last: [{"key", "title", "channel"}], newest first."""
    with _db() as con:
        rows = con.execute("SELECT key, title, channel FROM videos ORDER BY opened DESC LIMIT ?",
                           (limit,)).fetchall()
    return [{"key": k, "title": t, "channel": c} for k, t, c in rows]


def touch(key):
    """Mark a video as just opened (it moves to the top of Recent)."""
    with _db() as con:
        con.execute("UPDATE videos SET opened = ? WHERE key = ?", (time.time(), key))


def exported_styles(key):
    """[(style, exported 'YYYY-MM-DD'), ...] for a video, newest first ([] if it isn't kept)."""
    with _db() as con:
        return con.execute("SELECT style, exported FROM notes WHERE key = ? ORDER BY exported DESC",
                           (key,)).fetchall()


def note_paths(key):
    """{style: path of its exported note} for a video ({} if it isn't kept)."""
    with _db() as con:
        return dict(con.execute("SELECT style, path FROM notes WHERE key = ?", (key,)).fetchall())


def known_paths():
    """Every note path the library knows (to tell whether a folder has notes it doesn't)."""
    with _db() as con:
        return {p for (p,) in con.execute("SELECT path FROM notes WHERE path != ''")}


def all_note_paths():
    """{key: {style: note path}} for every video, in one read (to compare a folder with)."""
    with _db() as con:
        paths = {}
        for key, style, path in con.execute("SELECT key, style, path FROM notes"):
            paths.setdefault(key, {})[style] = path
        return paths


def kept_brief(key):
    """(title, [(style, exported 'YYYY-MM-DD'), ...] newest first) for a kept video, or None."""
    with _db() as con:
        row = con.execute("SELECT title FROM videos WHERE key = ?", (key,)).fetchone()
        if not row:
            return None
        return row[0], con.execute("SELECT style, exported FROM notes WHERE key = ? "
                                   "ORDER BY exported DESC, rowid DESC", (key,)).fetchall()


class Entry(NamedTuple):
    """A video in the Library window's list."""
    key: str
    title: str
    channel: str
    site: str          # 'YouTube' or 'Rumble'
    url: str
    published: str     # '2026-03-15' ('' if not known)
    duration: int      # seconds (0 if not known)
    styles: tuple      # the styles exported, newest first
    summarized: str    # the day the newest summary was written ('' if not known)
    exported: str      # the day a note was last exported
    paths: dict        # style -> note path
    has_transcript: bool
    opened: float      # last opened or exported


def _record_fields(record):
    try:
        r = json.loads(record)
    except ValueError:
        r = {}
    r = r if isinstance(r, dict) else {}
    return r.get("site"), r.get("url"), r.get("duration")


def entries():
    """Every video in the library as an Entry, the most recently opened first."""
    with _db() as con:
        try:
            rows = con.execute(
                "SELECT key, title, channel, json_extract(record, '$.site'), json_extract(record, '$.url'), "
                "published, json_extract(record, '$.duration'), has_transcript, opened FROM videos "
                "ORDER BY opened DESC").fetchall()
        except sqlite3.OperationalError:   # this SQLite has no JSON functions: read the records
            rows = [(k, t, c, *_record_fields(r)[:2], p, _record_fields(r)[2], h, o) for k, t, c, p, r, h, o in
                    con.execute("SELECT key, title, channel, published, record, has_transcript, opened "
                                "FROM videos ORDER BY opened DESC")]
        notes = {}
        for key, style, summarized, exported, path in con.execute(
                "SELECT key, style, summarized, exported, path FROM notes ORDER BY exported DESC, rowid DESC"):
            notes.setdefault(key, []).append((style, summarized, exported, path))
    found = []
    for key, title, channel, site, url, published, duration, has_text, opened in rows:
        kept = notes.get(key, [])
        try:
            seconds = int(duration or 0)
        except (TypeError, ValueError):
            seconds = 0
        found.append(Entry(
            key, title or "Untitled video", channel or "", str(site or ("Rumble" if key.startswith("rumble-") else "YouTube")),
            str(url or ""), published or "", seconds, tuple(n[0] for n in kept),
            max((n[1] for n in kept), default="") or "", max((n[2] for n in kept), default="") or "",
            {n[0]: n[3] for n in kept}, bool(has_text), opened or 0))
    return found


def remove(key):
    """Take a video out of the library (its notes on disk are not touched)."""
    with _db() as con:
        con.execute("DELETE FROM search WHERE key = ?", (key,))
        con.execute("DELETE FROM videos WHERE key = ?", (key,))


def count():
    with _db() as con:
        return con.execute("SELECT COUNT(*) FROM videos").fetchone()[0]


NEAR_WORDS = 10   # "close together": at most this many other words in between
_HEAD, _BODY = "{title channel}", "{summary transcript shownotes}"


_WORD_RE = re.compile(r"[^\W_]+")
_TERM_RE = re.compile(r'["“”„]([^"“”„]*)(["“”„]?)|[^\W_]+')


def search_terms(text):
    """What to search for, each once: [(words, start)]. A word outside quotes is also found as
    the start of a longer one (start is True). Words in "quotes" are one term, found exactly:
    whole words, next to each other, in that order (0.75). Until the closing quote is typed,
    the last word may still be the start of one."""
    terms = []
    for m in _TERM_RE.finditer((text or "").lower()):
        if m.group(1) is None:
            terms.append((m.group(), True))
        elif words := _WORD_RE.findall(m.group(1)):
            terms.append((" ".join(words), not m.group(2)))
    return list(dict.fromkeys(terms))


def fts_query(text, where="near"):
    """What you typed as a safe FTS5 query: every word must be there (as the start of a
    word), and every phrase in quotes exactly; *, -, NEAR, OR and the like are just text,
    never query syntax. A phrase counts as one word below.

    where="anywhere": each word anywhere in the video's text. In a transcript of an hour, most
    words are somewhere, so two of them matched almost as many videos as "or" would (0.74).
    where="title": every word in the title or channel.
    where="near": the words close together, or some of them in the title or channel and the
    rest close together in the summaries, transcript or description."""
    quoted = [f'"{words}"' + "*" * start for words, start in search_terms(text)]
    if where == "title":
        return f"{_HEAD} : ({' AND '.join(quoted)})"
    if where == "anywhere" or len(quoted) < 2:
        return " AND ".join(quoted)
    # every way to split the words between the title and the rest; for a long search only the
    # simplest ones, as the number of ways doubles with each word
    count = len(quoted)
    sizes = range(count + 1) if count <= 5 else (0, 1, count - 1, count)
    ways = []
    for size in sizes:
        for body in itertools.combinations(quoted, size):
            head = [w for w in quoted if w not in body]
            parts = [f"{_HEAD} : ({' AND '.join(head)})"] if head else []
            if body:
                parts.append(f"{_BODY} : NEAR({' '.join(body)}, {NEAR_WORDS})")
            ways.append(f"({' AND '.join(parts)})")
    return " OR ".join(ways)


class Found(NamedTuple):
    key: str
    title: str
    channel: str
    published: str
    snippet: str


def search(text, limit=200, where="near"):
    """Videos matching every word, best first (titles count most): a list of Found. where is
    "near", "title" or "anywhere" (see fts_query); the plain search, without FTS5, can't tell
    how close words are, so there "near" is the same as "anywhere", and a phrase in quotes is
    found inside longer words too. An empty search lists every video, newest first.
    limit=None: every match."""
    limit = -1 if limit is None else limit   # SQLite: LIMIT -1 is no limit
    terms = search_terms(text)
    with _db() as con:
        if not terms:
            rows = con.execute("SELECT key, title, channel, published, '' FROM videos "
                               "ORDER BY opened DESC LIMIT ?", (limit,)).fetchall()
        elif has_fts():
            rows = con.execute(
                "SELECT v.key, v.title, v.channel, v.published, "
                "snippet(search, -1, '«', '»', '…', 24) FROM search JOIN videos v ON v.key = search.key "
                "WHERE search MATCH ? ORDER BY bm25(search, 0, 10.0, 5.0, 2.0, 1.0, 1.0) LIMIT ?",
                (fts_query(text, where), limit)).fetchall()
        else:
            columns = ("title", "channel") if where == "title" else _SEARCH_COLUMNS
            matches = " AND ".join("(" + " OR ".join(f"s.{c} LIKE ?" for c in columns) + ")" for _ in terms)
            params = [f"%{words}%" for words, _start in terms for _ in columns]
            rows = con.execute(f"SELECT v.key, v.title, v.channel, v.published, '' FROM search s "
                               f"JOIN videos v ON v.key = s.key WHERE {matches} ORDER BY v.opened DESC LIMIT ?",
                               (*params, limit)).fetchall()
    return [Found(*(r[:4]), re.sub(r"\s+", " ", r[4] or "").strip()) for r in rows]


def check():
    """For --doctor: (ok, message) about the library. Creates nothing: a library that isn't
    there yet is made the first time the window opens."""
    how = "full-text search" if has_fts() else "plain search (this Python's SQLite has no FTS5)"
    if not exists():
        return True, f"not made yet (the first time the program opens); {how}"
    try:
        with _db() as con:
            videos = con.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
            con.execute("SELECT COUNT(*) FROM search").fetchone()
    except (sqlite3.Error, OSError) as e:
        return False, f"{db_path()} couldn't be opened: {e}"
    return True, f"{videos} video{'s' if videos != 1 else ''} in {db_path()}, {how}"
