"""Showing simple Markdown in a text box, and turning the box back into Markdown."""

import re

from ..captions import TS_RE, parse_ts, time_link
from ..mdtext import CodeFences, defuse_code, escape_html, escape_plain
from ..links import url_at


# An address that can be written as a <link>: http(s), with no spaces or angle brackets
_PLAIN_URL = re.compile(r"https?://[^\s<>]+")

# [12:34], or [12:34](https://...) if the AI wrote the time as a link already
_TIME_OR_LINK_RE = re.compile(TS_RE.pattern + r"(?:\(https?://[^)\s]+\))?")


class MarkdownWriter:
    """Shows simple Markdown (headings, bullets, **bold**, [m:ss] timestamps) in a Text
    box, all at once or piece by piece while an answer streams in. Finished lines are
    shown formatted; the line still being written is shown as plain text."""

    def __init__(self, box, max_seconds=lambda: 0):
        self.box = box
        self.max_seconds = max_seconds   # video length, so impossible times aren't linked
        self.buf = ""
        self.tags = ()
        self.fences = CodeFences()       # inside a ``` code block, lines are shown as they are
        self.begin()

    def begin(self):
        """Start writing at the current end of the box."""
        self.box.mark_set("live", "end-1c")
        self.box.mark_gravity("live", "left")
        self.reset(None)

    def reset(self, label):
        """Remove what was written since begin(); optionally show a gray note first."""
        box = self.box
        box.delete("live", "end-1c")
        self.buf = ""
        self.fences = CodeFences()
        self.tags = ("muted",) if label else ()
        if label:
            box.insert("end", label + "\n\n", "muted")
        box.mark_set("partial", "end-1c")
        box.mark_gravity("partial", "left")

    def feed(self, piece):
        box = self.box
        at_bottom = box.yview()[1] > 0.98
        self.buf += piece
        box.delete("partial", "end-1c")
        *finished, self.buf = self.buf.split("\n")
        for line in finished:
            self.line(line, self.tags)
            box.insert("end", "\n")
        box.mark_set("partial", "end-1c")
        box.insert("end", self.buf, self.tags)
        if at_bottom:  # follow the text unless you've scrolled up to read
            box.see("end")

    def write(self, md, tags=()):
        self.fences = CodeFences()
        for line in md.splitlines():
            self.line(line, tags)
            self.box.insert("end", "\n")

    def line(self, line, extra=()):
        if self.fences.feed(line):  # code, fences included: no headings, bullets, bold or times
            self.box.insert("end", line, ("code",) + extra)
            return
        heading = re.match(r"^(#{1,6})\s+(.*)", line)
        bullet = re.match(r"^(\s*)[-*+]\s+(.*)", line)
        if heading:  # the level is kept for the export (all levels look the same here)
            level = f"hl{len(heading.group(1))}"
            self.inline(heading.group(2).replace("**", ""), ("h", level) + extra)
        elif bullet:
            self.box.insert("end", "    " * (len(bullet.group(1)) // 2) + "•  ", extra)
            self.inline(bullet.group(2), extra)
        else:
            self.inline(line, extra)

    def inline(self, text, tags=()):
        for part in re.split(r"(\*\*[^*]+\*\*)", text):
            if len(part) > 4 and part.startswith("**") and part.endswith("**"):
                self.times(part[2:-2], tags + ("b",))
            elif part:
                self.times(part, tags)

    def times(self, text, tags):
        """Insert text, turning [12:34] timestamps into clickable times. A time the AI wrote
        as a link, [12:34](https://...), is shown the same way."""
        pos, limit = 0, self.max_seconds()
        for m in _TIME_OR_LINK_RE.finditer(text):
            secs = parse_ts(m.group(1))
            if limit and secs > limit + 5:
                continue  # not a time in this video
            if m.start() > pos:
                self.box.insert("end", text[pos:m.start()], tags)
            self.box.insert("end", m.group(1), tags + ("ts", f"ts_{secs}"))   # shown as 12:34
            pos = m.end()
        if pos < len(text):
            self.box.insert("end", text[pos:], tags)


def markdown_from_box(box, video_url, image_md=""):
    """A Text box's formatted content as Markdown (headings, bold, bullets, timestamps
    as links, the thumbnail as an image). HTML tags and images in the text (the AI's answer
    can carry them over from captions) are written so Markdown apps show them instead of
    running or loading them, code included (see mdtext.py)."""
    lines, active = [[]], set()
    for kind, value, _index in box.dump("1.0", "end-1c", text=True, tag=True, image=True):
        if kind == "tagon":
            active.add(value)
        elif kind == "tagoff":
            active.discard(value)
        elif kind == "image":
            lines[-1].append((None, frozenset(active)))
        elif kind == "text":
            for i, part in enumerate(value.split("\n")):
                if i:
                    lines.append([])
                if part:
                    lines[-1].append((part, frozenset(active)))
    def inline_md(segs):
        line = ""
        for text, t in segs:
            ts = next((tag for tag in t if tag.startswith("ts_")), None)
            if ts:
                piece = time_link(text, url_at(video_url, int(ts[3:])))
            else:
                piece = text
            if "b" in t and text.strip():  # **bold**, with spaces kept outside the stars
                lead, core, trail = re.match(r"^(\s*)(.*?)(\s*)$", piece, re.S).groups()
                piece = f"{lead}**{core}**{trail}"
            line += piece
        return line

    out, in_code = [], False   # out: (markdown line, is it inside a code block)
    fences = CodeFences()
    for segs in lines:
        tags = set().union(*(t for _, t in segs)) if segs else set()
        if "shownotes" in tags:   # written from the video by the window, if Show notes is checked
            continue
        if any(text is None for text, _ in segs) or "thumb_placeholder" in tags:
            if image_md:
                out += [(image_md, False), ("", False)]
            continue
        raw = "".join(text for text, _ in segs)
        if "code" in tags:  # code blocks look exactly as written, fences included
            fences.feed(raw)
            in_code = fences.inside   # (an empty line in a block has no "code" tag)
            out.append((defuse_code(raw.rstrip()), True))
        elif not raw.strip():
            out.append(("", in_code))
        elif "title" in tags:
            out += [("# " + escape_plain(raw.strip()), False), ("", False)]
        elif "link" in tags:   # the video's address, as a link (anything else is shown as text)
            link = raw.strip()
            out += [(f"<{link}>" if _PLAIN_URL.fullmatch(link) else escape_plain(link), False), ("", False)]
        elif "meta" in tags:
            out += [(escape_plain(raw.strip()), False), ("", False)]
        elif "h" in tags:
            # the AI's heading level; "#" becomes "##" because the note's title is the only "#"
            level = max([int(t[2:]) for t in tags if re.fullmatch(r"hl\d", t)] or [2])
            out.append(("#" * max(2, level) + " " + escape_html(inline_md(segs).strip()), False))
        else:
            line = escape_html(inline_md(segs))
            if "you" in tags:
                line = f"**{line.strip()}**"
            bullet = re.match(r"^( *)•\s+(.*)$", line)
            if bullet:
                line = "  " * (len(bullet.group(1)) // 4) + "- " + bullet.group(2)
            elif "muted" in tags:
                line = f"*{line.strip()}*"
            out.append((line.rstrip(), False))
    # at most one empty line in a row, except inside code blocks
    kept = []
    for line, code in out:
        if line or code or (kept and kept[-1]):
            kept.append(line)
    return "\n".join(kept).strip("\n") + "\n"
