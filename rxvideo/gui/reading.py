"""What the three reading boxes (Summary, Transcript, Ask video) share: their look, clickable
times, the hand cursor and a comfortable line length. Their colors follow light and dark mode.
They are read-only (0.73): you can select and copy, but not type, paste or delete. Edit summary
(0.80) has a box of its own (summary_editor.py)."""
from . import theme
from .tokens import SIZE, SPACE
from .widgets import READING_CHARS, ScrolledText


def reading_box(parent, fonts, height, on_time, extra_tags=None):
    """A scrolled text box for reading, with the Markdown tags and clickable [m:ss] times.
    on_time(seconds) is called when a time is clicked. extra_tags(box, palette) colors a
    box's own tags (Find matches, the video's link), again whenever the mode changes."""
    box = ScrolledText(parent, wrap="word", font=fonts["text"], padx=SIZE.reading_pad,
                       pady=SIZE.reading_pad, height=height)
    box.tag_configure("b", font=fonts["bold"])
    box.tag_configure("i", font=fonts["italic"])
    box.tag_configure("bi", font=fonts["bold_italic"])
    box.tag_configure("h", font=fonts["heading"], spacing1=SPACE.xs, spacing3=SPACE.xxs)
    box.tag_configure("hi", font=fonts["heading_italic"])   # italic words in a heading
    box.tag_configure("code", font=fonts["code"])
    box.tag_configure("you", font=fonts["bold"], spacing1=SPACE.sm, spacing3=SPACE.xxs)
    box.tag_configure("ts", underline=True)

    def restyle(p):
        theme.style_text(box, p)
        box.tag_configure("muted", foreground=p.text_muted)
        box.tag_configure("meta", foreground=p.text_muted)
        box.tag_configure("code", background=p.surface_alt)
        box.tag_configure("ts", foreground=p.accent_text)
        if extra_tags:
            extra_tags(box, p)

    box._restyle = restyle
    restyle(theme.palette)
    clickable_times(box, "ts", on_time)
    box.bind("<Configure>", lambda e: fit_reading_width(box, fonts["text"], e.width), add="+")
    read_only(box)
    return box


def read_only(box):
    """Make a Text box read-only for you but not for the program (0.73). Unlike
    state="disabled", the program's own box.insert and box.delete still work, so the code that
    writes the summary, the transcript and the answers stays as it is; and you can still
    select, copy, use the arrow keys and click times and links.

    Tk's typing, Paste, Cut, Delete and Undo all change the box through its Tcl command, so
    that command is replaced by one that ignores changes; the program writes through the real
    one, which this gives box.insert, box.delete and box.replace.

    The replacement is written in Tcl, not Python (0.87): Tk's own bindings expect some
    commands to fail, such as Copy with nothing selected, and catch the error. An error in a
    Python command also ended the program's main loop, although Tk had caught it."""
    real = box._w + "_rx_text"
    box.tk.call("rename", box._w, real)

    box.tk.call("proc", box._w, "op args", f"""
        if {{$op in {{insert delete replace}} || ($op eq "edit" && [lindex $args 0] in {{undo redo}})}} {{
            return ""
        }}
        tailcall {{{real}}} $op {{*}}$args
    """)
    if box._tclCommands is None:   # so destroying the box removes the command too
        box._tclCommands = []
    box._tclCommands.append(box._w)

    def insert(index, chars, *tags):
        return box.tk.call((real, "insert", index, chars) + tags)

    def delete(index1, index2=None):
        return box.tk.call((real, "delete", index1) + ((index2,) if index2 is not None else ()))

    def replace(index1, index2, chars, *tags):
        return box.tk.call((real, "replace", index1, index2, chars) + tags)

    box.insert, box.delete, box.replace = insert, delete, replace


def clickable_times(box, tag, on_time):
    """Clicking text with this tag calls on_time(seconds) for the time it carries (ts_<seconds>)."""
    def click(event):
        seconds = time_at(box, event)
        if seconds is not None:
            on_time(seconds)

    box.tag_bind(tag, "<Button-1>", click)
    hand_cursor(box, tag)


def time_at(box, event):
    """The time (seconds) of the clickable time under the mouse, or None."""
    index = box.index(f"@{event.x},{event.y}")
    for tag in box.tag_names(index):
        if tag.startswith("ts_"):
            return int(tag[3:])
    return None


def hand_cursor(box, tag):
    box.tag_bind(tag, "<Enter>", lambda _e: box.configure(cursor="hand2"))
    box.tag_bind(tag, "<Leave>", lambda _e: box.configure(cursor=""))


def fit_reading_width(box, font, width):
    """Keep lines to about 120 characters in a wide window (easier to read): the text
    is centered with wider side margins."""
    sample = "The quick brown fox jumps over the lazy dog. "
    most = int(font.measure(sample) / len(sample) * READING_CHARS)
    pad = max(SIZE.reading_pad, (width - most) // 2)
    if int(str(box.cget("padx"))) != pad:
        box.configure(padx=pad)
