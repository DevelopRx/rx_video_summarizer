"""Markdown notes: file names, folders, note properties and the 'done' sound."""

import contextlib
import datetime
import html
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import quote

from .captions import TS_RE, fmt_ts, parse_ts, time_link
from .config import asset_path, default_output_dir
from .links import site_name, url_at
from .shownotes import format_views
# Text from outside (captions, the AI's answers, titles) in a note: how HTML and images in it
# are made harmless is explained in mdtext.py. (Imported here for the window and the tests.)
from .mdtext import CodeFences, escape_html, escape_html_md, escape_plain, whole_characters  # noqa: F401
from .stylebook import strip_style_suffix

log = logging.getLogger(__name__)


_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                   *(f"LPT{i}" for i in range(1, 10))}   # Windows can't use these as names


def safe_name(title, limit=80):
    """Make a video title usable as a Windows/macOS/Linux file or folder name."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "", title)
    name = re.sub(r"\s+", " ", name).strip()[:limit].rstrip(". ")
    stem, dot, rest = name.partition(".")
    if stem.strip().upper() in _RESERVED_NAMES:   # "CON" -> "CON_", "nul.txt" -> "nul_.txt"
        name = stem.rstrip() + "_" + dot + rest
    return name or "Untitled video"


EXPORT_THUMB_ZOOM = "33%"   # exported notes show the thumbnail at this size (Typora's zoom)
IMAGES_DIR = "_images"      # the note's thumbnail, next to the note




def thumbnail_markdown(title, image, url, zoom=None):
    """The note's thumbnail line, linked to the video: [![title](image)](url), or with zoom
    (e.g. "33%") an <img> that Typora shows at that size. "" without an image. The title
    comes from the video's page, so a tag in it is shown as text, never run."""
    if not image:
        return ""
    alt = re.sub(r"[\[\]]", "", title or "")
    if zoom:
        esc = lambda v: html.escape(str(v), quote=True)
        return f'<a href="{esc(url)}"><img src="{esc(image)}" alt="{esc(alt)}" style="zoom:{zoom};" /></a>'
    return f"[![{escape_plain(alt)}]({image})]({url})"


def _image_ext(data):
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ".jpg"


def shorten_title(title, max_chars=50):
    """Shorten a title without AI: drop (Official Video), [4K], #tags, emojis,
    '| Channel' endings, and cut at a word boundary."""
    t = re.sub(r"[(\[{][^)\]}]*[)\]}]", " ", title)
    t = re.sub(r"#\w+", " ", t)
    t = "".join(ch for ch in t if unicodedata.category(ch) not in ("So", "Sk", "Cs"))
    t = re.split(r"\s[|•]\s", t)[0]
    t = safe_name(t, limit=200)
    if len(t) > max_chars:
        t = t[:max_chars].rsplit(" ", 1)[0].rstrip(" -,;")
    return t or safe_name(title, limit=max_chars)


def _video_marks(video):
    """Text that identifies the video in its notes: its ID (in every link to it)."""
    marks = {video.id or "", re.sub(r"^rumble-", "", video.key or "")}
    return [m for m in marks if len(m) >= 6]


def folder_is_for(folder, video):
    """True if the folder can take this video's notes: it doesn't exist yet, has no notes,
    or its notes are about this video. Another video with the same name gets its own
    folder, so its thumbnail can't replace this one's."""
    if not folder.is_dir():
        return True
    notes = sorted(folder.glob("*.md"))[:20]
    marks = _video_marks(video)
    if not notes or not marks:
        return True
    for note in notes:
        try:
            text = note.read_text(encoding="utf-8", errors="replace")[:50_000]
        except OSError:
            continue
        if any(m in text for m in marks):
            return True
    return False


def note_path(video, base_dir, file_name=None):
    """<output folder>/<video name>/<note name>.md   (file_name: the note name; else the title)
    The folder uses the note name without its style ending, so the key points,
    short and detailed notes for one video end up in the same folder. If a different
    video already has a folder with that name, this one goes in "<video name> (2)"."""
    name = safe_name(file_name or video.title)
    folder_name = safe_name(strip_style_suffix(name))
    base = Path(base_dir or default_output_dir()).expanduser()
    folder = base / folder_name
    for n in range(2, 100):
        if folder_is_for(folder, video):
            break
        folder = base / f"{folder_name} ({n})"
    return folder / f"{name}.md"


def same_file(a, b):
    """True if the two paths name one file (case and slashes don't matter on Windows)."""
    same = lambda p: os.path.normcase(os.path.abspath(p))
    return same(a) == same(b)


def numbered_note(path):
    """A free name beside path for a second note of the same video and style (0.72):
    'Solar - keypts.md' -> 'Solar (2) - keypts.md', keeping the style ending last so the
    note's style is still read from its name. If none is free, path (Export then asks before
    replacing it)."""
    m = re.fullmatch(r"(.*?)( - [\w.-]+)?", path.stem)
    for n in range(2, 1000):
        candidate = path.with_name(f"{m.group(1)} ({n}){m.group(2) or ''}.md")
        if not candidate.exists():
            return candidate
    return path


def video_meta(video):
    """The line under the title: 'Published March 15, 2026  ·  12,345 views  ·  Channel'."""
    if not video:
        return ""
    return "  ·  ".join(x for x in (f"Published {video.date}" if video.date else "",
                                    format_views(getattr(video, "views", 0)), video.channel) if x)


def summary_date(created):
    """'2026-12-18' -> 'Summarized December 18, 2026' ('' if the date isn't known)."""
    try:
        day = datetime.date.fromisoformat(created or "")
    except (TypeError, ValueError):
        return ""
    return f"Summarized {day:%B} {day.day}, {day.year}"


def _yaml_value(v):
    return json.dumps(str(v), ensure_ascii=False)   # a JSON string is valid YAML


def front_matter(video, style=None, summarized=None, transcript=None, edited_notes=False):
    """Note properties (YAML front matter) for Obsidian and similar notes apps; every note has
    them (0.70), and a rebuild of the library reads them. summarized: the day the summary was
    written ('2026-12-18'); created is the day the note is made; transcript: the name of the
    video's transcript file, without .md. edited_notes: the note has the show notes as you
    edited them (0.81), so a rebuild keeps them instead of the description."""
    q = _yaml_value
    lines = ["---", f"title: {q(video.title or 'Untitled video')}"]
    if video.key:
        lines.append(f"id: {q(video.key)}")
    if video.channel:
        lines.append(f"channel: {q(video.channel)}")
    if video.url:
        lines.append(f"url: {q(video.url)}")
    if video.date_iso:
        lines.append(f"published: {video.date_iso}")
    if video.duration:
        lines.append(f"duration: {q(fmt_ts(video.duration))}")
    if getattr(video, "views", 0):
        lines.append(f"views: {int(video.views)}")
    if video.language and not video.is_english:
        lines.append(f"language: {q(video.language)}")
    if style:
        lines.append(f"style: {q(style)}")
    if summary_date(summarized):
        lines.append(f"summarized: {summarized}")
    if transcript:
        lines.append(f"transcript: {q(f'[[{transcript}]]')}")
    if edited_notes:
        lines.append("show_notes: edited")
    site = video.site or site_name(video.url)
    lines += [f"site: {q(site)}", f"created: {datetime.date.today().isoformat()}", "tags:",
              f"  - {site.lower()}", "---", ""]
    return "\n".join(lines) + "\n"


def write_file(path, data):
    """Write a file (text or bytes) so that a failure, such as a full disk, leaves the earlier
    file as it was (0.82): a new file is written first, and takes the old one's place when
    it's complete. Raises OSError if it can't."""
    path = Path(path)
    if isinstance(data, str):
        data = whole_characters(data).replace("\n", os.linesep).encode("utf-8")
    tmp = path.with_name(f"~{os.getpid()}.tmp")
    try:
        tmp.write_bytes(data)
        try:
            os.replace(tmp, path)
        except PermissionError:   # open in a program that lets others write it, but not replace it
            if not path.is_file():
                raise
            path.write_bytes(data)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink()


# ----- the transcript file: one per video, next to its notes (0.70) -----
TRANSCRIPT_SUFFIX = " - transcript"
EDITED_NOTES_HEADING = "## Show Notes (edited)"   # the last section of a transcript file (0.82)


def transcript_name(md_path):
    """The transcript file's name (without .md) for a note: '<folder name> - transcript'."""
    return md_path.parent.name + TRANSCRIPT_SUFFIX


def transcript_link(md_path):
    """The line at the end of a note that links to its transcript file."""
    name = transcript_name(md_path)
    return f"Transcript: [{escape_plain(name)}]({quote(name + '.md')})"


def _timed_lines(video, paras):
    """Timestamped paragraphs as Markdown, the chapters as ### headings (as the note's
    Transcript section was written up to 0.61)."""
    lines, chapters = [], list(video.chapters)
    for t, text in paras:
        while chapters and chapters[0][0] <= t + 1:
            _start, title = chapters.pop(0)
            lines += [f"### {escape_plain(title)}", ""]
        stamp = f"{time_link(fmt_ts(t), url_at(video.url, t))}  " if video.url else f"[{fmt_ts(t)}]  "
        lines += [f"{stamp}{escape_plain(text)}", ""]
    return lines


def transcript_markdown(video, created=""):
    """The video's transcript file: properties, the note's top lines (created: the day the
    summary was written, 0.86) without the image, the description, the chapters, the transcript
    and, for a translated video, the English translation first. It holds everything a rebuild
    of the library needs about the video besides the summaries, so a rebuild never depends on
    what was checked when a note was exported. Show notes you edited are its last section, and
    its show_notes property says whether there are any (0.82)."""
    from .shownotes import description_lines, markdown as description_markdown, note_markdown
    q = _yaml_value
    site = video.site or site_name(video.url)
    props = [("id", q(video.key)), ("title", q(video.title or "Untitled video")),
             ("channel", q(video.channel) if video.channel else None), ("url", q(video.url) if video.url else None),
             ("site", q(site)), ("published", video.date_iso or None),
             ("duration", q(fmt_ts(video.duration)) if video.duration else None),
             ("views", int(video.views) if getattr(video, "views", 0) else None),
             ("language", q(video.language) if video.language else None),
             ("captions", q(video.source) if video.source else None),
             ("translated_by", q(video.translated_by) if video.translated and video.translated_by else None),
             ("show_notes", "edited" if video.show_notes is not None else "original")]
    lines = ["---", *(f"{k}: {v}" for k, v in props if v is not None), "tags:", "  - transcript", "---", "",
             f"# {escape_plain(video.title or 'Untitled video')}", ""]
    meta = video_meta(video)
    if meta:
        lines += [escape_plain(meta), ""]
    if summary_date(created):
        lines += [summary_date(created), ""]
    if video.url:
        lines += [f"<{video.url}>", ""]
    if description_lines(video.description):
        lines += [description_markdown(video.description).replace("## Show Notes", "## Description", 1).rstrip(), ""]
    if video.chapters:
        lines += ["## Chapters", ""] + [
            f"- {time_link(fmt_ts(t), url_at(video.url, t)) if video.url else f'[{fmt_ts(t)}]'} {escape_plain(title)}"
            for t, title in video.chapters] + [""]
    if video.paras_en:
        lines += [f"## Transcript (English, translated by {video.translated_by or 'YouTube'})", ""]
        lines += _timed_lines(video, video.paras_en)
        lines += [f"## Original transcript ({video.language or 'original language'})", ""]
    else:
        lines += ["## Transcript", ""]
    lines += _timed_lines(video, video.paras or (((0, video.text),) if video.text else ()))
    if video.show_notes is not None:   # last, as they can have any headings of their own
        lines.append(note_markdown(video).replace("## Show Notes", EDITED_NOTES_HEADING, 1) or EDITED_NOTES_HEADING)
    return "\n".join(lines).rstrip() + "\n"


def write_transcript(video, md_path, created=""):
    """Write the video's transcript file next to the note (only if it changed). created: the
    day the summary exported with it was written. Returns its
    path, or None for a video without a transcript (one brought in from an old note)."""
    if not video.text:
        return None
    path = md_path.parent / (transcript_name(md_path) + ".md")
    text = whole_characters(transcript_markdown(video, created))
    try:
        if path.read_text(encoding="utf-8") == text:
            return path
    except (OSError, UnicodeDecodeError):   # not there, or saved by another editor: write it again
        pass
    write_file(path, text)
    return path


def export_note(video, base_dir, file_name, make_markdown, md_path=None):
    """Write the note and its images. Layout:
        <output folder>/<video name>/<video name> - keypts.md   (or - short / - detailed ...)
        <output folder>/<video name>/_images/<video name>.jpg
    make_markdown(image_ref) produces the note's text. md_path: where the note goes, if already
    decided (the video's notes are kept somewhere); else from the names. Returns the .md path."""
    md_path = Path(md_path) if md_path else note_path(video, base_dir, file_name)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    image_ref = None
    data = video.thumb_bytes
    if data:
        img_dir = md_path.parent / IMAGES_DIR
        img_dir.mkdir(exist_ok=True)
        img_path = img_dir / (md_path.parent.name + _image_ext(data))  # shared by all styles
        write_file(img_path, data)
        image_ref = f"{IMAGES_DIR}/" + quote(img_path.name)
    write_file(md_path, make_markdown(image_ref))
    return md_path


# ----- the icon and the "done" sound, kept as files in the assets folder -----
DING_FILE = "ding.wav"   # played after Export Markdown


DING_DELAY = 1.0   # seconds: writing the note is so quick that an instant ding feels early


def play_ding(delay=DING_DELAY):
    """Play the 'done' sound after a short pause, without holding up the window. Does
    nothing if the sound file or a sound player is missing (and never falls back to
    Windows' default beep)."""
    sound = asset_path(DING_FILE)
    if sound is None:
        return

    def run():
        time.sleep(delay)
        try:
            if sys.platform.startswith("win"):
                import winsound
                winsound.PlaySound(str(sound), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
                return
            player = shutil.which("afplay") or shutil.which("paplay") or shutil.which("aplay")
            if player:
                subprocess.run([player, str(sound)], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=10, check=False)
        except Exception:
            log.debug("Couldn't play the sound", exc_info=True)
    threading.Thread(target=run, daemon=True).start()


# [12:34] that isn't a link already ([12:34](...)), so linking twice changes nothing
_BARE_TIME_RE = re.compile(TS_RE.pattern + r"(?!\()")


def links_for_times(md, video_url, max_seconds=0):
    """Turn [12:34] in Markdown text into links that open the video at that time.
    Times that are already links, and text in code blocks, are left as they are."""
    if not video_url:
        return md

    def link(m):
        secs = parse_ts(m.group(1))
        if max_seconds and secs > max_seconds + 5:
            return m.group(0)
        return time_link(m.group(1), url_at(video_url, secs))
    fences = CodeFences()
    return "\n".join(line if fences.feed(line) else _BARE_TIME_RE.sub(link, line)
                     for line in md.split("\n"))
