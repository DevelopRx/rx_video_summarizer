"""Rebuild the library from the notes folder (0.70).

Every note the program has written can be read back: the YAML properties (always written
from 0.70; often missing before), the header (title, "Published ..." line, "Summarized ..."
line, the video's link, the thumbnail), the summary, and the sections the program adds after
it: ## Show Notes, ## Questions and ## Transcript (in the note up to 0.61). From 0.70 each
video also has '<name> - transcript.md' with its details, description and transcript.

The kept copies in app_data/recent_videos (0.61 and earlier) are used too, for videos that
have a note: they hold the transcript in both languages and the description at full quality.
Videos there without a note are not brought in: the library keeps only exported videos.

Nothing in the notes folder is changed. The result replaces the whole library, in one step.
"""
import datetime
import json
import os
import logging
import re
from pathlib import Path
from typing import NamedTuple

from . import library
from .captions import parse_ts
from .export import EDITED_NOTES_HEADING, TRANSCRIPT_SUFFIX
from .links import is_rumble, is_video_link, site_name, video_key
from .models import Answer, Video
from .shownotes import description_from_markdown
from .stylebook import STYLE_SUFFIX

log = logging.getLogger(__name__)

_YAML = re.compile(r"\A\ufeff?---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
_LINK_LINE = re.compile(r"^<(https?://[^\s<>]+)>$")
_ANY_LINK = re.compile(r"https?://[^\s<>()\[\]\"']+")
_THUMB_LINE = re.compile(r'^(?:<a href=.*<img |\\?\[!\[|!\[)')
_TIME = r"\d{1,2}(?::\d{2}){1,2}"
_LINKED_TIME = re.compile(rf"\[({_TIME})\]\((?:https?://[^)\s]*)?\)")
_TIMED_LINE = re.compile(rf"^(?:\[({_TIME})\](?:\([^)\s]*\))?)\s+(.*)$")
_CHAPTER_ITEM = re.compile(rf"^[-*]\s+\[({_TIME})\](?:\([^)\s]*\))?\s+(.+)$")
_TRANSCRIPT_LINK = re.compile(r"^Transcript: \[.*\]\(.*\.md\)\s*$")
_APP_SECTIONS = ("## Show Notes", "## Questions", "## Transcript")
# where a summary ends in the note, written only if the summary has a line like the ones above
# itself (0.89). A summary can't hold a comment: export writes its "<" as "&lt;"
SECTIONS_MARK = "<!-- end of summary -->"
# the gray notes the window adds under a summary (written as *[...]* in the note): the window
# adds them again from the summary's flags, so they aren't part of the summary
_WINDOW_NOTE = re.compile(r"^\*\[(?:The summary was cut off|The connection to the AI ended|"
                          r"Some notes on this long video)[^\n]*\]\*$")


def read_yaml(text):
    """(properties, the rest of the text). Values written by the program are JSON strings,
    dates and numbers; lists (tags) are skipped."""
    m = _YAML.match(text)
    if not m:
        return {}, text
    props = {}
    for line in m.group(1).split("\n"):
        kv = re.match(r"^([A-Za-z_][\w-]*):[ \t]*(.*?)\s*$", line)
        if not kv or not kv.group(2):
            continue
        value = kv.group(2)
        if value.startswith('"'):
            try:
                value = json.loads(value)
            except ValueError:
                value = value.strip('"')
        elif value.startswith("'") and value.endswith("'"):
            value = value[1:-1]
        props[kv.group(1)] = str(value)
    return props, text[m.end():]


def needs_mark(md):
    """True if a summary's Markdown has a heading that also starts one of the program's sections."""
    return any(line.strip() in _APP_SECTIONS for line in md.split("\n"))


def summary_from_markdown(md):
    """A summary as the window writes it in a note, back to its own text (times as [m:ss])."""
    return _plain(_unlink_times(md)).strip()


def _plain(text):
    """Text as the program wrote it back to what it was: &lt; and \\![ undone."""
    return text.replace("&lt;", "<").replace("\\![", "![")


def _unlink_times(text):
    """[12:34](https://...?t=754s) -> [12:34]: the window links times itself."""
    return _LINKED_TIME.sub(r"[\1]", text)


def _iso(date_text):
    """'March 15, 2026' -> '2026-03-15' ('' if it isn't such a date)."""
    try:
        return datetime.datetime.strptime(date_text.strip(), "%B %d, %Y").date().isoformat()
    except ValueError:
        return ""


def _display(iso):
    try:
        d = datetime.date.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    return f"{d:%B} {d.day}, {d.year}"


def _meta(line):
    """'Published March 15, 2026  ·  12,345 views  ·  Channel' -> (date, views, channel)."""
    date, views, channel = "", 0, ""
    for part in re.split(r"\s+·\s+", line.strip()):
        if part.startswith("Published "):
            date = part[len("Published "):].strip()
        elif re.fullmatch(r"[\d,]+ views?", part):
            views = int(re.sub(r"\D", "", part))
        elif part:
            channel = part
    return date, views, channel


def timed_paragraphs(lines):
    """([(seconds, text), ...], [(seconds, chapter title), ...]) from transcript lines:
    '[0:00](link)  text' paragraphs and '### chapter' headings (a chapter starts at the next
    paragraph). A transcript of one paragraph without a time starts at 0."""
    paras, chapters, pending = [], [], []
    for line in lines:
        line = line.strip()
        if not line or (not paras and re.match(r"^(Translated from:|Transcript in )", line)):
            continue   # (the line the Transcript tab writes above a translation)
        heading = re.match(r"^#{3,6}\s+(.+)$", line)
        if heading:
            pending.append(_plain(heading.group(1)))
            continue
        m = _TIMED_LINE.match(line)
        start, text = (parse_ts(m.group(1)), m.group(2)) if m else (paras[-1][0] if paras else 0, line)
        for title in pending:
            chapters.append((start, title))
        pending = []
        if not m and paras:   # a line without a time continues the paragraph above
            paras[-1] = (paras[-1][0], paras[-1][1] + " " + _plain(text))
        else:
            paras.append((start, _plain(text)))
    return paras, chapters


def _sections(lines):
    """{'## Heading': [lines]} for the level-2 headings, in order, and the lines before the first."""
    found, current, before = {}, None, []
    for line in lines:
        if re.match(r"^##\s+\S", line) and not line.startswith("###"):
            current = line.strip()
            found.setdefault(current, [])
            continue
        (found[current] if current else before).append(line)
    return before, found


def _question_lines(lines):
    """The lines of a note's Questions section. An answer can have ## headings of its own (0.87),
    so it goes on to the end of the note, or to the transcript that notes had up to 0.61."""
    for n, line in enumerate(lines):
        if line.strip() == "## Questions" and next(
                (l.strip() for l in lines[n + 1:] if l.strip()), "").startswith("**Q:"):
            rest = lines[n + 1:]
            return rest[:next((i for i, l in enumerate(rest) if l.strip() == "## Transcript"), len(rest))]
    return []


class NoteData(NamedTuple):
    props: dict
    title: str
    url: str
    key: str
    date: str            # 'March 15, 2026'
    views: int
    channel: str
    summarized: str      # '2026-12-18' or ''
    summary: str         # the summary without the header, times as [m:ss]
    chapters: list
    description: str
    questions: list      # [(question, answer text)]
    paras: list          # an embedded transcript (up to 0.61)
    thumb_ref: str       # the thumbnail's path, relative to the note
    show_notes: str | None = None   # the show notes, if you edited them (0.81)


def parse_note(text):
    """What a note holds (see the top of this file). None if it has no video link."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    props, body = read_yaml(text)
    # the link to the transcript file (0.70) closes the note, whatever section comes last
    lines = [l for l in body.split("\n") if not _TRANSCRIPT_LINK.match(l.strip())]
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    title = ""
    if i < len(lines) and lines[i].startswith("# "):
        title = _plain(lines[i][2:].strip())
        i += 1
    date = channel = summarized = url = thumb = ""
    views, linked = 0, False   # linked: past the <link>, only the thumbnail can follow
    # the header: meta lines, the link, the thumbnail (each followed by an empty line)
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        link = _LINK_LINE.match(line)
        labeled = re.match(r"^[-*]\s+\*\*(Date|Channel|URL|Link|Views):\*\*\s*(.*)$", line, re.I)
        if linked and not _THUMB_LINE.match(line):   # the summary, whatever its first words (0.89)
            break
        if labeled:   # an early layout: "- **Date:** November 7, 2026", "- **URL:** <...>"
            label, value = labeled.group(1).lower(), labeled.group(2).strip()
            if label == "date":
                date = value
            elif label == "channel":
                channel = value
            elif label == "views":
                views = int(re.sub(r"\D", "", value) or 0)
            elif not url and is_video_link(value.strip("<>")):
                url = value.strip("<>")
        elif line.startswith("Summarized "):
            summarized = _iso(line[len("Summarized "):])
        elif link and not url:
            if is_video_link(link.group(1)):   # 0.73: a link to another site isn't a video
                url, linked = link.group(1), True
        elif _THUMB_LINE.match(line):
            src = re.search(r'src="([^"]+)"', line) or re.search(r"\]\(([^)\s]+)\)\]", line)
            thumb = src.group(1) if src else ""
            i += 1
            break
        elif not url and not line.startswith("#") and (" · " in line or line.startswith("Published ")
                                                         or len(line) < 120):
            date, views, channel = _meta(line)
        else:
            break
        i += 1
    rest = lines[i:]
    # Only a YouTube or Rumble video link makes the note a video's note (0.73): a shopping list
    # or a reading list with a web link in it is no video, and stays out of the library.
    if is_video_link(str(props.get("url") or "")):
        url = props["url"]
    if not url:
        url = next((m.group(0) for m in _ANY_LINK.finditer(body) if is_video_link(m.group(0))), "")
    if not url:
        return None
    key = props.get("id") or video_key(url)
    # the summary ends where the program's own sections begin
    marked = next((n for n, line in enumerate(rest) if line.strip() == SECTIONS_MARK), None)
    end = len(rest) if marked is None else marked
    for n, line in enumerate(rest if marked is None else ()):
        stripped = line.strip()
        if stripped in _APP_SECTIONS:
            following = next((l.strip() for l in rest[n + 1:] if l.strip()), "")
            if stripped != "## Questions" or following.startswith("**Q:"):
                end = n
                break
    summary_lines = []
    for line in rest[:end]:
        stripped = line.strip()
        if _TRANSCRIPT_LINK.match(stripped) or _WINDOW_NOTE.match(stripped):
            continue
        if _THUMB_LINE.match(stripped) and "_images/" in stripped:   # the thumbnail, lower down
            if not thumb:
                src = re.search(r'src="([^"]+)"', stripped) or re.search(r"\]\(([^)\s]+)\)\]", stripped)
                thumb = src.group(1) if src else ""
            continue
        summary_lines.append(line)
    summary = _plain(_unlink_times("\n".join(summary_lines))).strip()
    _before, sections = _sections(rest[end:])
    # chapters: the ## Chapters list the window puts above the summary
    chapters = []
    _b, top = _sections(rest[:end])
    for line in top.get("## Chapters", []):
        m = _CHAPTER_ITEM.match(line.strip())
        if m:
            chapters.append((parse_ts(m.group(1)), _plain(m.group(2).strip())))
    description = description_from_markdown("\n".join(sections.get("## Show Notes", [])))
    show_notes = None
    if props.get("show_notes") == "edited":   # they can hold headings: all up to the questions
        lines = [l for l in rest[end:]]
        until = next((n for n, l in enumerate(lines) if l.strip() == "## Questions" and next(
            (x.strip() for x in lines[n + 1:] if x.strip()), "").startswith("**Q:")), len(lines))
        start = next((n for n, l in enumerate(lines[:until]) if l.strip() == "## Show Notes"), None)
        show_notes = "" if start is None else description_from_markdown(
            _unlink_times("\n".join(lines[start + 1:until])))
        description = ""   # the creator's own words are in the transcript file
        sections = _sections(lines[until:])[1]
    questions, q, answer = [], None, []
    for line in _question_lines(rest[end:]):
        m = re.match(r"^\*\*Q:\s*(.*?)\*\*\s*$", line.strip())
        if m:
            if q is not None:
                questions.append((q, _plain(_unlink_times("\n".join(answer))).strip()))
            q, answer = _plain(m.group(1)), []
        elif q is not None:
            answer.append(line)
    if q is not None:
        questions.append((q, _plain(_unlink_times("\n".join(answer))).strip()))
    transcript = [l for l in sections.get("## Transcript", []) if not _TRANSCRIPT_LINK.match(l.strip())]
    paras, transcript_chapters = timed_paragraphs(transcript)
    if not chapters:
        chapters = transcript_chapters
    if props.get("published") and not date:
        date = _display(props["published"])
    if props.get("views", "").isdigit():
        views = int(props["views"])
    return NoteData(props, props.get("title") or title, url, key, date, views,
                    props.get("channel") or channel, props.get("summarized") or summarized, summary,
                    chapters, description, questions, paras, thumb, show_notes)


class TranscriptData(NamedTuple):
    props: dict
    title: str
    url: str
    key: str
    date: str
    views: int
    channel: str
    description: str
    chapters: list
    paras: list          # the original
    paras_en: list       # the English translation ([] if none)
    translated_by: str
    show_notes: str | None    # the show notes, if you edited them (0.82)


def parse_transcript(text):
    """A '<name> - transcript.md' file (0.70), or None if it has no video link."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    props, body = read_yaml(text)
    lines, show_notes = body.split("\n"), None
    if props.get("show_notes") == "edited":   # the last section, whatever headings it has
        start = next((n for n, l in enumerate(lines) if l.strip() == EDITED_NOTES_HEADING), len(lines))
        show_notes = description_from_markdown(_unlink_times("\n".join(lines[start + 1:])))
        lines = lines[:start]
    before, sections = _sections(lines)
    url = props.get("url") or next((m.group(1) for m in map(_LINK_LINE.match, (l.strip() for l in before)) if m), "")
    if not url or not is_video_link(str(url)):
        return None
    title = next((_plain(l[2:].strip()) for l in before if l.startswith("# ")), "")
    meta = next((l for l in before if l.startswith("Published ") or " · " in l), "")
    date, views, channel = _meta(meta) if meta else ("", 0, "")
    original, english, translated_by = [], [], props.get("translated_by", "")
    for heading, lines in sections.items():
        if heading.startswith("## Original transcript"):
            original = lines
        elif heading.startswith("## Transcript ("):
            english = lines
        elif heading == "## Transcript":
            original = lines
    paras, chapters_in_text = timed_paragraphs(original)
    paras_en, _c = timed_paragraphs(english)
    chapters = [(parse_ts(m.group(1)), _plain(m.group(2).strip())) for m in
                (_CHAPTER_ITEM.match(l.strip()) for l in sections.get("## Chapters", [])) if m]
    return TranscriptData(props, props.get("title") or title, url, props.get("id") or video_key(url),
                          _display(props.get("published", "")) or date,
                          int(props["views"]) if props.get("views", "").isdigit() else views,
                          props.get("channel") or channel,
                          description_from_markdown("\n".join(sections.get("## Description", []))),
                          chapters or chapters_in_text, paras, paras_en, translated_by, show_notes)


# ----------------------------------------------------------------------------------
def style_from_name(stem, props):
    """The style of a note: its YAML 'style', else its file name's ending ('... - detailed'),
    else 'Unknown style'. An ending made by hand from a known one ('detailed2') counts as it."""
    if props.get("style"):   # names were spelled differently once ("Detailed notes")
        return next((s for s in STYLE_SUFFIX if s.lower() == props["style"].lower()), props["style"])
    m = re.search(r" - ([\w.-]+)$", stem)
    if m:
        ending = m.group(1).lower()
        by_suffix = {v.lower(): k for k, v in STYLE_SUFFIX.items()}
        if ending in by_suffix:
            return by_suffix[ending]
        for suffix in sorted(by_suffix, key=len, reverse=True):
            if ending.startswith(suffix):
                return by_suffix[suffix]
    return "Unknown style"


class Report(NamedTuple):
    videos: int
    notes: int
    without_transcript: list   # titles
    duplicates: list           # (kept note, skipped note)
    unreadable: list           # (path, why)
    from_recent: int           # videos completed from the old Recent copies
    folder: str


def _thumb(note_path, ref):
    """The thumbnail's bytes: the picture the note shows, else the one picture in its _images
    folder named after the folder. Only files inside the note's folder are read."""
    from urllib.parse import unquote
    folder = note_path.parent.resolve()
    candidates = [folder / unquote(ref)] if ref else []
    candidates += sorted((folder / "_images").glob(folder.name + ".*")) if (folder / "_images").is_dir() else []
    for path in candidates:
        try:
            path = path.resolve()
            if path.is_file() and path.is_relative_to(folder) and path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                return path.read_bytes()
        except (OSError, ValueError):
            continue
    return None


def _read(path):
    """A note's text, also if another editor saved it in Windows' older encoding."""
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="cp1252", errors="replace")


def scan(folder, recent_dir=None, progress=None, cancel=None):
    """Read every note and transcript file under folder. Returns ([library.VideoImport], Report).
    progress(done, total) is called as it goes; cancel() returning True stops it (None is returned)."""
    folder = Path(folder)
    files = sorted(folder.rglob("*.md")) if folder.is_dir() else []
    notes, transcripts, unreadable = {}, {}, []
    for n, path in enumerate(files):
        if cancel and cancel():
            return None
        if progress and n % 10 == 0:
            progress(n, len(files))
        try:
            mtime = path.stat().st_mtime
            text = _read(path)
        except OSError as e:
            unreadable.append((str(path), str(e)))
            continue
        try:
            if path.stem.endswith(TRANSCRIPT_SUFFIX):
                data = parse_transcript(text)
                if data:
                    if data.key not in transcripts or mtime >= transcripts[data.key][0]:
                        transcripts[data.key] = (mtime, data)   # of two copies, the newest (0.89)
                continue
            data = parse_note(text)
        except Exception as e:   # one odd file mustn't stop the rebuild
            log.warning("Couldn't read %s", path, exc_info=True)
            unreadable.append((str(path), f"{type(e).__name__}: {e}"))
            continue
        if data is None:
            unreadable.append((str(path), "no video link in it"))
            continue
        notes.setdefault(data.key, []).append((path, data, mtime))
    recent = _recent_copies(recent_dir, set(notes))
    imports, without, duplicates, from_recent = [], [], [], 0
    for key, found in notes.items():
        found.sort(key=lambda f: f[2], reverse=True)   # newest first
        by_style, video_notes = {}, []
        for path, data, mtime in found:
            style = style_from_name(path.stem, data.props)
            if style in by_style:
                duplicates.append((str(by_style[style]), str(path)))
                continue
            by_style[style] = path
            exported = data.props.get("created") or datetime.date.fromtimestamp(mtime).isoformat()
            video_notes.append((style, Answer(data.summary, created=data.summarized), str(path), exported, mtime))
        try:
            video = _video(key, found, transcripts.get(key, (0, None))[1], recent.get(key))
        except Exception as e:   # as above: only this video is left out
            log.warning("Couldn't use the notes of %s", key, exc_info=True)
            unreadable += [(str(path), f"{type(e).__name__}: {e}") for path, _data, _mtime in found]
            continue
        if recent.get(key):
            from_recent += 1
        if not video.text:
            without.append(video.title)
        newest_qa = next((d.questions for _p, d, _t in found if d.questions), [])
        imports.append(library.VideoImport(video, video_notes, [(q, Answer(a)) for q, a in newest_qa]))
    if progress:
        progress(len(files), len(files))
    report = Report(len(imports), sum(len(i.notes) for i in imports), sorted(without), duplicates,
                    unreadable, from_recent, str(folder))
    return imports, report


def _recent_copies(recent_dir, keys):
    """The old Recent copies (0.61 and earlier) of videos that have notes: {key: Video}."""
    if not recent_dir or not Path(recent_dir).is_dir():
        return {}
    found = {}
    for path in Path(recent_dir).glob("*.json"):
        if path.name == "index.json":
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))["video"]
            key = video_key(record.get("url", "")) if record.get("url") else None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if key not in keys:
            continue
        thumb = path.with_suffix(".thumb")
        try:
            data = thumb.read_bytes()
        except OSError:
            data = None
        video = Video.from_record(record, key, data)
        if video:
            found[key] = video
    return found


def _seconds(duration):
    """'12:34' -> 754; 0 if there's none, or it isn't a length (a note edited by hand: "12 min")."""
    text = str(duration or "").strip()
    return parse_ts(text) if re.fullmatch(r"(?:\d{1,3}:)?\d{1,3}:\d{2}|\d{1,6}", text) else 0


def _video(key, found, transcript, kept):
    """The video's details from its newest note, completed from its transcript file and the
    old Recent copy (both of which are fuller)."""
    path, note, _mtime = found[0]
    thumb = next((t for t in (_thumb(p, d.thumb_ref) for p, d, _t in found) if t), None)
    embedded = max((d.paras for _p, d, _t in found), key=len)
    url = note.url
    youtube_id = key if re.fullmatch(r"[\w-]{11}", key) and not is_rumble(url) else ""
    values = dict(
        key=key, url=url, title=note.title or path.stem, id=youtube_id or key.removeprefix("rumble-"),
        site=note.props.get("site") or site_name(url), channel=note.channel, date=note.date,
        date_iso=_iso(note.date) or note.props.get("published", ""), views=note.views,
        thumbnail=f"https://i.ytimg.com/vi/{youtube_id}/hqdefault.jpg" if youtube_id else "",
        thumb_url=f"https://i.ytimg.com/vi/{youtube_id}/hqdefault.jpg" if youtube_id else "",
        thumb_bytes=thumb, chapters=tuple(note.chapters), description=note.description,
        language=note.props.get("language", ""), base_name=re.sub(r" - [\w.-]+$", "", path.stem),
        paras=tuple(embedded), text=" ".join(t for _s, t in embedded))
    duration = _seconds(note.props.get("duration"))
    if transcript:
        values.update(paras=tuple(transcript.paras), text=" ".join(t for _s, t in transcript.paras),
                      chapters=tuple(transcript.chapters) or values["chapters"],
                      description=transcript.description or values["description"],
                      language=transcript.props.get("language") or values["language"],
                      source=transcript.props.get("captions", ""), views=transcript.views or values["views"])
        duration = duration or _seconds(transcript.props.get("duration"))
        if transcript.paras_en:
            values.update(paras_en=tuple(transcript.paras_en), translated_by=transcript.translated_by or None,
                          text_en=" ".join(t for _s, t in transcript.paras_en), is_english=False)
    # Not translated (0.90: the usual case) but in another language: not taken for English
    if values["language"] and values["language"] != "English":
        values["is_english"] = False
    # Show notes you edited: the transcript file says (from 0.82), whatever the notes include; else
    # the newest note with show notes, so an older one can't bring back edits you undid
    if transcript and transcript.props.get("show_notes") in ("edited", "original"):
        edited = transcript.show_notes
    else:
        edited = next((d.show_notes for _p, d, _t in found if d.show_notes is not None or d.description), None)
    values["show_notes"] = edited
    values["duration"] = duration or (values["paras"][-1][0] if values["paras"] else 0)
    video = Video(**values)
    if kept:   # the old Recent copy: the transcript, translation and description as downloaded
        video = kept.replace(base_name=video.base_name, show_notes=edited, thumb_bytes=kept.thumb_bytes or video.thumb_bytes,
                             description=kept.description or video.description,
                             chapters=kept.chapters or video.chapters, views=kept.views or video.views)
    return video


def rebuild(folder, recent_dir=None, progress=None, cancel=None):
    """Scan the folder and replace the library with what it holds. Returns the Report, or
    None if canceled (the library is then unchanged)."""
    result = scan(folder, recent_dir, progress, cancel)
    if result is None:
        return None
    imports, report = result
    library.replace_all(imports)
    return report


def rescan(folder, progress=None, cancel=None):
    """Read the folder and add what the library doesn't have, taking nothing out (see
    library.merge). Returns (Report, library.Merged), or None if canceled."""
    result = scan(folder, None, progress, cancel)
    if result is None:
        return None
    imports, report = result
    return report, library.merge(imports)


def _same(path):
    """A path as Windows compares it (case and slashes don't matter)."""
    return os.path.normcase(os.path.abspath(path))


# Notes already read, so checking a folder again only lists it (0.72): path as _same() gives
# it -> ((modified, size), video key or None, style). A file is read again when it changes.
# Used on the window's thread only.
_seen = {}


def _note_key(path):
    """(video key, style) of a note, (None, None) if it has no video link, or None if it
    can't be read now (not remembered, so it is tried again)."""
    try:
        text = _read(path)
    except OSError:
        return None
    try:
        data = parse_note(text)
    except Exception:   # one odd file mustn't stop the search
        log.warning("Couldn't read %s", path, exc_info=True)
        return None, None
    if data is None:
        return None, None
    return data.key, style_from_name(path.stem, data.props)


def folder_notes(folder):
    """Every note in folder (and below) with a video link: [(path, key, style, modified)].
    Transcript files are left out. A note is read once; after that only if it changes."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    found = []
    for path in folder.rglob("*.md"):
        if path.stem.endswith(TRANSCRIPT_SUFFIX):
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        name, stamp = _same(path), (st.st_mtime_ns, st.st_size)
        seen = _seen.get(name)
        if seen is None or seen[0] != stamp:
            read = _note_key(path)
            if read is None:
                continue
            seen = _seen[name] = (stamp, *read)
        if seen[1]:
            found.append((path, seen[1], seen[2], st.st_mtime))
    return found


def notes_for_video(folder, key, skip=()):
    """Notes in folder (and below) about this video, found by its ID in the note, whatever
    their names: [(style, path)], newest first. Transcript files and the paths in skip (notes
    the library already knows) are left out."""
    skip = {_same(p) for p in skip}
    found = sorted(((modified, style, path) for path, k, style, modified in folder_notes(folder)
                    if k == key and _same(path) not in skip), reverse=True)
    return [(style, path) for _t, style, path in found]


def new_notes(folder):
    """How many notes in folder a rescan would add (library.merge): notes of videos the
    library doesn't have, styles it doesn't have, and notes it lost track of, each video and
    style counted once. Older copies of a note it has, and files that aren't notes, don't count."""
    kept = library.all_note_paths()
    wanted = set()
    for _path, key, style, _t in folder_notes(folder):
        path = kept.get(key, {}).get(style)
        if not (path and os.path.isfile(path)):
            wanted.add((key, style))
    return len(wanted)
