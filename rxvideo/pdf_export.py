"""Saving a note as a PDF, with bookmarks: the contents panel a PDF viewer shows at the side,
one entry per heading (Chapters, Overview, Main Topics and each topic, Takeaways, Transcript).

The note's Markdown is turned into simple HTML here, and fpdf2 lays it out. Only the Markdown
this program writes needs to be understood: headings, paragraphs, bullet and numbered lists,
**bold**, *italics*, `code`, code blocks, links, <links> and the thumbnail.
"""
import functools
import html
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

from .config import asset_path, log
from .export import IMAGES_DIR
from .mdtext import LINK_SCHEMES, CodeFences, restore_code   # links only open web pages, as in notes

PAGE_FORMAT = "A4"
FONT = "OpenSans"   # Open Sans, in the assets folder (SIL Open Font License, see OFL.txt)
FONT_FILES = {"": "OpenSans-Regular.ttf", "B": "OpenSans-Bold.ttf",
              "I": "OpenSans-Italic.ttf", "BI": "OpenSans-BoldItalic.ttf"}
THUMB_WIDTH_PT = 330   # the thumbnail's width on the page, about a third of a full-size image
TEXT_COLOR, LINK_COLOR, MUTED_COLOR = "#333333", "#4183c4", "#777777"
KEEP_WITH_NEXT_MM = 30   # a heading this close to the bottom of a page starts the next page
LINE_HEIGHT = 1.45   # space between lines in paragraphs and lists, like a web page
_SPACED = f' style="line-height:{LINE_HEIGHT}"'


# ----- Markdown -> simple HTML -----
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_LIST_ITEM = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
_LINKED_IMAGE = re.compile(r"^\[!\[([^\]]*)\]\(([^)\s]+)\)\]\(([^)\s]+)\)$")
_IMAGE = re.compile(r"^!\[([^\]]*)\]\(([^)\s]+)\)$")
_HTML_IMAGE = re.compile(r'<img\s[^>]*src="([^"]+)"', re.I)
_LINK = re.compile(r"\[((?:\\.|[^\]\\])*)\]\(([^)\s]+)\)")
_AUTOLINK = re.compile(r"<(https?://[^>\s]+)>")
_CODE = re.compile(r"`([^`]+)`")
_ESCAPED = re.compile(r"\\([\\`*_{}\[\]()#+\-.!>|~])")
_FRONT_MATTER = re.compile(r"\A---\n.*?\n---\n+", re.S)
# The entities a note uses for text that must not be read as HTML ("&lt;img" for "<img")
_ENTITY = re.compile(r"&(?:lt|gt|amp|quot|apos|#\d{1,7}|#[xX][0-9a-fA-F]{1,6});")
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".gif")
# Characters a file name in _images never has: separators, a drive's ":", control characters
_NOT_IN_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _decode_entities(text):
    """&lt; -> <, &amp; -> &, as a Markdown app shows them (the PDF escapes text itself)."""
    return _ENTITY.sub(lambda m: html.unescape(m.group(0)), text)


def _plain(text):
    """A line's text without Markdown: for bookmarks."""
    text = _LINK.sub(lambda m: m.group(1), text)
    text = _AUTOLINK.sub(lambda m: m.group(1), text)
    text = re.sub(r"\*\*\*(.+?)\*\*\*|\*\*(.+?)\*\*|\*(.+?)\*|`([^`]+)`", lambda m: next(g for g in m.groups() if g), text)
    return _decode_entities(_ESCAPED.sub(r"\1", text)).strip()


_HELD = re.compile(r"\x00(\d+)\x00")


def _inline(text, keep=None):
    """One line of Markdown as HTML: links, <links>, `code`, **bold** and *italics*.
    Finished pieces (code, links) are held aside as \\x00<n>\\x00 while the rest is worked on.
    A link's text is worked on by a call of its own, which shares `keep`: the text can hold
    pieces held already (`code` in a link), so they are put back only at the end, by the
    first call."""
    top = keep is None
    if top:
        keep = []
        text = text.replace("\x00", "")   # (never in a note: it would be read as a held piece)

    def hold(piece):
        keep.append(piece)
        return f"\x00{len(keep) - 1}\x00"

    text = _CODE.sub(lambda m: hold(f"<code>{html.escape(m.group(1))}</code>"), text)
    text = _LINK.sub(lambda m: hold(_link(m.group(2), _inline(m.group(1), keep))), text)
    text = _AUTOLINK.sub(lambda m: hold(f'<a href="{html.escape(m.group(1), quote=True)}">'
                                        f"{html.escape(m.group(1))}</a>"), text)
    text = _ESCAPED.sub(lambda m: hold(html.escape(m.group(1))), text)
    text = html.escape(_decode_entities(text), quote=False)
    text = re.sub(r"(?<!\*)\*\*\*(?!\*)(.+?)(?<!\*)\*\*\*(?!\*)", r"<b><i>\1</i></b>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", text)
    if not top:
        return text

    def put_back(m):   # a held piece can hold earlier pieces (a link's text with its code)
        return _HELD.sub(put_back, keep[int(m.group(1))])
    return _HELD.sub(put_back, text)


def _link(href, label_html):
    """A link that opens a web page; any other kind (file:, javascript:, ...) is shown as its
    text only: the note's text comes partly from the AI and the video's captions."""
    if href.lower().startswith(LINK_SCHEMES):
        return f'<a href="{html.escape(href, quote=True)}">{label_html}</a>'
    return label_html


def _thumbnail_name(src):
    """The file name if src is "_images/<file>" (as the note writes it), else None. Decided
    from the text alone, before anything on the disk or the network is touched: on Windows,
    even looking up a path such as //server/share/x.jpg connects to that server."""
    parts = unquote(src).split("/")
    if len(parts) != 2 or parts[0] != IMAGES_DIR:
        return None
    name = parts[1]
    if not name.strip(" .") or _NOT_IN_NAME.search(name) or not name.lower().endswith(IMAGE_TYPES):
        return None
    return name


def _image_tag(src, base_folder):
    """An <img> for the note's own thumbnail, or "" for anything else. Only image files in
    the note's _images folder are used: the note's text comes partly from the AI and the
    video's captions, so an image line there must never pull another file on this computer
    (an absolute path, one with "..", or one on another computer) into a PDF that may be shared.
    Whether it is one is decided from its text, before the disk is looked at."""
    name = _thumbnail_name(src)
    if name is None:
        log.warning("PDF: left out an image that isn't the note's thumbnail: %s", src)
        return ""
    if not base_folder:
        return ""
    folder = Path(base_folder) / IMAGES_DIR
    path = folder / name
    try:   # (a link in _images pointing elsewhere is refused too)
        if not path.is_file() or not path.resolve().is_relative_to(folder.resolve()):
            log.warning("PDF: thumbnail not found: %s", path)
            return ""
    except (OSError, ValueError):
        return ""
    return f'<p><img src="{html.escape(str(path), quote=True)}" width="{THUMB_WIDTH_PT}"></p>'


def markdown_to_html(md, base_folder=None):
    """The note's Markdown as HTML for fpdf2. YAML properties at the top are left out: they
    are for Markdown apps. Headings carry their plain text in data-title, for the bookmark."""
    # code in the note has an invisible character after "<" (see mdtext.py); the PDF escapes
    # all text itself, so it's taken out again
    md = _FRONT_MATTER.sub("", restore_code(md.replace("\r\n", "\n")))
    out, para, lists, code = [], [], [], None
    item_break = False   # did the list item's last line end in a line break?
    fences = CodeFences()

    def end_para():
        # a line ending in two spaces is a line break, as in Markdown apps:
        # the show notes keep the description's own lines that way
        if para:
            lines, line = [], []
            for text, brk in para:
                line.append(text)
                if brk:
                    lines.append(line)
                    line = []
            lines = [part for part in (*lines, line) if part]
            out.append(f"<p{_SPACED}>{'<br>'.join(_inline(' '.join(part)) for part in lines)}</p>")
            para.clear()

    def end_lists(depth=0):
        while len(lists) > depth:
            out.append(f"</{lists.pop()[0]}>")

    for line in md.split("\n"):
        if code is not None:   # inside a code block
            fences.feed(line)
            if not fences.inside:   # its closing fence
                out.append(f"<pre>{html.escape(chr(10).join(code))}</pre>")
                code = None
            else:
                code.append(line)
            continue
        if fences.feed(line):   # a code block starts
            end_para()
            end_lists()
            code = []
            continue
        stripped = line.strip()
        if not stripped:
            end_para()
            end_lists()
            continue
        heading = _HEADING.match(stripped)
        if heading:
            end_para()
            end_lists()
            level, text = len(heading.group(1)), heading.group(2)
            title = html.escape(_plain(text), quote=True)
            out.append(f'<h{level} data-title="{title}">{_inline(text)}</h{level}>')
            continue
        image = _LINKED_IMAGE.match(stripped) or _IMAGE.match(stripped)
        html_image = _HTML_IMAGE.search(stripped) if stripped.startswith("<") else None
        if image or html_image:
            end_para()
            end_lists()
            out.append(_image_tag(image.group(2) if image else html_image.group(1), base_folder))
            continue
        if re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", stripped):
            end_para()
            end_lists()
            out.append("<hr>")
            continue
        item = _LIST_ITEM.match(line)
        if item:
            end_para()
            depth = len(item.group(1).replace("\t", "    ")) // 2 + 1
            kind = "ul" if item.group(2) in "-*+" else "ol"
            end_lists(depth)
            if lists and len(lists) == depth and lists[-1][0] != kind:
                end_lists(depth - 1)
            while len(lists) < depth:
                start = re.match(r"\d+", item.group(2))
                first = int(start.group()) if start else 1
                start_attr = f' start="{first}"' if kind == "ol" and first != 1 else ""
                out.append(f"<{kind}{start_attr}{_SPACED}>")
                lists.append((kind, depth))
            out.append(f"<li>{_inline(item.group(3).rstrip())}</li>")
            item_break = line.endswith("  ")
            continue
        if lists:   # a line that continues the last list item
            out[-1] = out[-1][:-5] + ("<br>" if item_break else " ") + _inline(stripped) + "</li>"
            item_break = line.endswith("  ")
            continue
        para.append((stripped, line.endswith("  ")))
    end_para()
    end_lists()
    if code is not None:
        out.append(f"<pre>{html.escape(chr(10).join(code))}</pre>")
    return "".join(out)   # no line breaks between tags: they would show as blank lines


# ----- fonts -----
# Fonts that come with each system, for characters Open Sans doesn't have (Chinese, Japanese,
# Korean, Hindi, symbols...). Only those that cover characters in the note are loaded.
WINDOWS_FALLBACKS = ("seguisym.ttf", "msyh.ttc", "YuGothR.ttc", "msgothic.ttc", "malgun.ttf",
                     "Nirmala.ttc", "Nirmala.ttf", "arial.ttf", "seguihis.ttf")
MAC_FALLBACKS = ("/Library/Fonts/Arial Unicode.ttf", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
                 "/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc",
                 "/System/Library/Fonts/AppleSDGothicNeo.ttc", "/System/Library/Fonts/Apple Symbols.ttf")
LINUX_FALLBACKS = ("NotoSansCJK-Regular.ttc", "NotoSansCJKsc-Regular.otf", "NotoSansCJKjp-Regular.otf",
                   "NotoSans-Regular.ttf", "DejaVuSans.ttf", "NotoSansSymbols2-Regular.ttf")


def _system_fonts():
    """The fallback font files this system has, in order of preference."""
    if sys.platform.startswith("win"):
        folders = [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"]
        if os.environ.get("LOCALAPPDATA"):
            folders.append(Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "Windows" / "Fonts")
        return [f / name for name in WINDOWS_FALLBACKS for f in folders if (f / name).is_file()]
    if sys.platform == "darwin":
        return [Path(p) for p in MAC_FALLBACKS if Path(p).is_file()]
    found = {}
    for folder in (Path("/usr/share/fonts"), Path.home() / ".local/share/fonts", Path.home() / ".fonts"):
        if folder.is_dir():
            for path in folder.rglob("*"):
                if path.name in LINUX_FALLBACKS and path.name not in found:
                    found[path.name] = path
    return [found[name] for name in LINUX_FALLBACKS if name in found]


@functools.lru_cache(maxsize=None)
def _characters(path):
    """The characters a font file has (the first font, for a collection)."""
    from fontTools.ttLib import TTFont
    try:
        with TTFont(str(path), fontNumber=0, lazy=True) as font:
            return frozenset(chr(c) for c in font.getBestCmap() or {})
    except Exception:   # a damaged or unusual font file: just don't use it
        log.warning("PDF: couldn't read the font %s", path, exc_info=True)
        return frozenset()


def _fallback_fonts(text, main_font):
    """Fallback font files for the characters in text that main_font lacks."""
    missing = {c for c in set(text) - _characters(main_font) if c.isprintable() and not c.isspace()}
    chosen = []
    for path in _system_fonts() if missing else ():
        covers = missing & _characters(path)
        if covers:
            chosen.append(path)
            missing -= covers
        if not missing:
            break
    if missing:
        log.info("PDF: no font found for %d character(s), e.g. %r", len(missing), "".join(sorted(missing)[:10]))
    return chosen


# ----- HTML -> PDF -----
def _font_paths():
    """{style: path} for the bundled font, or None if a file is missing."""
    paths = {style: asset_path(name) for style, name in FONT_FILES.items()}
    return None if None in paths.values() else paths


def write_pdf(md, pdf_path, base_folder=None, title="", author=""):
    """Write the note as a PDF at pdf_path. The PDF opens with its bookmarks showing.
    Raises ImportError if fpdf2 isn't installed, OSError if the file can't be written."""
    from fpdf import FPDF
    from fpdf.enums import PageMode
    from fpdf.fonts import FontFace, TextStyle
    from fpdf.html import HTML2FPDF

    class Html(HTML2FPDF):
        """One bookmark per heading, with its whole title. (fpdf2 makes one for every piece
        of text in a heading, so "2:30 Topic", with 2:30 a link, would give two.)"""
        def handle_starttag(self, tag, attrs):
            # (_end_paragraph, heading_level and current_font_is_set_on_page are fpdf2's own
            # internals, checked by self_check() and --doctor. Without them the PDF is still
            # made, only with headings that may start low on a page or doubled bookmarks.)
            if re.fullmatch(r"h[2-6]", tag) and hasattr(self, "_end_paragraph"):   # keep a heading with its text
                self._end_paragraph()   # lay out what comes before, so the page position is known
                if self.pdf.will_page_break(KEEP_WITH_NEXT_MM):
                    attrs = [*attrs, ("style", "break-before: page")]   # fpdf2's own page break
            super().handle_starttag(tag, attrs)
            if re.fullmatch(r"h[1-6]", tag):
                title = dict(attrs).get("data-title")
                if title:
                    self.pdf.start_section(title, int(tag[1]) - 1, strict=False)

        def handle_endtag(self, tag):
            super().handle_endtag(tag)
            if re.fullmatch(r"h[1-6]", tag):
                # fpdf2 2.9 bug: after a heading drawn partly in a fallback font (Chinese, say),
                # the next text was written without setting its font, and didn't show.
                self.pdf.current_font_is_set_on_page = False

        def _write_data(self, data):
            level, self.heading_level = getattr(self, "heading_level", None), None   # bookmark already added
            try:
                super()._write_data(data)
            finally:
                self.heading_level = level

    class Pdf(FPDF):
        HTML2FPDF_CLASS = Html

        def footer(self):
            self.set_y(-12)
            self.set_font(FONT, size=8)
            self.set_text_color(MUTED_COLOR)
            self.cell(0, 6, str(self.page_no()), align="C")

    pdf = Pdf(format=PAGE_FORMAT)
    fonts = _font_paths()
    family = FONT
    if fonts:
        for style, path in fonts.items():
            pdf.add_font(FONT, style, str(path))
        fallbacks = []
        for i, path in enumerate(_fallback_fonts(md, fonts[""])):
            pdf.add_font(f"fallback{i}", "", str(path))
            fallbacks.append(f"fallback{i}")
        if fallbacks:   # bold or italic text uses them too, as plain text
            pdf.set_fallback_fonts(fallbacks, exact_match=False)
    else:   # the font files are missing: fall back to a built-in font (Latin text only)
        log.warning("PDF: Open Sans not found in the assets folder; using Helvetica")
        family = "helvetica"
    pdf.set_title(title)
    pdf.set_author(author)
    pdf.set_creator("Rx Video Summarizer")
    pdf.page_mode = PageMode.USE_OUTLINES   # open with the bookmarks panel showing
    pdf.set_margins(18, 16, 18)
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_page()
    pdf.set_font(family, size=10.5)
    pdf.set_text_color(TEXT_COLOR)
    # b_margin is a share of the heading's own size (fpdf2 multiplies it by the font size)
    heading = dict(color=TEXT_COLOR, font_family=family, font_style="B", b_margin=0.3)
    styles = {
        "h1": TextStyle(font_size_pt=20, t_margin=0, **heading),
        "h2": TextStyle(font_size_pt=15, t_margin=7, **heading),
        "h3": TextStyle(font_size_pt=12.5, t_margin=5, **heading),
        "h4": TextStyle(font_size_pt=11.5, t_margin=4, **heading),
        "h5": TextStyle(font_size_pt=10.5, t_margin=3, **heading),
        "h6": TextStyle(font_size_pt=10, t_margin=3, **heading),
        "p": TextStyle(t_margin=2.5, b_margin=0),
        "li": TextStyle(l_margin=6, t_margin=1.2),
        "ul": TextStyle(t_margin=1.5),
        "ol": TextStyle(t_margin=1.5),
        "pre": TextStyle(font_family=family, color=MUTED_COLOR, t_margin=3),
        "a": FontFace(color=LINK_COLOR),
        "code": FontFace(family=family, color=MUTED_COLOR),
    }
    pdf.write_html(markdown_to_html(md, base_folder), font_family=family, tag_styles=styles,
                   li_prefix_color=TEXT_COLOR, ul_bullet_char="disc", warn_on_tags_not_matching=False)
    pdf_path = Path(pdf_path)
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    temp = pdf_path.with_suffix(".pdf.tmp")
    try:
        pdf.output(str(temp))
        temp.replace(pdf_path)   # never leave a half-written PDF behind
    finally:
        temp.unlink(missing_ok=True)
    return pdf_path


FPDF_INTERNALS = ("_end_paragraph", "_write_data", "handle_starttag", "handle_endtag")
_CHECK_NOTE = """# How Solar Panels Work

## Chapters
- [0:10](https://www.youtube.com/watch?v=abc&t=10s) Introduction

## Main Topics

### [2:10](https://www.youtube.com/watch?v=abc&t=130s) How a cell makes electricity

Sunlight frees electrons in the silicon, and the **electric field** moves them along.
"""


def self_check():
    """None if this fpdf2 makes PDFs with bookmarks the way this program expects; otherwise
    why not, in a few words. Used by --doctor: this module relies on parts of fpdf2's HTML
    reader that aren't public, and an fpdf2 update could change them."""
    try:
        import fpdf
        from fpdf.html import HTML2FPDF
    except ImportError:
        return "fpdf2 isn't installed"
    missing = [name for name in FPDF_INTERNALS if not hasattr(HTML2FPDF, name)]
    if missing:
        return (f"fpdf2 {fpdf.__version__} changed the parts this program uses for headings and "
                f"bookmarks ({', '.join(missing)}): PDFs may have doubled bookmarks")
    import tempfile
    try:
        with tempfile.TemporaryDirectory() as folder:
            data = write_pdf(_CHECK_NOTE, Path(folder) / "check.pdf", folder, title="Check").read_bytes()
    except Exception as e:   # anything fpdf2 raises
        return f"fpdf2 {fpdf.__version__} couldn't make a test PDF: {type(e).__name__}: {e}"
    if b"/Outlines" not in data:
        return f"fpdf2 {fpdf.__version__} made a test PDF without bookmarks"
    return None
