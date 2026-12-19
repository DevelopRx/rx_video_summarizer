"""Summary styles: the built-in ones and your own."""

import re
from typing import NamedTuple

# How every built-in style writes a list item, so all of them look the same:
# "- [12:34] **A few words** — one sentence". The time comes first, before the text.
ITEM = ("start each item with its timestamp, then a short name in bold, then an em dash "
        "and the description, like this: - [12:34] **Short name** — description.")

STYLES = {
    "Key Points": (
        "Start with one sentence saying what the video is about. Then list the 5-10 most "
        f"important points as bullet points; {ITEM} The description is one or two sentences "
        "explaining the point, using the time where the video makes it."),
    "Short Summary": (
        "Write a concise summary of one or two paragraphs of plain prose: what the video is "
        "about, its main points and its conclusion. No headings, no lists and no timestamps."),
    "Detailed Notes": (
        "Write detailed notes in exactly these four sections, in this order:\n"
        "## Chapters\n"
        "A bullet list of the video's chapters: - [m:ss] Chapter title. If the video's own "
        "chapters are given above, list exactly those, with their times and titles. Otherwise "
        "divide the video into 4-10 chapters where the subject changes, and give each a short, "
        "descriptive title and the time it starts.\n"
        "## Overview\n"
        "Two to four sentences on what the video is about, who it's for and what it concludes.\n"
        "## Main Topics\n"
        "One ### heading per main topic, in the order the video covers them, starting with "
        "the time the topic begins: ### [m:ss] Topic name. Under each heading, give the full "
        "substance of that part of the video: the explanations, steps, facts, numbers, names, "
        "examples, comparisons and reasoning it presents, as several bullet points or a full "
        "paragraph. Only the heading has a timestamp: the bullet points and paragraphs under "
        "it have none. Don't reduce a topic to one line: a reader who hasn't watched the video "
        "should learn what it teaches about that topic. Topics usually follow the chapters, "
        "but merge or split them where the content calls for it.\n"
        "## Takeaways\n"
        f"3-6 bullet points with the most useful conclusions or advice; {ITEM} Use the time "
        "where the video makes the point; leave the time out for a takeaway drawn from the "
        "whole video."),
    "Key Moments": (
        "List the 6-12 most important moments of the video in the order they happen, as "
        f"bullet points; {ITEM} The description is one sentence about what happens or is said "
        "at that point."),
    "List from Title": (
        "The video's title promises a list (for example '11 Ways to Peel a Banana' or "
        "'5 Mistakes New Gardeners Make'). Give that list: every item the video covers, in "
        "the order the video presents them. Use a numbered list (1., 2., 3.) when the items "
        "are counted, ranked or done in steps; use bullet points when the order doesn't "
        f"matter. For each item, {ITEM} Use the time where that item begins; the description "
        "is one short sentence saying what it is or how it works. If the video covers a "
        "different number of items than the title says, list the ones it actually covers and "
        "say so in one line at the end. If the title doesn't promise a list, list the main "
        "tips, steps or items the video covers in the same way."),
}


# Added to the note name so each style gets its own file, e.g. "Solar Panels Explained - keypts"
STYLE_SUFFIX = {"Key Points": "keypts", "Short Summary": "short", "Detailed Notes": "detailed",
                "Key Moments": "moments", "List from Title": "list"}


BUILTIN_STYLES = dict(STYLES)


BUILTIN_SUFFIX = dict(STYLE_SUFFIX)


# Endings no style may have: "<name> - transcript.md" is the video's transcript file
# (export.TRANSCRIPT_SUFFIX), and a note with that name would be written over by it (0.73)
RESERVED_SUFFIXES = frozenset({"transcript"})


def apply_custom_styles(custom):
    """Add your own styles (saved in the settings file) to the built-in ones.
    custom is a list of {"name", "prompt", "suffix"}."""
    for current, builtin in ((STYLES, BUILTIN_STYLES), (STYLE_SUFFIX, BUILTIN_SUFFIX)):
        current.clear()
        current.update(builtin)
    for st in custom or []:
        try:
            name, prompt = str(st["name"]).strip(), str(st["prompt"]).strip()
        except (KeyError, TypeError):
            continue
        if not name or not prompt or name in BUILTIN_STYLES:
            continue
        STYLES[name] = prompt
        STYLE_SUFFIX[name] = free_suffix(suffix_for(st.get("suffix") or name), STYLE_SUFFIX.values())


def suffix_for(text):
    """A short, file-name-safe ending for a style, e.g. 'Action items' -> 'action-items'."""
    slug = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:20].strip("-")
    return slug or "custom"


def free_suffix(ending, taken=()):
    """ending, or 'ending-2', 'ending-3' ... if another style has it or it's reserved: each
    style needs a file ending of its own, and never the transcript file's."""
    taken = set(taken) | RESERVED_SUFFIXES
    base, n = ending, 2
    while ending in taken:
        ending, n = f"{base}-{n}", n + 1
    return ending


class StyleSpec(NamedTuple):
    """A summary style as it was when a job started. The job uses this copy, so changing
    the styles in the style editor while it runs can't change its instructions."""
    name: str
    prompt: str
    suffix: str


def style_spec(style):
    """A StyleSpec for a style name, from the styles as they are now. A style that no
    longer exists gets the Key Points instructions."""
    if isinstance(style, StyleSpec):
        return style
    return StyleSpec(str(style), STYLES.get(style) or STYLES["Key Points"], STYLE_SUFFIX.get(style, "summary"))


def with_style_suffix(base, style):
    """'Solar Panels' + 'Key Points' -> 'Solar Panels - keypts' (style: a name or a StyleSpec)."""
    suffix = style.suffix if isinstance(style, StyleSpec) else STYLE_SUFFIX.get(style, "summary")
    return f"{base} - {suffix}"


def strip_style_suffix(name):
    endings = "|".join(map(re.escape, STYLE_SUFFIX.values()))
    return re.sub(rf"\s+-\s+({endings})$", "", name.strip(), flags=re.I).strip()
