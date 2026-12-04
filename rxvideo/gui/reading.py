"""What the three reading boxes (Summary, Transcript, Ask Video) share: their look, clickable
times, the hand cursor and a comfortable line length."""
from tkinter.scrolledtext import ScrolledText

from .widgets import LINK_COLOR, READING_CHARS


def reading_box(parent, fonts, height, on_time):
    """A scrolled text box for reading, with the Markdown tags and clickable [m:ss] times.
    on_time(seconds) is called when a time is clicked."""
    box = ScrolledText(parent, wrap="word", font=fonts["text"], padx=8, pady=8, height=height)
    box.tag_configure("b", font=fonts["bold"])
    box.tag_configure("h", font=fonts["heading"], spacing1=6, spacing3=2)
    box.tag_configure("code", font=fonts["code"])
    box.tag_configure("muted", foreground="#777777")
    box.tag_configure("meta", foreground="#555555")
    box.tag_configure("you", font=fonts["bold"], spacing1=12, spacing3=4)
    box.tag_configure("ts", foreground=LINK_COLOR, underline=True)
    clickable_times(box, "ts", on_time)
    box.bind("<Configure>", lambda e: fit_reading_width(box, fonts["text"], e.width), add="+")
    return box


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
    is centred with wider side margins."""
    sample = "The quick brown fox jumps over the lazy dog. "
    most = int(font.measure(sample) / len(sample) * READING_CHARS)
    pad = max(8, (width - most) // 2)
    if int(str(box.cget("padx"))) != pad:
        box.configure(padx=pad)
