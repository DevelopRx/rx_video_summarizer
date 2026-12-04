"""Markdown notes: file names, folders, note properties and the 'done' sound."""

import datetime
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


# ----- text from outside (captions, the AI's answers, titles) in a note -----
# A "<" that starts an HTML tag, comment or declaration. <https://...> links are left alone.
_TAG_START = re.compile(r"<(?!https?://[^\s<>]+>)(?=[A-Za-z/!?])")
_INLINE_CODE = re.compile(r"(``[^\n]*?``|`[^`\n]*`)")
_FENCE = re.compile(r"^\s*(```|~~~)")


def escape_html(text):
    """One line of text with any HTML tag in it made harmless: "<img ...>" becomes
    "&lt;img ...>", which Markdown apps show as written instead of running it. Captions and
    the AI's answers come from outside, and Typora and Obsidian display HTML in notes.
    `code` is left as it is (Markdown shows it literally anyway)."""
    parts = _INLINE_CODE.split(text or "")
    return "".join(part if i % 2 else _TAG_START.sub("&lt;", part) for i, part in enumerate(parts))


def escape_html_md(md):
    """escape_html for every line of a Markdown text, except inside ``` code blocks."""
    out, in_code = [], False
    for line in (md or "").split("\n"):
        if _FENCE.match(line):
            in_code = not in_code
            out.append(line)
        else:
            out.append(line if in_code else escape_html(line))
    return "\n".join(out)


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


def front_matter(video, style=None):
    """Note properties (YAML front matter) for Obsidian and similar notes apps."""
    q = lambda v: json.dumps(str(v), ensure_ascii=False)  # a JSON string is valid YAML
    lines = ["---", f"title: {q(video.title or 'Untitled video')}"]
    if video.channel:
        lines.append(f"channel: {q(video.channel)}")
    if video.url:
        lines.append(f"url: {q(video.url)}")
    if video.date_iso:
        lines.append(f"published: {video.date_iso}")
    if video.duration:
        lines.append(f"duration: {q(fmt_ts(video.duration))}")
    if video.language and not video.is_english:
        lines.append(f"language: {q(video.language)}")
    if style:
        lines.append(f"style: {q(style)}")
    site = video.site or site_name(video.url)
    lines += [f"created: {datetime.date.today().isoformat()}", "tags:", f"  - {site.lower()}", "---", ""]
    return "\n".join(lines) + "\n"


def export_note(video, base_dir, file_name, make_markdown):
    """Write the note and its images. Layout:
        <output folder>/<video name>/<video name> - keypts.md   (or - short / - detailed ...)
        <output folder>/<video name>/_images/<video name>.jpg
    make_markdown(image_ref) produces the note's text. Returns the path of the .md file."""
    md_path = note_path(video, base_dir, file_name)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    image_ref = None
    data = video.thumb_bytes
    if data:
        img_dir = md_path.parent / IMAGES_DIR
        img_dir.mkdir(exist_ok=True)
        img_path = img_dir / (md_path.parent.name + _image_ext(data))  # shared by all styles
        img_path.write_bytes(data)
        image_ref = f"{IMAGES_DIR}/" + quote(img_path.name)
    md_path.write_text(make_markdown(image_ref), encoding="utf-8")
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


def open_in_file_manager(path):
    path = str(path)
    if sys.platform.startswith("win"):
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


# [12:34] that isn't a link already ([12:34](...)), so linking twice changes nothing
_BARE_TIME_RE = re.compile(TS_RE.pattern + r"(?!\()")


def links_for_times(md, video_url, max_seconds=0):
    """Turn [12:34] in Markdown text into links that open the video at that time.
    Times that are already links are left as they are."""
    def link(m):
        secs = parse_ts(m.group(1))
        if max_seconds and secs > max_seconds + 5:
            return m.group(0)
        return time_link(m.group(1), url_at(video_url, secs))
    return _BARE_TIME_RE.sub(link, md) if video_url else md
