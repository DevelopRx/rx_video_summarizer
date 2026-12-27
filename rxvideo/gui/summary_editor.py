"""Editing the summary (0.80): Edit summary turns the Summary tab into an editor for the summary's
Markdown, with a small toolbar: Bold, Italic, Heading, Bullets, Undo and Redo (icons.py). The marks
stay visible (## for a heading, **bold**, *italic*, - for a bullet, [12:34] for a time) and are
styled as you type, so what you save is exactly what you see. Done and Cancel go back to reading.

The show notes, if they're included, are edited in the same box (0.81), under their own heading.
The Ask video tab has one of these editors too, for its questions and answers (0.87)."""
import re
import tkinter as tk
from tkinter import ttk

from ..captions import TS_RE
from ..mdtext import emphasis
from . import conventions as osc
from . import icons, theme
from .reading import fit_reading_width
from .tokens import SIZE, SPACE
from .widgets import ScrolledText, Tooltip

_BULLET = re.compile(r"^(\s*)[-*+]\s+")
_HEADING = re.compile(r"^#{1,6}\s+")
_NOTES = re.compile(r"^#{1,6}\s+show notes\s*$", re.I)
NOTES_HEADING = "## Show notes"
STYLE_DELAY_MS = 120   # style the text this long after the last change


class SummaryEditor:
    """The editor's frame (toolbar and text box), shown over the reading box while editing."""

    def __init__(self, parent, fonts, on_done, on_cancel):
        self.job = None
        self.original = ""
        self.with_notes = False
        self.own_headings = 0   # Show notes headings in the summary itself, when it was opened
        self.images = {}   # the icons, kept or Tk drops them
        self.buttons = {}
        frame = self.frame = ttk.Frame(parent, style="Card.TFrame")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        bar = ttk.Frame(frame, style="CardBody.TFrame", padding=SPACE.xxs)
        bar.grid(row=0, column=0, sticky="ew", padx=1, pady=1)
        for name, command, tip in (
                ("bold", self.bold, f"Bold ({osc.accel('B')}): the selected words, or the word at the "
                                    "cursor. Again: plain."),
                ("italic", self.italic, f"Italic ({osc.accel('I')}): the selected words, or the word at the "
                                        "cursor. Again: plain."),
                (None, None, None),
                ("heading", self.heading, "Heading: the line becomes a heading. Again: plain."),
                ("bullets", self.bullets, "Bulleted list: the selected lines become bullets. Again: plain. In a "
                                          "bullet, Enter starts the next one; Tab and Shift+Tab move it in and out."),
                (None, None, None),
                ("undo", self.undo, f"Undo ({osc.accel('Z')})."),
                ("redo", self.redo, f"Redo ({osc.accel('Y')}).")):
            if not name:
                ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=SPACE.xs, pady=SPACE.xxs)
                continue
            button = self.buttons[name] = ttk.Button(bar, text=icons.LETTERS[name], command=command,
                                                     style="Tool.TButton", takefocus=False)
            button.pack(side="left", padx=(0, SPACE.xxs))
            Tooltip(button, tip)
        done = ttk.Button(bar, text="Done", command=on_done, style="Emphasis.TButton")
        cancel = ttk.Button(bar, text="Cancel", command=on_cancel)
        Tooltip(done, f"Keep your changes and go back to reading ({osc.accel('Return')}). Export Markdown "
                      "then saves them in the note and your library.")
        Tooltip(cancel, "Go back to reading, without your changes.")
        first, second = osc.dialog_button_order(done, cancel)
        second.pack(side="right")
        first.pack(side="right", padx=(0, SPACE.xs))

        box = self.box = ScrolledText(frame, wrap="word", font=fonts["text"], padx=SIZE.reading_pad,
                                      pady=SIZE.reading_pad, height=8, undo=True, maxundo=-1)
        box.grid(row=1, column=0, sticky="nsew")
        for tag, font in (("b", "bold"), ("i", "italic"), ("bi", "bold_italic"), ("h", "heading"),
                          ("hi", "heading_italic")):
            box.tag_configure(tag, font=fonts[font])

        def restyle(p):
            theme.style_text(box, p)
            box.configure(insertbackground=p.text)
            box.tag_configure("mark", foreground=p.text_muted)
            box.tag_configure("time", foreground=p.accent_text)
            box.tag_raise("sel")
            size = round(16 * theme.text_scale())
            for name, button in self.buttons.items():
                image = self.images[name] = icons.icon(name, size, p.text, p.accent_text)
                button.configure(image=image or "", compound="image" if image else "text")

        box._restyle = restyle
        restyle(theme.palette)
        box.bind("<Configure>", lambda e: fit_reading_width(box, fonts["text"], e.width), add="+")
        box.bind("<<Modified>>", self._modified)
        for key in ("b", "B"):
            box.bind(f"<{osc.MOD}-{key}>", lambda _e: (self.bold(), "break")[1])
        for key in ("i", "I"):
            box.bind(f"<{osc.MOD}-{key}>", lambda _e: (self.italic(), "break")[1])
        box.bind(f"<{osc.MOD}-Return>", lambda _e: (on_done(), "break")[1])
        box.bind("<Return>", self._enter)
        box.bind("<Tab>", lambda _e: self._indent(1))
        box.bind("<Shift-Tab>", lambda _e: self._indent(-1))

    # ----- the text -----
    def load(self, text, notes=None):
        """Show the summary, and under it the show notes (None: they aren't included)."""
        self.with_notes = notes is not None
        self.original = text.strip("\n")
        self.own_headings = sum(bool(_NOTES.match(line)) for line in self.original.split("\n"))
        box = self.box
        box.mark_unset("notes", "summary_end")
        first = None
        if notes:
            first = self.original.count("\n") + 3
            self.original += f"\n\n{NOTES_HEADING}\n{notes}"
        box.delete("1.0", "end")
        box.insert("1.0", self.original)
        if first:
            self._mark_notes(first)
        box.edit_reset()   # Undo never goes back past the summary as it was
        box.mark_set("insert", "1.0")
        box.see("1.0")
        self.restyle_text()
        box.focus_set()

    def text(self):
        return self.parts()[0]

    def parts(self):
        """(summary, show notes) as they are now. The show notes are what's under their heading, also
        if you renamed it (it's then their first line) or took only the heading out; '' if they
        were taken out, and None if they aren't included, so not edited."""
        lines = [line.rstrip() for line in self.box.get("1.0", "end-1c").split("\n")]
        notes = None
        if self.with_notes:
            start = self._notes_line(lines)
            start = len(lines) if start is None else start
            under = start + 1 if start < len(lines) and _NOTES.match(lines[start]) else start
            lines, notes = lines[:start], "\n".join(lines[under:]).strip("\n")
        return "\n".join(lines).strip("\n"), notes

    def _mark_notes(self, line):
        """Remember that the show notes start at this line (0.82), with two marks: at its start, and
        just before it. Text deleted across both puts them in the same place, so a new summary
        typed over everything isn't taken for show notes."""
        for name, place in (("notes", f"{line}.0"), ("summary_end", f"{line}.0 - 1 chars")):
            self.box.mark_set(name, place)
            self.box.mark_gravity(name, "left")

    def _notes_line(self, lines):
        """Which of the lines (from 0) the show notes start at, or None if there are none. The
        marked line, if it's their heading; else a heading that wasn't in the summary when it was
        opened (Undo put it back, or you typed it); else the marked line, whatever it says now."""
        box, marked = self.box, None
        if {"notes", "summary_end"} <= set(box.mark_names()) and box.compare("summary_end", "<", "notes"):
            line, column = box.index("notes").split(".")
            marked = int(line) - 1 if column == "0" else None
        headings = [n for n, line in enumerate(lines) if _NOTES.match(line)]
        if marked not in headings and len(headings) > self.own_headings:
            marked = headings[self.own_headings]
            self._mark_notes(marked + 1)
        return marked

    def changed(self):
        return self.box.get("1.0", "end-1c").strip("\n") != self.original

    def _modified(self, _event):
        if self.box.edit_modified():
            self.box.edit_modified(False)
            if self.job:
                self.box.after_cancel(self.job)
            self.job = self.box.after(STYLE_DELAY_MS, self.restyle_text)

    def restyle_text(self):
        """Headings and bold words look like it; the marks are gray and the times in color."""
        self.job = None
        box = self.box
        for tag in ("h", "b", "i", "bi", "hi", "mark", "time"):
            box.tag_remove(tag, "1.0", "end")
        lines = box.get("1.0", "end-1c").split("\n")
        if self.with_notes:
            self._notes_line(lines)   # marked again if Undo or typing moved the heading
        for n, line in enumerate(lines, 1):
            at = lambda i: f"{n}.0 + {i} chars"
            heading, bullet = _HEADING.match(line), _BULLET.match(line)
            if heading:
                box.tag_add("h", f"{n}.0", f"{n}.end")
            for mark in (heading, bullet):
                if mark:
                    box.tag_add("mark", f"{n}.0", at(mark.end()))
            for start, end, stars in emphasis(line):
                tag = {1: "i", 2: "b", 3: "bi"}[stars]
                if heading:
                    tag = "h" if stars == 2 else "hi"
                box.tag_add(tag, at(start), at(end))
                box.tag_add("mark", at(start), at(start + stars))
                box.tag_add("mark", at(end - stars), at(end))
            for m in TS_RE.finditer(line):
                box.tag_add("time", at(m.start()), at(m.end()))

    # ----- the toolbar -----
    def _one_step(self, change):
        """Run change() as one step for Undo."""
        box = self.box
        box.edit_separator()
        box.configure(autoseparators=False)
        try:
            change()
        finally:
            box.edit_separator()
            box.configure(autoseparators=True)
        box.focus_set()

    def _selected_lines(self):
        """The numbers of the lines selected (or the cursor's line)."""
        box = self.box
        first, last = ("sel.first", "sel.last") if box.tag_ranges("sel") else ("insert", "insert")
        start, end = int(box.index(first).split(".")[0]), int(box.index(last).split(".")[0])
        if end > start and box.index(last).endswith(".0"):
            end -= 1   # the selection stops before this line's first letter
        return range(start, end + 1)

    def _change_lines(self, change):
        """Give each selected line change(line) in place of its own text."""
        box, numbers = self.box, self._selected_lines()

        def run():
            for n in numbers:
                line = box.get(f"{n}.0", f"{n}.end")
                new = change(line)
                if new != line:
                    # only the start of the line changes, so the cursor and selection stay put
                    keep = 0
                    while keep < min(len(line), len(new)) and line[-1 - keep] == new[-1 - keep]:
                        keep += 1
                    box.delete(f"{n}.0", f"{n}.0 + {len(line) - keep} chars")
                    box.insert(f"{n}.0", new[:len(new) - keep])
        self._one_step(run)

    def heading(self):
        lines = [self.box.get(f"{n}.0", f"{n}.end") for n in self._selected_lines()]
        written = [line for line in lines if line.strip()]
        remove = bool(written) and all(_HEADING.match(line) for line in written)

        def change(line):
            if not line.strip():
                return "## " if len(lines) == 1 else line
            return _HEADING.sub("", line) if remove else "## " + _HEADING.sub("", _BULLET.sub("", line)).lstrip()
        self._change_lines(change)
        if len(lines) == 1 and not written:
            self.box.mark_set("insert", "insert lineend")

    def bullets(self):
        lines = [self.box.get(f"{n}.0", f"{n}.end") for n in self._selected_lines()]
        written = [line for line in lines if line.strip()]
        remove = bool(written) and all(_BULLET.match(line) for line in written)

        def change(line):
            if not line.strip():
                return "- " if len(lines) == 1 else line
            if remove:
                return _BULLET.sub("", line)
            return line if _BULLET.match(line) else "- " + _HEADING.sub("", line).lstrip()
        self._change_lines(change)
        if len(lines) == 1 and not written:
            self.box.mark_set("insert", "insert lineend")

    def bold(self):
        self._emphasize(2)

    def italic(self):
        self._emphasize(1)

    def _emphasize(self, kind):
        """Bold (kind 2, for its two stars) or italic (1) on or off: for the selection, line by
        line, or for the words at the cursor. The other of the two stays as it is."""
        box = self.box
        spans = []   # (line number, start, end), in characters of the line
        if box.tag_ranges("sel"):
            first, last = box.index("sel.first"), box.index("sel.last")
            top, bottom = int(first.split(".")[0]), int(last.split(".")[0])
            for n in range(top, bottom + 1):
                start = len(box.get(f"{n}.0", first)) if n == top else 0
                spans.append((n, start, len(box.get(f"{n}.0", last if n == bottom else f"{n}.end"))))
        else:
            n = int(box.index("insert").split(".")[0])
            line, column = box.get(f"{n}.0", f"{n}.end"), len(box.get(f"{n}.0", "insert"))
            inside = next(((start, end) for start, end, _s in emphasis(line) if start <= column <= end), None)
            if inside:   # anywhere in bold or italic words: all of them
                spans.append((n, *inside))
            else:
                left = re.search(r"[^\s*]*$", line[:column]).group()
                right = re.match(r"[^\s*]*", line[column:]).group()
                if not left + right:
                    around = min(len(re.search(r"\**$", line[:column]).group()),
                                 len(re.match(r"\**", line[column:]).group()))
                    if around in {1: (1, 3), 2: (2, 3)}[kind]:   # pressed again, nothing typed yet
                        self._one_step(lambda: box.delete(f"insert - {kind} chars", f"insert + {kind} chars"))
                        return
                    stars = "*" * kind
                    self._one_step(lambda: box.insert("insert", stars * 2))
                    box.mark_set("insert", f"insert - {kind} chars")
                    return
                spans.append((n, column - len(left), column + len(right)))
        parts = []   # (line number, start, end, the words without stars around them, stars around them)
        for n, start, end in spans:
            line = box.get(f"{n}.0", f"{n}.end")
            mark = _BULLET.match(line) or _HEADING.match(line)
            least = mark.end() if mark else 0
            start = max(start, least)   # never inside "- " or "## "
            while start < end and line[start].isspace():
                start += 1
            while end > start and line[end - 1].isspace():
                end -= 1
            if not line[start:end].strip("*"):
                continue
            stars = 0   # around the words: just inside the selection, then just outside it
            while stars < 3 and end - start > 2 and line[start] == line[end - 1] == "*":
                start, end, stars = start + 1, end - 1, stars + 1
            words = line[start:end]
            start, end = start - stars, end + stars
            while stars < 3 and start > least and end < len(line) and line[start - 1] == line[end] == "*":
                start, end, stars = start - 1, end + 1, stars + 1
            parts.append((n, start, end, words, stars))
        if not parts:
            return
        has = {1: (1, 3), 2: (2, 3)}[kind]
        remove = all(stars in has for *_rest, stars in parts)
        same = r"(?<!\*)\*(?!\*)" if kind == 1 else r"\*\*"

        def run():
            box.tag_remove("sel", "1.0", "end")
            for n, start, end, words, stars in parts:
                if remove:
                    stars -= kind
                elif stars not in has:
                    stars += kind
                new = "*" * stars + re.sub(same, "", words) + "*" * stars
                place = f"{n}.0 + {start} chars"
                box.delete(place, f"{place} + {end - start} chars")
                box.insert(place, new)
                box.tag_add("sel", place, f"{place} + {len(new)} chars")
            box.mark_set("insert", "sel.last")
        self._one_step(run)

    def undo(self):
        self._history("undo")

    def redo(self):
        self._history("redo")

    def _history(self, step):
        try:
            self.box.edit(step)
        except tk.TclError:
            pass   # nothing to undo or redo
        self.box.focus_set()

    # ----- keys in a list -----
    def _enter(self, _event):
        """Enter in a bullet starts the next one; in an empty bullet it ends the list."""
        box = self.box
        bullet = _BULLET.match(box.get("insert linestart", "insert"))
        if not bullet or box.tag_ranges("sel"):
            return None
        if not box.get("insert linestart", "insert lineend")[bullet.end():].strip():
            self._one_step(lambda: box.delete("insert linestart", "insert lineend"))
        else:
            self._one_step(lambda: box.insert("insert", "\n" + bullet.group()))
        box.see("insert")
        return "break"

    def _indent(self, step):
        """Tab and Shift+Tab move bullets in and out."""
        lines = [self.box.get(f"{n}.0", f"{n}.end") for n in self._selected_lines()]
        if not any(_BULLET.match(line) for line in lines):
            return "break" if step < 0 else None
        self._change_lines(lambda line: line if not _BULLET.match(line) else
                           "  " + line if step > 0 else re.sub(r"^ {1,2}", "", line))
        return "break"
