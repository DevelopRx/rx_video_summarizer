"""YouTube and Rumble links: recognizing, cleaning and turning them into keys and timed links."""

import re
import urllib.error
import urllib.parse
import urllib.request


# Words joined into one: 'Hello_World', 'hello-world', 'HelloThere', 'information'
_WORDS_RE = re.compile(r"(?:[A-Z]?[a-z]+[_-]?)+")


def looks_like_video_id(text):
    """A bare 11-character video ID like 'dQw4w9WgXcQ', not an ordinary word or words such
    as 'information', 'hello-world' or 'Hello_World'. An ID almost always has a digit; without
    one it needs an inner capital and mustn't read as words."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", text or ""):
        return False
    if re.search(r"\d", text):
        return True
    return bool(re.search(r".[A-Z]", text)) and not _WORDS_RE.fullmatch(text)


# The video ID in a YouTube link: watch?v=, youtu.be/, /shorts/, /live/, /embed/, /v/
YOUTUBE_ID_RE = re.compile(
    r"(?:[?&]v=|youtu\.be/|/shorts/|/live/|/embed/|/v/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])")


# Rumble links: rumble.com/v4iryv0-some-title.html, rumble.com/embed/v4ahrog/, rumble.com/share/v7c3fea
RUMBLE_RE = re.compile(r"rumble\.com/(?:embed/(?:[0-9a-z]+\.)?|share/)?(v(?!ideos)[0-9a-z]+)(?=[-./?#]|$)", re.I)


def _host(text):
    """The host name of a link, lower case ('' if it has none): 'rumble.com', 'youtu.be'..."""
    text = (text or "").strip()
    try:
        return (urllib.parse.urlsplit(text if "://" in text else "https://" + text).hostname or "").lower()
    except ValueError:
        return ""


def _on(host, *domains):
    return any(host == d or host.endswith("." + d) for d in domains)


def is_youtube(url):
    """True for a link on YouTube's own sites (youtube.com, youtu.be, youtube-nocookie.com)."""
    return _on(_host(url), "youtube.com", "youtu.be", "youtube-nocookie.com")


def is_rumble(url):
    """True for a link on rumble.com, judged by the link's host: a link elsewhere that only
    mentions rumble.com (in its path or query) is not a Rumble link."""
    return "rumble.com" in (url or "").lower() and _on(_host(url), "rumble.com")


def site_name(url):
    """The video site of a link, for messages: 'Rumble' or 'YouTube'."""
    return "Rumble" if is_rumble(url) else "YouTube"


def is_video_link(text):
    """True for a YouTube or Rumble video link (or a bare YouTube video ID); not for a
    channel, playlist or other page of those sites, nor for a link to any other site."""
    text = (text or "").strip()
    if looks_like_video_id(text):
        return True
    if is_rumble(text):
        return bool(RUMBLE_RE.search(text))
    return is_youtube(text) and bool(YOUTUBE_ID_RE.search(text))


def clean_link(text):
    """A video link without the extras sites add (tracking, playlist, start time):
        youtu.be/ID?si=..., youtube.com/watch?v=ID&list=...&pp=..., /shorts/ID?si=...
            -> https://www.youtube.com/watch?v=ID   (a bare video ID too)
        rumble.com/v4iryv0-title.html?e9s=src_v1_mfp -> https://rumble.com/v4iryv0-title.html
    Rumble share links are kept as they are (their ?src= may be needed), and so is
    anything that isn't a video link."""
    text = (text or "").strip()
    if looks_like_video_id(text):
        return f"https://www.youtube.com/watch?v={text}"
    if is_rumble(text):
        if not RUMBLE_RE.search(text) or "/share/" in text.lower():
            return text
        path = urllib.parse.urlsplit(text if "://" in text else "https://" + text).path
        return urllib.parse.urlunsplit(("https", "rumble.com", path, "", ""))
    if is_youtube(text):
        key = video_key(text)
        if key != text:
            return f"https://www.youtube.com/watch?v={key}"
    return text


def video_key(url):
    """The video's ID from any kind of link: the 11-character ID for YouTube (watch,
    youtu.be, shorts, live, embed) and 'rumble-<ID>' for Rumble."""
    if not is_rumble(url):
        m = YOUTUBE_ID_RE.search(url)
        if m:
            return m.group(1)
    m = RUMBLE_RE.search(url)
    if m:
        return "rumble-" + m.group(1).lower()
    return url.strip()


def _set_query(url, **params):
    """Change (or with None, remove) query parameters in a URL."""
    parts = urllib.parse.urlsplit(url)
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
             if k not in params]
    query += [(k, v) for k, v in params.items() if v is not None]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))


def url_at(url, seconds):
    """The video link, opening at the given second (YouTube: &t=95s, Rumble: ?start=95)."""
    if not url:
        return ""
    if is_rumble(url):
        return _set_query(url, start=str(int(seconds)), t=None)
    return _set_query(url, t=f"{int(seconds)}s")
