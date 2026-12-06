"""Reading caption files and working with transcripts: formats, languages, times and paragraphs."""

import datetime
import html
import json
import re
import unicodedata

from .config import PARAGRAPH_SECONDS, PAUSE_SECONDS
from .mdtext import CodeFences

LANG_NAMES = {
    "af": "Afrikaans", "ar": "Arabic", "bg": "Bulgarian", "bn": "Bengali", "ca": "Catalan",
    "cs": "Czech", "cy": "Welsh", "da": "Danish", "de": "German", "el": "Greek", "en": "English",
    "es": "Spanish", "et": "Estonian", "eu": "Basque", "fa": "Persian", "fi": "Finnish",
    "fil": "Filipino", "fr": "French", "ga": "Irish", "gl": "Galician", "gu": "Gujarati",
    "he": "Hebrew", "iw": "Hebrew", "hi": "Hindi", "hr": "Croatian", "hu": "Hungarian",
    "hy": "Armenian", "id": "Indonesian", "is": "Icelandic", "it": "Italian", "ja": "Japanese",
    "ka": "Georgian", "kk": "Kazakh", "km": "Khmer", "kn": "Kannada", "ko": "Korean",
    "lt": "Lithuanian", "lv": "Latvian", "mk": "Macedonian", "ml": "Malayalam", "mn": "Mongolian",
    "mr": "Marathi", "ms": "Malay", "my": "Burmese", "ne": "Nepali", "nl": "Dutch",
    "no": "Norwegian", "nb": "Norwegian", "pa": "Punjabi", "pl": "Polish", "pt": "Portuguese",
    "ro": "Romanian", "ru": "Russian", "si": "Sinhala", "sk": "Slovak", "sl": "Slovenian",
    "sq": "Albanian", "sr": "Serbian", "sv": "Swedish", "sw": "Swahili", "ta": "Tamil",
    "te": "Telugu", "th": "Thai", "tl": "Filipino", "tr": "Turkish", "uk": "Ukrainian",
    "ur": "Urdu", "uz": "Uzbek", "vi": "Vietnamese", "zh": "Chinese", "zu": "Zulu",
}


def language_name(code, formats=None):
    """'de' -> 'German', 'pt-BR' -> 'Portuguese (BR)'. Falls back to YouTube's own name."""
    base, _, region = (code or "").partition("-")
    name = LANG_NAMES.get(base.lower())
    if not name:
        yt_name = next((f.get("name") for f in formats or [] if f.get("name")), "")
        return re.sub(r"\s*\(.*?\)", "", yt_name).strip() or code or "an unknown language"
    region = region.replace("orig", "").strip("-")
    return f"{name} ({region})" if region and base.lower() == "pt" else name


def is_english(code):
    return (code or "").lower().split("-")[0] == "en"


# Writing system expected for a language, to catch captions labelled with the wrong language
_SCRIPT_OF = {
    "ar": "ARABIC", "fa": "ARABIC", "ur": "ARABIC", "ps": "ARABIC",
    "ru": "CYRILLIC", "uk": "CYRILLIC", "bg": "CYRILLIC", "sr": "CYRILLIC", "mk": "CYRILLIC",
    "kk": "CYRILLIC", "mn": "CYRILLIC", "be": "CYRILLIC",
    "el": "GREEK", "he": "HEBREW", "iw": "HEBREW", "hi": "DEVANAGARI", "mr": "DEVANAGARI",
    "ne": "DEVANAGARI", "th": "THAI", "ko": "HANGUL", "zh": "CJK", "ja": "JAPANESE",
    "bn": "BENGALI", "ta": "TAMIL", "te": "TELUGU", "ka": "GEORGIAN", "hy": "ARMENIAN",
}


_LATIN_LANGS = set("af ca cs cy da de en es et eu fi fil fr ga gl hr hu id is it lt lv ms nl no "
                   "nb pl pt ro sk sl sq sv sw tl tr uz vi zu".split())


def _dominant_script(text, sample=3000):
    counts = {}
    for ch in text[:sample * 3]:
        if not ch.isalpha():
            continue
        name = unicodedata.name(ch, "")
        script = name.split(" ")[0] if name else ""
        if script in ("HIRAGANA", "KATAKANA"):
            script = "JAPANESE"
        elif script == "CJK":
            script = "CJK"
        counts[script] = counts.get(script, 0) + 1
        if sum(counts.values()) >= sample:
            break
    return max(counts, key=counts.get) if counts else ""


def text_matches_language(text, code):
    """False if the text is clearly in another writing system than the language implies
    (e.g. a track labelled English that contains Arabic)."""
    base = (code or "").lower().split("-")[0]
    expected = _SCRIPT_OF.get(base) or ("LATIN" if base in _LATIN_LANGS else None)
    if not expected:
        return True  # unknown language: can't check
    found = _dominant_script(text)
    if expected == "JAPANESE":
        return found in ("JAPANESE", "CJK")
    return not found or found == expected


def _clean(text):
    text = re.sub(r"\[[^\]\n]{1,25}\]", " ", text)  # [Music], [Applause], ...
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def parse_json3(raw):
    """YouTube's json3 captions as a list of (start_seconds, text)."""
    segments = []
    for event in json.loads(raw).get("events", []):
        pieces = event.get("segs")
        if pieces:
            text = html.unescape("".join(p.get("utf8", "") for p in pieces))
            if text.strip():
                segments.append((event.get("tStartMs", 0) / 1000, text))
    return segments


_CUE_TIME_RE = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})\s+-->")


def parse_vtt(raw):
    """WebVTT captions as a list of (start_seconds, text). Only the lines inside a cue
    (after its time line, up to an empty line) are caption text. So the header, cue names
    and NOTE, STYLE and REGION blocks are left out, and a caption that is just a number
    ("2025") is kept."""
    segments, start, prev = [], 0.0, None
    in_cue = skip_block = False
    for line in raw.lstrip("﻿").splitlines():
        if line == "":   # only a truly empty line ends a block: YouTube puts " " lines inside cues
            in_cue = skip_block = False
            continue
        line = line.strip()
        cue = None if skip_block else _CUE_TIME_RE.match(line)
        if cue:
            h, m, sec, ms = cue.groups()
            start = int(h or 0) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000
            in_cue = True
            continue
        if not in_cue:
            if line.startswith(("NOTE", "STYLE", "REGION")):
                skip_block = True
            continue
        line = html.unescape(re.sub(r"<[^>]+>", "", line)).strip()
        if line and line != prev:  # auto captions repeat lines across cues
            segments.append((start, line))
            prev = line
    return segments


def segments_text(segments):
    """All caption text as one clean string (what the AI reads for most styles)."""
    return _clean(" ".join(text for _, text in segments))


def make_paragraphs(segments, seconds=PARAGRAPH_SECONDS, max_chars=700, breaks=()):
    """Group caption pieces into timestamped paragraphs: list of (start_seconds, text).
    A paragraph ends at a sentence end after about `seconds`, or when it gets long.
    A new one always starts after a pause of PAUSE_SECONDS (music, silence) and at
    each time in `breaks` (chapter starts), so its time is where its words begin."""
    breaks = sorted(b for b in breaks if b > 0)
    paragraphs, current, start, last = [], [], None, None
    for t, text in segments:
        text = _clean(text)
        if not text:
            continue
        if current and (t - last >= PAUSE_SECONDS or any(start < b <= t for b in breaks)):
            paragraphs.append((start, " ".join(current)))
            current, start = [], None
        if start is None:
            start = t
        last = t
        current.append(text)
        length = sum(len(c) + 1 for c in current)
        sentence_end = re.search(r"[.!?…][\"')\]]?$", text)
        if (t - start >= seconds and sentence_end) or length >= max_chars or t - start >= seconds * 2:
            paragraphs.append((start, " ".join(current)))
            current, start = [], None
    if current:
        paragraphs.append((start, " ".join(current)))
    return paragraphs


def fmt_ts(seconds):
    """93 -> '1:33', 3725 -> '1:02:05'."""
    seconds = int(seconds)
    h, m, sec = seconds // 3600, seconds % 3600 // 60, seconds % 60
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def parse_ts(text):
    """'1:33' -> 93, '1:02:05' -> 3725."""
    total = 0
    for part in text.split(":"):
        total = total * 60 + int(part)
    return total


TS_RE = re.compile(r"\[(\d{1,2}(?::\d{2}){1,2})\]")   # [12:34] or [1:02:03]


_TIME = r"\d{1,2}(?::\d{2}){1,2}"
# Times already in square brackets, anywhere in a line
_TIME_FIXES = (
    # [12:34 - 13:10], [12:34–13:10], [12:34 to 13:10]: a range becomes its start
    (re.compile(rf"\[({_TIME})\s*(?:-|–|—|to)\s*{_TIME}\]"), r"[\1]"),
    # [12:34]–[13:10]: the same, written as two times
    (re.compile(rf"\[({_TIME})\]\s*(?:-|–|—|to)\s*\[{_TIME}\]"), r"[\1]"),
    # **[12:34]**: plain square brackets
    (re.compile(rf"\*\*\[({_TIME})\]\*\*"), r"[\1]"),
)
# A list item or heading, where the AI puts a time in the wrong form: (12:34) or **12:34**.
# In other lines such text is left alone: "(10:30)" in a sentence is usually a time of day
# or a reference such as a verse, not a moment in the video.
_ITEM_START = re.compile(r"^\s*(?:[-*+]|\d+[.)]|#{1,6})\s")
_ITEM_FIXES = (
    (re.compile(rf"\(({_TIME})\)"), r"[\1]"),
    (re.compile(rf"\*\*\[?({_TIME})\]?\*\*"), r"[\1]"),
    # a bare time at the start: "- 12:34 ..." or "### 12:34 ..." (not "- 10:30 am")
    (re.compile(rf"^(\s*(?:[-*+]|\d+[.)]|#{{1,6}})\s+)({_TIME})(?=\s)(?!\s*(?:[ap]\.?m\b|[AP]\.?M\b))"),
     r"\1[\2]"),
)


def time_link(time_text, url):
    """A Markdown link for a time: [12:34](url), shown as a clickable 12:34. The AI writes
    times in square brackets so they can be found reliably; notes show them without."""
    return f"[{time_text.strip('[]')}]({url})"


def tidy_timestamps(text):
    """The AI's answer with its times written the standard way: [m:ss], or [h:mm:ss] after
    the first hour, in square brackets, one time rather than a range, and without leading
    zeros ([00:04:05] -> [4:05]). Times in parentheses or bold are changed only in list items
    and headings, where times belong. Code blocks are left as they are."""
    fences, out = CodeFences(), []
    for line in (text or "").split("\n"):
        if not fences.feed(line):
            for pattern, repl in _TIME_FIXES:
                line = pattern.sub(repl, line)
            if _ITEM_START.match(line):
                for pattern, repl in _ITEM_FIXES:
                    line = pattern.sub(repl, line)
            line = TS_RE.sub(lambda m: f"[{fmt_ts(parse_ts(m.group(1)))}]", line)
        out.append(line)
    return "\n".join(out)


def timestamped(paragraphs):
    return "\n".join(f"[{fmt_ts(t)}] {text}" for t, text in paragraphs)


def parse_timestamped(text, start=0):
    """Lines like '[12:34] text' back into paragraphs (used for AI translations).
    Text before the first timestamp gets the time `start`."""
    paragraphs = []
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"^\[(\d{1,2}(?::\d{2}){1,2})\]\s*(.*)$", line)
        if m:
            paragraphs.append((parse_ts(m.group(1)), m.group(2)))
        elif line and paragraphs:
            paragraphs[-1] = (paragraphs[-1][0], paragraphs[-1][1] + " " + line)
        elif line:
            paragraphs.append((start, line))
    return paragraphs


def transcript_for_ai(video, with_timestamps=False):
    """The transcript as sent to the AI: with [m:ss] times if asked, and with the
    video's chapters marked as '## Chapter: [m:ss] <title>' lines."""
    paras, chapters = video.paras, list(video.chapters or ())
    if not paras or not (with_timestamps or chapters):
        return video.text
    lines = []
    for t, text in paras:
        while chapters and chapters[0][0] <= t + 1:
            start, title = chapters.pop(0)
            lines += ["", f"## Chapter: [{fmt_ts(start)}] {title}" if with_timestamps else f"## Chapter: {title}"]
        lines.append(f"[{fmt_ts(t)}] {text}" if with_timestamps else text)
    return "\n".join(lines).strip()


def _caption_format(raw, ext=None):
    """What a downloaded caption file really is, judged from its first characters (the
    format the site announced is only a hint): "json3", "vtt", or "html" for a web page,
    such as a bot-protection check, sent instead of captions."""
    head = raw.lstrip("﻿ \t\r\n")[:1024].lower()
    if head.startswith(("<!doctype html", "<html", "<head", "<body")) or "<html" in head:
        return "html"
    if head.startswith("{"):
        return "json3"
    if head.startswith("webvtt"):
        return "vtt"
    return ext or "vtt"


def format_date(yyyymmdd):
    """'20260315' -> 'March 15, 2026' (empty string if unknown)."""
    try:
        d = datetime.datetime.strptime(str(yyyymmdd), "%Y%m%d")
        return f"{d:%B} {d.day}, {d.year}"
    except (TypeError, ValueError):
        return ""


def iso_date(yyyymmdd):
    """'20260315' -> '2026-03-15' (empty string if unknown)."""
    try:
        return datetime.datetime.strptime(str(yyyymmdd), "%Y%m%d").strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return ""
