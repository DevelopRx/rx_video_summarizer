"""Downloading a video's details and captions with yt-dlp. fetch_transcript() does it in
steps: read the video's page, pick the caption tracks to try (pick_tracks), download the first
good one, then (if asked) YouTube's English translation if the video isn't in English."""
import logging
import re
import threading
import urllib.request
from dataclasses import dataclass, field

from . import compat
from .captions import (
    _caption_format,
    format_date,
    is_english,
    iso_date,
    language_name,
    make_paragraphs,
    parse_json3,
    parse_vtt,
    segments_text,
    text_matches_language,
)
from .config import CAPTION_LANG
from .errors import (
    CaptionsFailed,
    EmptyCaptions,
    NotCaptions,
    NoTranscript,
    NotAVideoLink,
    PlaylistLink,
    RumbleBlocked,
    SiteError,
    http_status,
)
from .links import _set_query, is_video_link, site_name, video_key
from .messages import caption_error_text
from .models import Video
from .shownotes import parse as parse_show_notes

log = logging.getLogger(__name__)


def _lang_matches(key, lang):
    key, lang = key.lower(), lang.lower()
    return key == lang or key.startswith(lang + "-")


def _best_format(formats):
    """Pick the caption file format we can parse, preferring json3."""
    for ext in ("json3", "vtt"):
        for f in formats or []:
            if f.get("ext") == ext and f.get("url"):
                return f
    return None


def spoken_language(info, lang=CAPTION_LANG):
    """The language actually spoken in the video, as the code of its "xx-orig" caption track.

    Videos with AI-dubbed audio have one "-orig" speech-recognition track per audio
    language (Arabic, Bengali, Dutch, English, ...), so the right one is found from the
    audio track YouTube marks as the original."""
    orig = [k[:-5] for k in info.get("automatic_captions") or {} if k.endswith("-orig")]
    if len(orig) <= 1:
        return orig[0].lower() if orig else ""

    def match(code):
        if not code:
            return None
        code = code.lower()
        return (next((o for o in orig if o.lower() == code), None)
                or next((o for o in orig if o.lower().split("-")[0] == code.split("-")[0]), None))

    # 1. The audio track YouTube labels as the original
    for f in info.get("formats") or []:
        if "original" in (f.get("format_note") or "").lower():
            found = match(f.get("language"))
            if found:
                return found.lower()
    # 2. yt-dlp's video language (taken from its preferred audio track, normally the original)
    found = match(info.get("language"))
    if found:
        return found.lower()
    # 3. Can't tell: English if there is an English track, otherwise the first one
    return (match(lang) or orig[0]).lower()


def pick_tracks(info, lang=CAPTION_LANG):
    """Caption tracks to try, best first: list of (format_dict, kind, language_code, is_original)."""
    manual = {k: v for k, v in (info.get("subtitles") or {}).items() if k != "live_chat"}
    auto = info.get("automatic_captions") or {}
    spoken = spoken_language(info, lang)
    hint = spoken or (info.get("language") or "").lower()   # weak guess if nothing better
    foreign = bool(spoken) and not _lang_matches(spoken, lang)

    candidates = []  # (formats, kind, code, original)
    # 1. Captions uploaded by the creator in English
    candidates += [(manual[k], "creator captions", k, True) for k in manual if _lang_matches(k, lang)]
    # 2. Creator captions in the spoken language (known from YouTube's speech recognition)
    if spoken:
        candidates += [(manual[k], "creator captions", k, True) for k in manual if _lang_matches(k, spoken)]
    # 3. YouTube's own speech recognition of the original audio
    orig_keys = [k for k in auto if k.endswith("-orig")]
    candidates += [(auto[k], "auto-generated captions", k[:-5], True)
                   for k in orig_keys if k[:-5].lower() == spoken]
    #    ...and of the English dub as a backup. Speech recognition of other dubbed audio
    #    tracks (Arabic, Hindi, ...) is never used: that's what caused Arabic transcripts.
    candidates += [(auto[k], "auto-generated captions", k[:-5], True)
                   for k in orig_keys if k[:-5].lower() != spoken and _lang_matches(k[:-5], lang)]
    # 4. Creator captions in the guessed language
    if hint and not spoken:
        candidates += [(manual[k], "creator captions", k, True) for k in manual if _lang_matches(k, hint)]
    # 5. Auto captions in English, unless the video is spoken in another language
    #    (then YouTube's English track is a machine translation, not the original)
    if not foreign:
        candidates += [(auto[k], "auto-generated captions", k, False) for k in auto if k.lower() == lang]
    # 6. Any other creator captions
    candidates += [(manual[k], "creator captions", k, True) for k in manual]

    seen, result = set(), []
    for formats, kind, code, original in candidates:
        fmt = _best_format(formats)
        if fmt and fmt["url"] not in seen:
            seen.add(fmt["url"])
            result.append((fmt, kind, code, original))
    return result


class _YdlNotes:
    """Collects yt-dlp's warnings instead of hiding them, so error messages can show them."""

    def __init__(self):
        self.warnings = []

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def error(self, msg):
        pass

    def warning(self, msg):
        msg = compat.plain(msg)
        if msg and msg not in self.warnings:
            self.warnings.append(msg)


_JS_TROUBLE_RE = re.compile(r"JavaScript runtime|JS runtime|challenge solving failed", re.I)


class _Remembered:
    """One value remembered between downloads, safe to use from any thread."""

    def __init__(self, value=None):
        self._value, self._lock = value, threading.Lock()

    def get(self):
        with self._lock:
            return self._value

    def set(self, value):
        with self._lock:
            self._value = value


_RUMBLE_BROWSER = _Remembered()   # the browser that got through to Rumble last time is tried first


def _ydl_attempts(site):
    """yt-dlp settings to try in turn: for YouTube without, then with a JavaScript runtime (slow,
    and seldom needed for captions); for Rumble one per browser."""
    if site != "Rumble":
        return [dict(compat.YDL_OPTS), compat.js_options()]
    first = _RUMBLE_BROWSER.get()
    browsers = sorted(compat.IMPERSONATE_BROWSERS, key=lambda b: b != first)
    attempts = [dict(compat.YDL_OPTS, impersonate=compat.impersonate_target(b))
                for b in browsers if compat.can_impersonate(b)]
    return attempts or [dict(compat.YDL_OPTS)]


def download_captions(ydl, fmt):
    """Download one caption track: list of (start_seconds, text). Raises EmptyCaptions or
    NotCaptions when the file isn't usable, so the next track can be tried."""
    with ydl.urlopen(fmt["url"]) as resp:   # closed at once, not when Python gets to it
        raw = resp.read().decode("utf-8", errors="replace")
    if not raw.strip():
        raise EmptyCaptions()
    kind = _caption_format(raw, fmt.get("ext"))
    if kind == "html":
        raise NotCaptions("html")
    try:
        return parse_json3(raw) if kind == "json3" else parse_vtt(raw)
    except (ValueError, AttributeError):  # e.g. something that only looks like captions
        raise NotCaptions("unreadable") from None


@dataclass
class _Track:
    """The caption track that was used."""
    fmt: dict
    kind: str          # 'creator captions', ...
    code: str          # its language
    text: str
    segments: list


@dataclass
class _Page:
    """What one attempt at the video's page found."""
    info: dict
    site: str
    track: _Track | None = None
    problems: list = field(default_factory=list)   # why tracks failed (None: an empty file)
    blocked: bool = False                          # a caption file was refused (HTTP 403)
    text_en: str | None = None
    segments_en: list | None = None
    thumb: bytes | None = None


def _no_tracks(info, site, warnings):
    """The error for a video that offers no captions at all."""
    title = info.get("title") or "This video"
    if site == "YouTube" and any(_JS_TROUBLE_RE.search(w) for w in warnings):
        return NoTranscript(title=title, site=site, reason="js", warnings=tuple(warnings),
                            js_problem=compat.js_runtime_problem())
    live = info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming")
    return NoTranscript(title=title, site=site, reason="live" if live else "none", warnings=tuple(warnings))


def _first_good_track(ydl, page, tracks, check):
    """Download tracks in order until one has text in its stated language (if every one is
    mislabeled, the first with text is used). Sets page.track, page.problems, page.blocked."""
    youtube, fallback = page.site == "YouTube", None
    for fmt, kind, code, original in tracks:
        if original and youtube:  # never let a translation sneak in as the "original" transcript
            fmt = dict(fmt, url=_set_query(fmt["url"], tlang=None))
        if not youtube:
            kind = f"{page.site} captions"  # Rumble makes its own; it doesn't say which are the creator's
        check()
        try:
            segments = download_captions(ydl, fmt)
        except EmptyCaptions:
            page.problems.append(None)
            continue
        except Exception as e:
            page.problems.append(caption_error_text(e, page.site))
            page.blocked = page.blocked or http_status(e) == 403
            continue
        text = segments_text(segments)
        if not text:
            continue
        track = _Track(fmt, kind, code, text, segments)
        if text_matches_language(text, code):
            page.track = track
            return
        fallback = fallback or track
    page.track = fallback


def _youtube_translation(ydl, page, lang, check):
    """YouTube's own English translation of the track, or its English auto-captions. Each is
    read in its own format. Sets page.text_en and page.segments_en if one works."""
    info, fmt = page.info, page.track.fmt
    auto_en = _best_format((info.get("automatic_captions") or {}).get(lang) or [])
    for tr_fmt in ({"url": _set_query(fmt["url"], tlang=lang), "ext": fmt["ext"]}, auto_en):
        if not tr_fmt or not tr_fmt.get("url"):
            continue
        check()
        try:
            segments = download_captions(ydl, tr_fmt)
        except Exception:
            continue  # the AI can translate it instead
        text = segments_text(segments)
        if text and text_matches_language(text, lang):
            page.text_en, page.segments_en = text, segments
            return


def _read_page(opts, url, site, lang, check, warnings, translate=False):
    """One attempt: read the video's page with these yt-dlp settings and download its captions."""
    with compat.yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
        check()   # Stop clicked while the page was read
        if not isinstance(info, dict) or info.get("_type") == "playlist":
            raise PlaylistLink()
        if "rumble" in str(info.get("extractor_key") or "").lower():
            site = "Rumble"
        page = _Page(info, site)
        tracks = pick_tracks(info, lang)
        if not tracks:
            raise _no_tracks(info, site, warnings)
        _first_good_track(ydl, page, tracks, check)
        if site != "YouTube" and info.get("thumbnail"):
            try:
                with ydl.urlopen(info["thumbnail"]) as resp:
                    page.thumb = resp.read()
            except Exception:
                page.thumb = None
        if translate and page.track and site == "YouTube" and not is_english(page.track.code):
            _youtube_translation(ydl, page, lang, check)
        return page


def _site_error(error, site):
    """The error for a page yt-dlp couldn't read."""
    if site == "Rumble" and http_status(error) == 403:
        return RumbleBlocked(compat.plain(error), problem=compat.impersonation_problem())
    return SiteError(compat.plain(error), site=site, status=http_status(error))


def _no_text(page, warnings):
    """The error for a video whose captions all failed or came back empty."""
    title, site = page.info.get("title") or "This video", page.site
    real = [p for p in page.problems if p]
    if real:
        return CaptionsFailed(real[-1], title=title, site=site, warnings=tuple(warnings))
    reason = "empty_files" if page.problems else "empty"
    return NoTranscript(title=title, site=site, reason=reason, warnings=tuple(warnings))


def fetch_transcript(url, lang=CAPTION_LANG, cancel=None, translate=False):
    """The video's details and transcript (YouTube or Rumble), as a Video. With
    translate, if a YouTube transcript isn't in English, YouTube's English translation is fetched too (text_en) when
    it exists. cancel (a CancelToken) stops it between downloads. Only YouTube and Rumble
    video links are read (yt-dlp would read many other sites, which this program isn't made for)."""
    if not is_video_link(url):
        raise NotAVideoLink()
    problem = compat.setup_problem()   # a missing yt-dlp, and one too old for YouTube today
    if problem:
        raise problem
    check = cancel.check if cancel is not None else (lambda: None)
    site = site_name(url)
    attempts = _ydl_attempts(site)
    notes = _YdlNotes()
    page = None
    for n, opts in enumerate(attempts, 1):
        check()
        more = n < len(attempts)
        plain_try = site == "YouTube" and more   # without a JavaScript runtime: yt-dlp warns of that
        if site == "YouTube":
            notes = _YdlNotes()
        try:
            page = _read_page(dict(opts, logger=notes), url, site, lang, check,
                              () if plain_try else notes.warnings, translate)
        except NoTranscript as e:
            if plain_try and e.reason != "live":
                log.info("No captions without YouTube's JavaScript check: trying again with it")
                continue
            raise
        except compat.yt_dlp.utils.DownloadError as e:
            if site == "Rumble" and http_status(e) == 403 and more:
                continue  # Rumble turned this browser away: try the next one
            raise _site_error(e, site) from None
        if plain_try and page.track is None and (page.blocked or not any(page.problems)):
            log.info("The captions were refused or empty without YouTube's JavaScript check: trying again with it")
            continue
        if page.track is None and page.blocked and page.site == "Rumble" and more:
            continue  # the page loaded, but Rumble refused the caption files: try the next browser
        if opts.get("impersonate"):
            _RUMBLE_BROWSER.set(str(opts["impersonate"].client))  # try this one first next time
        break
    if page.track is None:
        raise _no_text(page, notes.warnings)
    return _video_from(page, url)


def _video_from(page, url):
    info, track = page.info, page.track
    chapters = tuple((int(c.get("start_time") or 0), str(c.get("title")).strip())
                     for c in info.get("chapters") or [] if isinstance(c, dict) and c.get("title"))
    description = str(info.get("description") or "")[:20_000]
    duration = int(info.get("duration") or 0)
    if not chapters and description:   # Rumble, and YouTube videos it gives no chapters for
        chapters = parse_show_notes(description, duration, url).chapters
    starts = [t for t, _ in chapters]
    formats = (info.get("subtitles") or {}).get(track.code) or \
        (info.get("automatic_captions") or {}).get(f"{track.code}-orig") or []
    date = info.get("upload_date") or info.get("release_date")
    return Video(
        key=video_key(url),
        url=info.get("webpage_url") or url,
        id=info.get("id") or "",
        site=page.site,
        title=info.get("title") or "Untitled video",
        channel=info.get("channel") or info.get("uploader") or "",
        date=format_date(date),
        date_iso=iso_date(date),
        thumbnail=info.get("thumbnail") or "",
        thumb_bytes=page.thumb if page.thumb and len(page.thumb) > 2000 else None,
        source=track.kind,
        language_code=track.code,
        language=language_name(track.code, formats),
        is_english=is_english(track.code),
        duration=duration,
        views=_count(info.get("view_count")),
        description=description,
        text=track.text,
        paras=tuple(make_paragraphs(track.segments, breaks=starts)),
        chapters=chapters,
        text_en=page.text_en,
        paras_en=tuple(make_paragraphs(page.segments_en, breaks=starts)) if page.segments_en else None,
        translated_by="YouTube" if page.text_en else None,
    )


def _count(value):
    """A count from the video's page (views), or 0 if it isn't a number."""
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else 0


def fetch_thumbnail(video):
    """Download the video's thumbnail. Returns (image_bytes, url) or (None, best_url)."""
    if video.thumb_bytes:  # already fetched with the transcript (Rumble)
        return video.thumb_bytes, video.thumbnail
    candidates = []
    if video.id and video.site == "YouTube":
        candidates += [f"https://i.ytimg.com/vi/{video.id}/maxresdefault.jpg",
                       f"https://i.ytimg.com/vi/{video.id}/hqdefault.jpg"]
    if video.thumbnail:
        candidates.append(video.thumbnail)
    for url in candidates:
        if not url.lower().startswith(("https://", "http://")):
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read(10_000_000)
            if len(data) > 2000:  # skip YouTube's tiny "no image" placeholder
                return data, url
        except Exception:
            log.debug("Couldn't download the thumbnail %s", url, exc_info=True)
    return None, (candidates[0] if candidates else "")
