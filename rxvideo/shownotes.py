"""Show notes: a video's description, in the note, and the useful parts of it for the AI.

The note gets the description whole or not at all (the Show notes checkbox): sorting ads from
sources by rules missed some of each, and a line is easier to delete in the note than to get
back (0.61). markdown() writes it as it is, its links clickable.

For the summary, the description is still sorted. It often holds chapters (timestamps), links
to the sources the video talks about and a few lines on what it covers, mixed with sponsor
reads, promo codes, merch, social media and "subscribe" lines. parse() sorts them with fixed
rules, no AI: it's instant, and the same description always gives the same result.

- Chapters: lines that start (or end) with a time, such as "12:34 Results" or "Results - 12:34".
  At least three, in order, within the video's length. Used when the site gives no chapters
  of its own (YouTube usually does; Rumble doesn't).
- Links: web links that aren't to social media, shops, tip jars, link shorteners, affiliate
  offers or the video itself, each named from the text on its line (or the line above).
- About: the description's own words without the links, times and promotions, cut to a few
  hundred characters. The AI gets it with the transcript, to spell names right and know the
  context; links are never sent to the AI, so it can't make up or change an address.

Lines are judged one by one, and a heading such as "FOLLOW ME:" or "SPONSORS" drops the lines
under it until the next blank line or heading. "SOURCES:" or "REFERENCES" keeps them.
"""
import re
import urllib.parse
from dataclasses import dataclass

from .captions import TS_RE, fmt_ts, parse_ts, time_link
from .links import url_at
from .mdtext import escape_plain

MAX_LINKS = 20
ABOUT_CHARS = 1000   # the most of the description's own words the AI is given

_TIME = r"(?:\d{1,2}:)?\d{1,2}:\d{2}"
# "0:00 Intro", "(1:23) Results", "[1:02:03] - Q&A", "• 12:34 | Setup", "0:00 - 1:23 Intro"
_TIME_FIRST = re.compile(
    rf"^[^\w\[(]{{0,3}}[\[(]?({_TIME})[\])]?(?:\s*[-–—~]\s*{_TIME})?\s*[-–—:|•.)]?\s+(.+)$")
# "Intro - 0:00", "Results (12:34)"
_TIME_LAST = re.compile(rf"^[^\w]{{0,3}}(.+?)\s*(?:[-–—:|•]\s*|\s)[\[(]?({_TIME})[\])]?\s*$")

_URL = re.compile(r"https?://[^\s<>()\[\]{}\"'`|]+", re.I)

# A line that is only decoration: "━━━━━", "----", "=====", "▬▬▬▬", "* * *"
_DIVIDER = re.compile(r"^[\W_]{3,}$")

# Words that mark a line (or a heading) as an ad, a promotion or a request to the viewer
_PROMO = re.compile(r"""
    \bsponsor | brought\ to\ you\ by | paid\ (?:partnership|promotion) | \#ad\b | \bad:\s
  | promo\ ?code | \buse\ (?:my\ )?code\b | \b(?-i:[Cc]ode\s+[A-Z0-9]{3,})\b | coupon | discount
  | \d+\s?%\s?off\b | \bfree\ trial | limited\ time | exclusive\ (?:deal|offer) | giveaway
  | affiliate | \bcommission\ (?:on|from|if|at) | earn\ (?:a\ )?(?:small\ )?commission
  | qualifying\ purchases | amazon\ associate
  | \bmerch | \bshop\ (?:now|my|our) | \bmy\ store | \bgear\ i\ use | what\ i\ use
  | patreon | buy\ me\ a\ coffee | ko-?fi | \bdonat | \btip\ ?jar | \btips?\ (?:me|us)\b
  | cash\ ?app | venmo | paypal | super\ ?chat | \bon\ locals\b | subscribestar | givesendgo | gofundme
  | support\ (?:the|this|my|our)\ (?:channel|show|work|content) | become\ a\ (?:member|patron|supporter)
  | join\ (?:this|the|my|our)\ channel | \bsubscribe | notification | hit\ the\ bell | smash\ (?:that|the)
  | like\ (?:and|&)\ (?:share|subscribe|comment) | follow\ (?:me|us) | find\ (?:me|us)\ (?:on|at)
  | connect\ with\ (?:me|us) | \bsocials\b | \bmy\ social | link\ in\ bio | sign\ up\ (?:for|to)\ (?:my|our)
  | business\ (?:inquir|enquir|contact) | for\ business | \bpress\ inquir
  | copyright\ disclaimer | © | fair\ use | section\ 107 | all\ rights\ reserved | \bdisclaimer
  | music\ (?:by|from|:) | \bmusic\ licen | epidemic\ sound | artlist
  | \b(?:btc|eth|bitcoin|ethereum|crypto)\b.*(?:address|wallet|:)
""", re.I | re.X)

# Headings whose lines are kept even if a word in them looks like a promotion
_USEFUL_HEADING = re.compile(
    r"source|reference|resource|mentioned|further\ reading|reading\ list|paper|stud(?:y|ies)|"
    r"article|citation|bibliograph|show\ notes|links?\ (?:from|in|to)\ (?:the|this)\ (?:video|episode)",
    re.I | re.X)

# Social media, tip jars, shops, link shorteners and link-in-bio pages
_PROMO_HOSTS = (
    "facebook.com", "fb.com", "fb.me", "instagram.com", "instagr.am", "twitter.com", "x.com",
    "tiktok.com", "threads.net", "snapchat.com", "pinterest.com", "linkedin.com", "tumblr.com",
    "discord.gg", "discord.com", "t.me", "telegram.me", "twitch.tv", "kick.com", "gettr.com",
    "truthsocial.com", "gab.com", "parler.com", "minds.com", "locals.com", "bsky.app",
    "patreon.com", "buymeacoffee.com", "ko-fi.com", "paypal.me", "paypal.com", "cash.app",
    "venmo.com", "gofundme.com", "givesendgo.com", "subscribestar.com", "streamlabs.com",
    "streamelements.com", "throne.com", "teespring.com", "spreadshirt.com", "fourthwall.com",
    "creator-spring.com", "bonfire.com", "redbubble.com", "teepublic.com", "shopmy.us",
    "amzn.to", "amzn.com", "a.co", "geni.us", "bit.ly", "tinyurl.com", "ow.ly", "rebrand.ly",
    "cutt.ly", "shorturl.at", "is.gd", "buff.ly", "lnk.to", "linktr.ee", "beacons.ai",
    "linkin.bio", "hoo.be", "stan.store", "msha.ke", "campsite.bio", "solo.to", "flow.page",
    "epidemicsound.com", "artlist.io", "audiojungle.net",
)

# Query keys used by affiliate and referral links
_AFFILIATE_KEYS = {"ref", "aff", "affid", "aff_id", "affiliate", "coupon", "code", "promo",
                   "discount", "partner", "referral", "via", "tag"}


@dataclass(frozen=True)
class ShowNotes:
    chapters: tuple = ()   # ((start_seconds, title), ...), only when there are at least three
    links: tuple = ()      # ((label, url), ...)
    about: str = ""        # the description's own words, for the AI
    dropped: int = 0       # lines left out as ads and promotions

    def __bool__(self):
        return bool(self.chapters or self.links or self.about)


def host(url):
    """'https://www.nrel.gov/docs/x.pdf' -> 'nrel.gov' ('' if it isn't a link)."""
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def _on(site, domains):
    return any(site == d or site.endswith("." + d) for d in domains)


def is_promo_link(url):
    """True for a link to social media, a shop, a tip jar, a link shortener or a channel
    page, and for an affiliate or referral link."""
    site = host(url)
    if not site or _on(site, _PROMO_HOSTS):
        return True
    parts = urllib.parse.urlsplit(url)
    path, query = parts.path.lower(), urllib.parse.parse_qs(parts.query)
    if _AFFILIATE_KEYS & {k.lower() for k in query}:
        return True
    if site.startswith("amazon.") or ".amazon." in site:
        return True   # nearly always an affiliate link in a description
    if _on(site, ("youtube.com", "youtu.be")):   # channels, playlists and "subscribe" links
        return (path.startswith(("/@", "/c/", "/channel/", "/user/", "/playlist", "/feed/", "/hashtag/"))
                or "sub_confirmation" in parts.query)
    if _on(site, ("rumble.com",)):
        return path.startswith(("/c/", "/user/", "/account/", "/premium", "/subscriptions"))
    return False


def _clean_url(url):
    return url.rstrip(".,;:!?*_~'\"")


def _strip_decoration(text):
    """'► Paper:' -> 'Paper', '1) Study - ' -> 'Study', '**Source**' -> 'Source'."""
    text = re.sub(r"^[\W_]+", "", text)
    text = re.sub(r"[\s\-–—:|•>→»=~*_]+$", "", text)
    return text.replace("**", "").strip()


def _heading(line):
    """The text of a heading line ('FOLLOW ME:', '=== Sources ===', 'MY LINKS'), or None."""
    if _URL.search(line) or re.search(_TIME, line):
        return None
    text = _strip_decoration(line)
    if not text or len(text) > 40 or len(text.split()) > 6:
        return None
    letters = [c for c in text if c.isalpha()]
    if len(letters) >= 3 and all(c.isupper() for c in letters):   # "MY LINKS", "SOURCES"
        return text
    # "Sources:", "Further Reading:" are headings; "The study I mentioned:" is a label for the next line
    small = {"a", "an", "and", "the", "of", "to", "for", "in", "on", "&", "my", "our", "from", "with"}
    if line.rstrip().endswith(":") and all(
            not w[0].isalpha() or w[0].isupper() or w.lower() in small for w in text.split()):
        return text
    if re.match(r"^\s*[\W_]{2,}.*[\W_]{2,}\s*$", line):   # "=== Sources ===", "▬▬ Links ▬▬"
        return text
    return None


def _is_hashtags(line):
    words = line.split()
    return bool(words) and all(w.startswith("#") for w in words)


def _chapter(line):
    """(seconds, title) for a chapter line, or None."""
    m = _TIME_FIRST.match(line)
    if m:
        time, title = m.group(1), m.group(2)
    else:
        m = _TIME_LAST.match(line)
        if not m:
            return None
        title, time = m.group(1), m.group(2)
    title = _strip_decoration(_URL.sub("", title))
    if not title or re.fullmatch(rf"{_TIME}.*", title):
        return None
    return parse_ts(time), title[:120]


def _chapters(found, duration):
    """The chapter lines, if they make a chapter list: three or more, in order, in the video."""
    if len(found) < 3:
        return ()
    starts = [t for t, _ in found]
    if any(b <= a for a, b in zip(starts, starts[1:])):
        return ()
    if duration and starts[-1] > duration + 5:
        return ()
    return tuple(found)


def _cut(text, limit):
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return cut + " ..."


def parse(description, duration=0, video_url=""):
    """The show notes in a video's description (see the top of this file)."""
    from .links import video_key   # (links imports nothing from here; this keeps it that way)
    own = video_key(video_url) if video_url else None
    lines = (description or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    mode = None            # None, "promo" or "useful": the heading the lines are under
    found_chapters = []
    links, seen_urls, about, dropped = [], set(), [], 0
    previous = ""          # the line above, to name a link that is alone on its line

    for raw in lines:
        line = raw.strip()
        if not line:
            if mode == "promo":
                mode = None   # a promotion block ends at a blank line
            previous = ""
            continue
        if _DIVIDER.match(line):
            mode, previous = None, ""
            continue
        heading = _heading(line)
        if heading is not None:
            if _USEFUL_HEADING.search(heading):
                mode = "useful"
            elif _PROMO.search(heading) or re.search(r"\b(?:my|our)\s+links\b|\bgear\b|\bcontact\b|"
                                                     r"\bcredits\b|\bpartners?\b|\bdeals?\b|\bstore\b|"
                                                     r"\bshop\b|\bsupport\b|\bconnect\b|\bwhere to find\b",
                                                     heading, re.I):
                mode = "promo"
                dropped += 1
            else:
                mode = None
            previous = ""
            continue

        chapter = _chapter(line)
        if chapter and not _URL.search(line):
            found_chapters.append(chapter)
            previous = ""
            continue

        urls = [_clean_url(u) for u in _URL.findall(line)]
        promo_line = bool(_PROMO.search(line)) and mode != "useful"
        handles = re.search(r"(?<![\w.])@\w{2,}", line) and len(line.split()) <= 6   # "Instagram: @me"
        if mode == "promo" or promo_line or handles or _is_hashtags(line) \
                or re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", line):   # an email address: a contact line
            dropped += 1
            if promo_line and line.endswith(":"):
                mode = "promo"   # "Follow me here:" heads a block of promotion too
            previous = ""
            continue

        text = re.sub(r"\s{2,}", " ", _strip_decoration(_URL.sub(" ", line)))
        for url in urls:
            if url.lower() in seen_urls or len(links) >= MAX_LINKS:
                continue
            if is_promo_link(url) or (own and video_key(url) == own):
                dropped += 1
                continue
            label = text
            if not label and previous and len(previous) <= 100:   # "The paper:" above a bare link
                label = previous
                if about and about[-1] == previous:
                    about.pop()
            links.append(((label or host(url))[:100], url))
            seen_urls.add(url.lower())
        if text and not urls:
            about.append(text)
        previous = "" if urls else text

    chapters = _chapters(found_chapters, duration)
    if not chapters and found_chapters:   # not a chapter list: keep those lines as words
        about += [f"{fmt_ts(t)} {title}" for t, title in found_chapters]
    about_text = _cut(re.sub(r"[ \t]+", " ", "\n".join(about)).strip(), ABOUT_CHARS)
    if len(about_text) < 20:
        about_text = ""
    return ShowNotes(chapters=chapters, links=tuple(links), about=about_text, dropped=dropped)


def for_video(video):
    """The show notes of a Video (an older Recent video kept without its description has none)."""
    return parse(getattr(video, "description", "") or "", video.duration, video.url)


def prompt_text(notes, limit=ABOUT_CHARS, task="summary"):
    """What the AI is told about the description for a summary: its own words only, never
    its links (task: what the AI writes, "summary" or "answer")."""
    if not notes.about:
        return ""
    return ("About the video, from its description (ads and promotions removed). Use it only to "
            f"spell names correctly and understand the context; the {task} must come from the "
            f"transcript:\n{_cut(notes.about, limit)}\n")


def links_text(notes):
    """The description's links as plain lines, for answering questions about the video."""
    return "\n".join(f"- {label}: {url}" for label, url in notes.links)


def description_lines(description):
    """The description's lines as they are, without the empty lines at its start and end
    (and at most one empty line in a row)."""
    lines = [line.rstrip() for line in (description or "").replace("\r\n", "\n")
             .replace("\r", "\n").split("\n")]
    kept = []
    for line in lines:
        if line.strip() or (kept and kept[-1]):
            kept.append(line)
    while kept and not kept[-1]:
        kept.pop()
    return kept


def link_parts(line):
    """A line of the description in pieces: [(text, is_link), ...], each web address a piece."""
    parts, pos = [], 0
    for m in _URL.finditer(line):
        url = _clean_url(m.group(0))
        if m.start() > pos:
            parts.append((line[pos:m.start()], False))
        parts.append((url, True))
        pos = m.start() + len(url)
    if pos < len(line):
        parts.append((line[pos:], False))
    return parts


# What would make a line a heading ("# x"), a quote, a list item ("- x", "1. x"), a code fence,
# a rule ("---", "* * *") or the underline that turns the line above into a heading ("===").
# "#solar" isn't a heading (it stays a hashtag) and "-5 degrees" isn't a list item.
_BLOCK_START = re.compile(r"^(?:#{1,6}(?=\s|$)|>|[-+*](?=\s|$)|\d{1,9}[.)](?=\s|$)|`{3,}|~{3,}"
                          r"|[-*_=](?=[-*_=\s]*$))")


def _markdown_line(line):
    """One line of the description as Markdown that shows exactly that line: its web addresses
    as <https://...> links, the rest as text (tags shown, never run; see mdtext.py), and a
    backslash before anything that would make it a heading, a list or a rule."""
    line = line.strip()
    m = _BLOCK_START.match(line)
    if m:
        mark = m.group(0)
        line = (mark[:-1] + "\\" + mark[-1] if mark[0].isdigit() else "\\" + mark) + line[len(mark):]
    parts = [(f"<{text}>" if is_link else text, is_link) for text, is_link in link_parts(line)]
    out = []
    for i, (text, is_link) in enumerate(parts):
        if is_link:
            out.append(text)
        else:   # a web address right after the text: [the paper](<https://...>) stays a link (0.73)
            then = parts[i + 1][0] if i + 1 < len(parts) and parts[i + 1][1] else ""
            out.append(escape_plain(text, then))
    return "".join(out)


def description_from_markdown(md):
    """The description back from a '## Show Notes' (or '## Description') section's lines, as
    markdown() wrote it: the line breaks, <links>, backslashes and &lt; are taken off again.
    (0.60's show notes, a list of links, come back as that list.)"""
    out = []
    for line in (md or "").split("\n"):
        line = line.rstrip()
        line = re.sub(r"<(https?://[^\s<>]+)>", r"\1", line)
        line = re.sub(r"^\\(?=[#>+\-*=_~`|])", "", line)
        line = re.sub(r"^(\d{1,9})\\([.)])", r"\1\2", line)
        out.append(line.replace("&lt;", "<").replace("\\![", "!["))
    return "\n".join(description_lines("\n".join(out)))


def markdown(description):
    """The whole description as a '## Show Notes' section for the note ('' if it has none).
    Each line ends with two spaces, Markdown's line break, so it keeps its own lines."""
    lines = description_lines(description)
    if not lines:
        return ""
    body = [(_markdown_line(line) + "  ") if line.strip() else "" for line in lines]
    # the last line of each paragraph needs no break after it
    body = [line.rstrip() if i + 1 == len(body) or not body[i + 1] else line
            for i, line in enumerate(body)]
    return "## Show Notes\n\n" + "\n".join(body) + "\n"


# ----- show notes you edited (0.81) -----
_EDITED_MARKDOWN = re.compile(r"^\s*(?:#{1,6}|[-*+])\s+\S")   # a heading or a bullet you made
_EDITED_BULLET = re.compile(r"^\s*[-*+]\s+\S")
_RULE = re.compile(r"^\s*[-*_=][-*_=\s]*$")


def note_text(video):
    """The show notes of a video as text: as you edited them, else its description."""
    if video.show_notes is not None:
        return video.show_notes
    return "\n".join(description_lines(video.description))


def _edited_lines(notes):
    """The lines of edited show notes, without the spaces at their start that would make them a
    code block (0.82). A bullet under another keeps its own."""
    out, in_list = [], False
    for line in description_lines(notes):
        text = line.lstrip()
        line = line[:len(line) - len(text)].expandtabs(4) + text
        bullet = _EDITED_BULLET.match(line) and not _RULE.match(line)
        if not bullet or (not in_list and len(line) - len(text) > 3):
            line = text
        if line:
            in_list = bool(bullet)
        out.append(line)
    return out


def _edited_line(line, video_url):
    """One line of edited show notes as Markdown. Unlike the description's, its headings, bullets,
    bold, italic and [12:34] times count; everything else is made safe the same way."""
    if _RULE.match(line) or not _EDITED_MARKDOWN.match(line):
        mark = _BLOCK_START.match(line.strip())
        if mark and not mark.group(0)[0].isdigit():
            line = "\\" + line.strip()
    out, parts = [], link_parts(line)
    for i, (text, is_link) in enumerate(parts):
        if is_link:
            opened = i and parts[i - 1][0].endswith(("](", "<"))   # [text](https://...) as you wrote it
            out.append(text if opened else f"<{text}>")
        else:
            then = parts[i + 1][0] if i + 1 < len(parts) else ""
            safe = escape_plain(text, then)
            out.append(TS_RE.sub(lambda m: time_link(m.group(1), url_at(video_url, parse_ts(m.group(1)))), safe)
                       if video_url else safe)
    return "".join(out).rstrip()


# "## Chapters", but not "## Chapters 3-5 of the book"
CHAPTERS_HEADING = re.compile(r"^(#{1,6})[ \t]*\**[ \t]*chapters\b(?![ \t]+\d)", re.I | re.M)
# the line above a chapter list in a description: "Chapters:", "TIMESTAMPS", "Video chapters"
_LIST_HEADING = re.compile(r"(?:(?:the|video|episode)\s+)?(?:chapters?|time\s?-?stamps?|time\s?-?codes?|"
                           r"table of contents|contents)(?:\s+(?:list|index))?", re.I)


def has_chapter_list(text, chapters=()):
    """True if a summary's Markdown has a Chapters heading with times under it, also under
    smaller headings, and every one of the video's chapters is among them (0.89: the AI may
    list others of its own, and then the creator's stay in the show notes)."""
    level, times = 0, set()   # level: of the Chapters heading we're under
    for line in text.split("\n"):
        heading = re.match(r"#{1,6}(?=\s|\*)", line)
        if heading:
            size, found = len(heading.group(0)), CHAPTERS_HEADING.match(line)
            if found or not level or size <= level:
                level = size if found else 0
        if level:
            times.update(parse_ts(t) for t in TS_RE.findall(line))
    return bool(times) and all(int(t) in times for t, _title in chapters if t)


def without_chapters(video):
    """The video's description without its chapter list, and the list's own heading (0.88): for
    under a summary that has the chapters at the top. A list that isn't the video's chapters,
    or only some of them, stays, and so does a line with a link."""
    lines = description_lines(video.description)
    found = {}   # start -> [(line number, title), ...]
    for n, line in enumerate(lines):
        chapter = _chapter(line.strip())
        if chapter:
            found.setdefault(chapter[0], []).append((n, chapter[1]))
    # yt-dlp adds an untitled chapter at 0:00 when the creator's first one starts later
    if not video.chapters or not all(int(t) in found for t, _title in video.chapters if t) or \
            not any(int(t) in found for t, _title in video.chapters):
        return "\n".join(lines)
    # (_chapter cuts long titles, so only their first 100 characters are compared)
    words = lambda title: re.sub(r"[\W_]+", " ", title).strip().casefold()[:100]
    drop = set()
    for t, title in video.chapters:
        places = found.get(int(t), [])
        # the line with the chapter's title, if the time is on more than one; if none has it,
        # they all stay: one could be the creator's own words (0.89)
        same = [n for n, text in places if words(text) == words(title)]
        if same or len(places) == 1:
            drop.add(same[0] if same else places[0][0])
    if not drop:
        return "\n".join(lines)
    above = min(drop) - 1
    while above >= 0 and not lines[above].strip():
        above -= 1
    if above >= 0 and _LIST_HEADING.fullmatch(re.sub(r"^[\W_]+|[\W_]+$", "", lines[above])):
        drop.add(above)
    return "\n".join(description_lines("\n".join(
        line for n, line in enumerate(lines) if n not in drop or _URL.search(line))))


def shown_text(video, chapters_shown=False):
    """The show notes under a summary: as you edited them, else the description, without its
    chapter list if the summary has the chapters already (chapters_shown)."""
    return without_chapters(video) if chapters_shown and video.show_notes is None else note_text(video)


def note_markdown(video, chapters_shown=False):
    """The '## Show Notes' section of a video's note: edited, or the description (shown_text)."""
    if video.show_notes is None:
        return markdown(shown_text(video, chapters_shown))
    lines = _edited_lines(video.show_notes)
    if not lines:
        return ""
    body = [_edited_line(line, video.url) if line.strip() else "" for line in lines]
    for i, line in enumerate(lines[:-1]):   # plain lines keep their own lines, as in markdown(),
        plain, bullet = not _EDITED_MARKDOWN.match(line), _EDITED_BULLET.match(line)
        if body[i] and body[i + 1] and (plain or (bullet and not _EDITED_MARKDOWN.match(lines[i + 1]))):
            body[i] += "  "   # ... and so does one right after a bullet (0.82)
    return "## Show Notes\n\n" + "\n".join(body) + "\n"


def format_views(count):
    """12345 -> '12,345 views', 1 -> '1 view', 0 or None -> ''."""
    if not count:
        return ""
    return f"{count:,} view" + ("" if count == 1 else "s")
