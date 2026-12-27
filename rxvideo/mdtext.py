"""Markdown text from outside (captions, titles, the AI's answers) made safe for a note.

Typora, Obsidian and other Markdown apps display HTML that is written in a note, so any tag in
text from outside must be written so it shows as text instead of running. Two rules do that:

- Outside code, "<img ..." is written "&lt;img ...": the app shows "<img ...".
- Inside code (`code` and ``` blocks), the app shows text exactly as written, so "&lt;" would
  show as "&lt;". There, an invisible character (U+200B, zero width space) is put after the
  "<": the code looks the same, and "<" followed by it can never start a tag.
- An image, ![alt](address), would be loaded from its address when the note is opened (a web
  address learns that the note was read). Outside code it is written \\![alt](address), a link
  to the picture; inside code, the invisible character goes between "!" and "[".
- A link only opens a web page (http or https). A link to anything else, [text](file:...),
  [text](\\\\server\\share), [text](javascript:...), is written [text\\](...): the app shows it
  as text, and a click can't open a file, another computer or a script. The same goes for a
  reference, [name]: file:..., and the PDF follows the same rule (LINK_SCHEMES). (0.73: it's
  the "](" that is escaped, where the address starts, so link text holding [brackets] or
  `code`, nested however deep, can't get round it.)

The second rule means safety doesn't depend on finding code exactly the way a Markdown app
does. If this module takes something for code that an app doesn't, the tag is still harmless;
if it misses some code, the code shows "&lt;" instead of "<". Either mistake is cosmetic.

Code fences and code spans are found the way CommonMark (the Markdown standard) finds them, and
every part of the program that looks for code blocks uses CodeFences, so they all agree.
"""
import re

INVISIBLE = "​"   # zero width space: put after "<" inside code, so no tag can start there

# A "<" that starts an HTML tag, comment or declaration (Markdown apps also read "<?" and "<!")
_ANY_TAG_START = re.compile(r"<(?=[A-Za-z/!?])")
# The same, but leaving <https://...> links alone (Markdown shows them as links, never as HTML)
_TAG_START = re.compile(r"<(?!https?://[^\s<>]+>)(?=[A-Za-z/!?])")
# An image, ![alt](address) or ![alt][ref]: a Markdown app loads it from the address as soon
# as the note is opened. Text from outside may only link to a picture, never load one. The
# backslashes before it are counted: after an even number (\\ is a backslash shown as text)
# the "!" still starts an image.
_IMAGE_START = re.compile(r"(\\*)!\[")

# Links open only web pages; an empty address ([12:34]() with no video link) goes nowhere
LINK_SCHEMES = ("https://", "http://")
# Where a link's address starts, [text](address) or [text](<address>), with the backslashes
# before the "]" (as above). Decided here rather than from the link text, which may hold
# [brackets] and `code`, nested any depth (0.73)
_LINK_ADDRESS = re.compile(r"(\\*)\]\(")
_ADDRESS = re.compile(r"[ \t]*<?[ \t]*([^\s)>]*)")
# A link reference, [name]: address, at the start of a line
_LINK_REFERENCE = re.compile(r"^( {0,3})\[((?:\\.|[^\[\]\\\n])+)\]:[ \t]*<?([^\s>]*)", re.M)

# ***bold italic***, **bold** and *italic* in a line (0.81). A single star counts only at the edge
# of a word, so "2 * 3 * 4" and "a*b*c" stay as they are.
_EMPHASIS = re.compile(r"(?<![\w*\\])\*\*\*(?![\s*])[^*\n]+(?<!\s)\*\*\*(?![\w*])"
                      r"|\*\*[^*\n]+\*\*"
                      r"|(?<![\w*\\])\*(?![\s*])[^*\n]*(?<!\s)\*(?![\w*])")


def _without_code_stars(line):
    """The line with the stars inside `code` replaced (by \\0), every place staying the same."""
    for start, end in code_spans(line):
        line = line[:start] + line[start:end].replace("*", "\0") + line[end:]
    return line


def emphasis(line):
    """The bold and italic words of a line: [(start, end, stars)], the stars included; 1 star is
    italic, 2 bold, 3 both. Stars inside `code`, such as `*.txt`, are just stars (0.82)."""
    return [(*m.span(), next(n for n in (3, 2, 1) if m.group().startswith("*" * n)))
            for m in _EMPHASIS.finditer(_without_code_stars(line))]


def without_bold_marks(line):
    """The line without its ** marks, except those inside `code`."""
    if "**" not in line:
        return line
    return _without_code_stars(line).replace("**", "").replace("\0", "*")


def whole_characters(text):
    """text with every emoji in one piece. A server can send one as two halves (surrogates),
    which can't be saved: two halves are joined, and a half on its own becomes a question mark."""
    if not re.search("[\ud800-\udfff]", text or ""):
        return text
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


# A code fence: up to 3 spaces, then ``` or ~~~ (or longer), then an optional info string
_FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


class CodeFences:
    """Follows the code blocks of a Markdown text, line by line, the way CommonMark does:
    a block opens with ``` or ~~~ (at most 3 spaces in), and only closes with the same
    character, at least as many times, with nothing else on the line. A ``` line whose info
    string has a backtick isn't a fence. A block left open runs to the end of the text.

        fences = CodeFences()
        for line in text.split("\\n"):
            if fences.feed(line): ...   # the line belongs to a code block (fences included)
    """

    def __init__(self):
        self.open = None   # (character, length) of the open fence, or None

    @property
    def inside(self):
        return self.open is not None

    def feed(self, line):
        """True if the line is part of a code block, its fence lines included."""
        if self.open:
            char, length = self.open
            if re.fullmatch(rf" {{0,3}}{re.escape(char)}{{{length},}}[ \t]*", line):
                self.open = None
            return True
        m = _FENCE_OPEN.match(line)
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            self.open = (m.group(1)[0], len(m.group(1)))
            return True
        return False


def code_spans(line):
    """Where the `code` of one line is: a list of (start, end), backticks included. As in
    CommonMark, a run of backticks that isn't escaped with a backslash opens a span, which
    ends at the next run of exactly as many backticks; a run that is never closed is text."""
    spans, i, n = [], 0, len(line)
    while i < n:
        c = line[i]
        if c == "\\":   # a backslash escape (outside code): the next character is text
            i += 2
            continue
        if c != "`":
            i += 1
            continue
        j = i
        while j < n and line[j] == "`":
            j += 1
        run, k, close = j - i, j, None
        while k < n:
            if line[k] != "`":
                k += 1
                continue
            m = k
            while m < n and line[m] == "`":
                m += 1
            if m - k == run:
                close = m
                break
            k = m
        if close is None:
            i = j   # never closed: these backticks are just text
        else:
            spans.append((i, close))
            i = close
    return spans


def defuse_code(text):
    """Code with every tag start and image made harmless, looking the same: an invisible
    character after "<", and between "!" and "["."""
    text = _ANY_TAG_START.sub("<" + INVISIBLE, text or "")
    return text.replace("![", "!" + INVISIBLE + "[")


def restore_code(text):
    """defuse_code undone, for output that escapes text itself (the PDF)."""
    return (text or "").replace("<" + INVISIBLE, "<").replace("!" + INVISIBLE + "[", "![")


def _unload_image(m):
    slashes = m.group(1)
    return slashes + ("" if len(slashes) % 2 else "\\") + "!["


def _unlink(text, then=""):
    """[text](file:...) -> [text\\](file:...): shown as text, since an escaped "]" never ends
    link text. A web link is left as it is, and so is an empty one, [12:34](), and a "]"
    that is already escaped. A line that ends in "](" is escaped too: Markdown lets the
    address start on the next line. then: what follows text on its line, if it's written
    apart (the show notes write each web address as <https://...> themselves), so a "](" at
    the very end of text is judged by the address that comes next; then itself is not changed."""
    full = text + then
    out, pos = [], 0
    for m in _LINK_ADDRESS.finditer(full):
        slashes = m.group(1)
        if m.start() + len(slashes) >= len(text):
            break
        if len(slashes) % 2:
            continue
        found = _ADDRESS.match(full, m.end())
        address = found.group(1)
        if address.lower().startswith(LINK_SCHEMES) or (not address and full[found.end():found.end() + 1] == ")"):
            continue
        bracket = m.start() + len(slashes)
        out.append(text[pos:bracket] + "\\")
        pos = bracket
    out.append(text[pos:])
    return "".join(out)


def _unlink_reference(m):
    """[name]: file:... -> \\[name\\]: file:...: shown as text. Only a web address is kept, not
    an empty one (0.73): Markdown lets the address of a reference start on the next line."""
    if m.group(3).lower().startswith(LINK_SCHEMES):
        return m.group(0)
    return f"{m.group(1)}\\[{m.group(2)}\\]:" + m.group(0)[m.end(2) + 2 - m.start():]


def _escape_outside_code(text, then=""):
    text = _TAG_START.sub("&lt;", text)
    text = _IMAGE_START.sub(_unload_image, text)
    text = _unlink(text, then)
    return _LINK_REFERENCE.sub(_unlink_reference, text)


def escape_plain(text, then=""):
    """Text from outside that is never Markdown (a caption, a title, a chapter name, a
    question): every tag is shown as text, and an image becomes a link. then: what follows
    the text on its line, written already (a <https://...> link), for the link rule only."""
    return _escape_outside_code(text or "", then)


def escape_html(text):
    """One line of Markdown from outside (the AI's answer): tags outside `code` are written
    "&lt;...", tags inside it get the invisible character, and images become links."""
    text = text or ""
    out, pos = [], 0
    for start, end in code_spans(text):
        out.append(_escape_outside_code(text[pos:start]))
        out.append(defuse_code(text[start:end]))
        pos = end
    out.append(_escape_outside_code(text[pos:]))
    return "".join(out)


def escape_html_md(md):
    """escape_html for every line of a Markdown text; lines of ``` code blocks are defused."""
    fences, out = CodeFences(), []
    for line in (md or "").split("\n"):
        out.append(defuse_code(line) if fences.feed(line) else escape_html(line))
    return "\n".join(out)
