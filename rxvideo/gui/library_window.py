"""The Library window (Ctrl+K), 0.71: every video you exported, to find, sort, filter and open.

Search finds words in the title, channel, summaries, answers, transcript and description,
best matches first, with the matching words shown under the list. Every word must be there,
and close together unless you choose otherwise (0.74); words in "quotes" are found exactly as
written (0.75). Filters narrow it down by channel,
site, style, length and dates; a click on a column heading sorts by it, and a double-click on
its right edge fits the column to its contents, as in a spreadsheet (0.74). Notes that
were moved or deleted since they were exported are marked, with Rescan to find them again
and Remove from Library to take the video out. Nothing here changes your notes.
"""
import os
import re
import sqlite3
import tkinter as tk
import webbrowser
from tkinter import font as tkfont
from tkinter import ttk

from .. import library
from . import conventions as osc
from . import theme
from .tokens import SPACE
from .widgets import Tooltip, dialogs

SEARCH_DELAY_MS = 250   # search this long after the last key

ALL_CHANNELS, ALL_SITES, ALL_STYLES, ANY_LENGTH = "All channels", "All sites", "All styles", "Any length"
LENGTHS = {   # label -> (from, to) in seconds
    ANY_LENGTH: (0, None),
    "Under 10 minutes": (0, 600),
    "10 to 30 minutes": (600, 1800),
    "30 to 60 minutes": (1800, 3600),
    "Over 1 hour": (3600, None),
}
MISSING_MARK = "⚠ "
WHERE = {   # label -> where library.search looks for the words
    "Words close together": "near",
    "Words in title or channel": "title",
    "Words anywhere": "anywhere",
}

# column id -> (heading, width at 100% display scaling, stretch, sort key)
COLUMNS = {
    "#0": ("Title", 380, True, lambda e: e.title.casefold()),
    "channel": ("Channel", 170, False, lambda e: e.channel.casefold()),
    "site": ("Site", 70, False, lambda e: e.site),
    "published": ("Published", 90, False, lambda e: e.published),
    "length": ("Length", 64, False, lambda e: e.duration),
    "styles": ("Styles", 150, False, lambda e: ", ".join(sorted(e.styles))),
    "summarized": ("Summarized", 100, False, lambda e: e.summarized),
    "exported": ("Exported", 90, False, lambda e: e.exported),
}


def length_text(seconds):
    if not seconds:
        return ""
    h, rest = divmod(int(seconds), 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def date_ok(value, low, high):
    """value ('2026-03-15') between low and high, each '', '2026', '2026-03' or '2026-03-15'.
    A video without a date is left out once a date is given."""
    if not low and not high:
        return True
    if not value:
        return False
    return (not low or value >= low) and (not high or value[:len(high)] <= high)


DATE_RE = re.compile(r"\d{4}(-\d{2}(-\d{2})?)?")


def missing_notes(entry):
    """[(style, path)] of the video's notes that aren't where the library says (moved or deleted)."""
    return [(st, p) for st, p in entry.paths.items() if not p or not os.path.isfile(p)]


class LibraryWindow:
    def __init__(self, app):
        self.app = app
        self.job = None
        self.entries = []    # every video in the library (library.Entry)
        self.missing = {}    # key -> [(style, path)] notes not found
        self.hits = None     # key -> (rank, snippet) for the search, or None without one
        self.shown = []      # the entries in the list, in order
        self.sort = None     # (column, descending), or None: best match first, else most recent
        self.read_error = ""     # why the library couldn't be read, shown until it can be
        self.search_error = ""   # why the search failed, shown until the next search
        win = self.win = tk.Toplevel(app.root)
        win.title("Library")
        win.transient(app.root)
        # sized from the text, as wide as it needs at 125%, 150%..., but never past the screen
        scale = theme.text_scale()
        sw, sh = int(win.winfo_screenwidth() * 0.94), int(win.winfo_screenheight() * 0.86)
        win.geometry(f"{min(int(1180 * scale), sw)}x{min(int(640 * scale), sh)}")
        win.minsize(min(int(760 * scale), sw), min(int(420 * scale), sh))
        win.bind("<Escape>", lambda _e: win.destroy())
        theme.window_opened(win)
        frame = ttk.Frame(win, padding=SPACE.md)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(3, weight=1)

        # search
        top = ttk.Frame(frame)
        top.grid(row=0, column=0, sticky="ew", pady=(0, SPACE.sm))
        ttk.Label(top, text="Search").pack(side="left")
        self.query = tk.StringVar()
        entry = self.entry = ttk.Entry(top, textvariable=self.query)
        entry.pack(side="left", fill="x", expand=True, padx=(SPACE.sm, SPACE.sm))
        Tooltip(entry, "Words in the title, channel, summaries, answers, transcript or description. "
                       "Every word must be there; the start of a word is enough (sol pan finds "
                       "solar panels). Put words in quotes to find exactly those, in that order: "
                       "\"solar panel\". Best matches first. The box on the right says how close "
                       "together the words must be.")
        self.count = tk.StringVar()
        ttk.Label(top, textvariable=self.count, style="Muted.TLabel").pack(side="right")
        self.where = tk.StringVar(value=next(iter(WHERE)))
        where_box = self._combo(top, self.where, 24, list(WHERE), self.run)
        Tooltip(where_box, "For a search of two or more words. Close together: within about a sentence "
                           "of each other, or in the title or channel. Anywhere: each word anywhere in "
                           "the video's text, so long transcripts match often.")

        # filters
        self.channel = tk.StringVar(value=ALL_CHANNELS)
        self.site = tk.StringVar(value=ALL_SITES)
        self.style = tk.StringVar(value=ALL_STYLES)
        self.length = tk.StringVar(value=ANY_LENGTH)
        self.pub_from, self.pub_to = tk.StringVar(), tk.StringVar()
        self.sum_from, self.sum_to = tk.StringVar(), tk.StringVar()
        self.only_missing = tk.BooleanVar(value=False)
        row1 = ttk.Frame(frame)
        row1.grid(row=1, column=0, sticky="ew", pady=(0, SPACE.xs))
        self.channel_box = self._combo(row1, self.channel, 26)
        self._combo(row1, self.site, 10, [ALL_SITES, "YouTube", "Rumble"])
        self.style_box = self._combo(row1, self.style, 18)
        self._combo(row1, self.length, 16, list(LENGTHS))
        missing_box = ttk.Checkbutton(row1, text="Missing notes only", variable=self.only_missing,
                                      command=self.show)
        missing_box.pack(side="left", padx=(SPACE.sm, 0))
        Tooltip(missing_box, "Videos whose note was moved, renamed or deleted since it was exported "
                             f"(marked {MISSING_MARK.strip()}).")
        row2 = ttk.Frame(frame)
        row2.grid(row=2, column=0, sticky="ew", pady=(0, SPACE.sm))
        for label, low, high, tip in (
                ("Published", self.pub_from, self.pub_to, "the day the video came out"),
                ("Summarized", self.sum_from, self.sum_to, "the day the newest summary was written")):
            ttk.Label(row2, text=label).pack(side="left", padx=(0 if label == "Published" else SPACE.md, SPACE.xs))
            for var, word in ((low, "from"), (high, "to")):
                if word == "to":
                    ttk.Label(row2, text="to").pack(side="left", padx=(0, SPACE.xs))
                box = ttk.Entry(row2, textvariable=var, width=11)
                box.pack(side="left", padx=(0, SPACE.xs))
                var.trace_add("write", lambda *_: self.schedule())
                Tooltip(box, f"Only videos {word} this date ({tip}): 2026, 2026-03 or 2026-03-15.")
        ttk.Button(row2, text="Clear filters", style="Subtle.TButton",
                   command=self.clear_filters).pack(side="left", padx=(SPACE.md, 0))

        # the list
        table = ttk.Frame(frame)
        table.grid(row=3, column=0, sticky="nsew")
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        tree = self.tree = ttk.Treeview(table, columns=[c for c in COLUMNS if c != "#0"], selectmode="browse")
        for col, (heading, width, stretch, _key) in COLUMNS.items():
            tree.heading(col, text=heading, anchor="w", command=lambda c=col: self.sort_by(c))
            tree.column(col, width=round(width * scale), stretch=stretch, minwidth=round(50 * scale))
        tree.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(table, orient="vertical", command=tree.yview)
        bar.grid(row=0, column=1, sticky="ns")
        across = ttk.Scrollbar(table, orient="horizontal", command=tree.xview)
        across.grid(row=1, column=0, sticky="ew")
        tree.configure(yscrollcommand=bar.set, xscrollcommand=across.set)

        self.detail = tk.StringVar()
        detail = ttk.Label(frame, textvariable=self.detail, style="Muted.TLabel", justify="left")
        detail.grid(row=4, column=0, sticky="ew", pady=(SPACE.sm, 0))
        detail.bind("<Configure>", lambda e: detail.configure(wraplength=max(50, e.width - 4)))

        # buttons
        buttons = ttk.Frame(frame)
        buttons.grid(row=5, column=0, sticky="ew", pady=(SPACE.sm, 0))
        rescan = ttk.Button(buttons, text="Rescan Folder", command=self.rescan)
        rescan.pack(side="left")
        Tooltip(rescan, "Read the output folder again: adds notes the library doesn't have and finds "
                        "notes that were moved or renamed. Nothing is taken out of the library, and "
                        "nothing in the folder is changed.")
        ttk.Button(buttons, text="Remove from Library...", command=self.remove).pack(side="left", padx=(SPACE.sm, 0))
        ttk.Button(buttons, text="Close", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="Open", style="Accent.TButton",
                   command=self.open_selected).pack(side="right", padx=(0, SPACE.sm))
        for text, command, tip in (("Watch Video", self.watch, "Open the video in your web browser."),
                                   ("Open Folder", self.open_folder, "Open the folder of the video's notes."),
                                   ("Open Note", self.open_note, "Open the note in the program your "
                                                                  "computer uses for Markdown files.")):
            button = ttk.Button(buttons, text=text, command=command)
            button.pack(side="right", padx=(0, SPACE.sm))
            Tooltip(button, tip)

        self.menu = tk.Menu(win, tearoff=0)
        for label, command in (("Open", self.open_selected), ("Open Note", self.open_note),
                               ("Open Folder", self.open_folder), ("Watch Video", self.watch),
                               (None, None), ("Remove from Library...", self.remove)):
            if label:
                self.menu.add_command(label=label, command=command)
            else:
                self.menu.add_separator()
        self.heading_menu = tk.Menu(win, tearoff=0)   # right-click on a heading
        self.heading_menu.add_command(label="Fit Column to Contents",
                                      command=lambda: self.fit_columns(self.heading_column))
        self.heading_menu.add_command(label="Fit All Columns", command=lambda: self.fit_columns(*COLUMNS))
        self.heading_column = "#0"

        self.query.trace_add("write", lambda *_: self.schedule())
        tree.bind("<<TreeviewSelect>>", lambda _e: self.show_detail())
        tree.bind("<Button-1>", self.on_press)
        tree.bind("<Double-1>", self.on_double_click)
        tree.bind("<Return>", lambda _e: self.open_selected())
        tree.bind("<Delete>", lambda _e: self.remove())
        osc.bind_context_menu(tree, self.popup)
        entry.bind("<Return>", lambda _e: self.open_found())
        entry.bind("<Down>", lambda _e: self.focus_results())
        self.refresh()
        entry.focus_set()

    def _combo(self, parent, var, width, values=(), command=None):
        box = ttk.Combobox(parent, textvariable=var, state="readonly", width=width, values=list(values))
        box.pack(side="left", padx=(0, SPACE.sm))
        box.bind("<<ComboboxSelected>>", lambda _e: (command or self.show)())
        return box

    # ----- the window as a whole -----
    def alive(self):
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    def raise_(self):
        self.win.deiconify()
        self.win.lift()
        self.entry.focus_set()

    def refresh(self):
        """Read the library again (after an export, a removal, a rescan) and show it."""
        self.read_error = ""
        try:
            self.entries = library.entries()
        except (sqlite3.Error, OSError) as e:
            self.entries = []
            self.read_error = f"The library couldn't be read: {e}"
        self.missing = {e.key: m for e in self.entries if (m := missing_notes(e))}
        channels = sorted({e.channel for e in self.entries if e.channel}, key=str.casefold)
        self.channel_box.configure(values=[ALL_CHANNELS] + channels)
        styles = sorted({st for e in self.entries for st in e.styles})
        self.style_box.configure(values=[ALL_STYLES] + styles)
        self.tree.tag_configure("missing", foreground=theme.palette.warning)
        self.run()

    def schedule(self):
        if self.job:
            self.win.after_cancel(self.job)
        self.job = self.win.after(SEARCH_DELAY_MS, self.run)

    def run(self):
        """Search (if there are words), then show."""
        self.job = None
        text = self.query.get()
        self.hits = None
        self.search_error = ""
        if re.search(r"\w", text):
            try:
                found = library.search(text, limit=None, where=WHERE[self.where.get()])
            except (sqlite3.Error, OSError) as e:
                self.search_error = f"The library couldn't be searched: {e}"
                found = []
            self.hits = {f.key: (i, f.snippet) for i, f in enumerate(found)}
        self.show()

    def filtered(self):
        chosen = lambda var, everything: None if var.get() == everything else var.get()
        channel, site, style = chosen(self.channel, ALL_CHANNELS), chosen(self.site, ALL_SITES), chosen(self.style, ALL_STYLES)
        low_len, high_len = LENGTHS.get(self.length.get(), (0, None))
        dates = []
        for var in (self.pub_from, self.pub_to, self.sum_from, self.sum_to):
            value = var.get().strip()
            dates.append(value if DATE_RE.fullmatch(value) else "")
        rows = []
        for e in self.entries:
            if self.hits is not None and e.key not in self.hits:
                continue
            if channel and e.channel != channel or site and e.site != site or style and style not in e.styles:
                continue
            if self.length.get() != ANY_LENGTH and (not e.duration or e.duration < low_len
                                                    or (high_len and e.duration >= high_len)):
                continue
            if not date_ok(e.published, dates[0], dates[1]) or not date_ok(e.summarized, dates[2], dates[3]):
                continue
            if self.only_missing.get() and e.key not in self.missing:
                continue
            rows.append(e)
        if self.sort:
            column, descending = self.sort
            rows.sort(key=COLUMNS[column][3], reverse=descending)
        elif self.hits is not None:
            rows.sort(key=lambda e: self.hits[e.key][0])   # best match first
        return rows   # else as read: most recently opened first

    def show(self):
        selected = self.selected()
        self.shown = self.filtered()
        tree = self.tree
        tree.delete(*tree.get_children())
        for i, e in enumerate(self.shown):
            mark = MISSING_MARK if e.key in self.missing else ""
            tree.insert("", "end", iid=str(i), text=mark + e.title, tags=("missing",) if mark else (),
                        values=(e.channel, e.site, e.published, length_text(e.duration), ", ".join(e.styles),
                                e.summarized, e.exported))
        for col, (heading, *_rest) in COLUMNS.items():
            arrow = (" ▼" if self.sort[1] else " ▲") if self.sort and self.sort[0] == col else ""
            tree.heading(col, text=heading + arrow)
        total, shown = len(self.entries), len(self.shown)
        self.count.set(f"{total} video{'s' if total != 1 else ''}" if shown == total
                       else f"{shown} of {total} videos")
        if self.shown:
            keys = [e.key for e in self.shown]
            index = keys.index(selected.key) if selected and selected.key in keys else 0
            tree.selection_set(str(index))
            tree.see(str(index))
        self.show_detail()

    def sort_by(self, column):
        """A click on a heading sorts by it; a second click reverses. Dates and lengths start
        with the newest and longest."""
        if self.sort and self.sort[0] == column:
            self.sort = (column, not self.sort[1])
        else:
            self.sort = (column, column in ("published", "length", "summarized", "exported"))
        self.show()

    def clear_filters(self):
        for var, value in ((self.channel, ALL_CHANNELS), (self.site, ALL_SITES), (self.style, ALL_STYLES),
                           (self.length, ANY_LENGTH), (self.pub_from, ""), (self.pub_to, ""),
                           (self.sum_from, ""), (self.sum_to, ""), (self.only_missing, False)):
            var.set(value)
        self.sort = None
        self.show()

    # ----- the width of the columns -----
    def free_widths(self):
        """From the first time you change a column's width, each column keeps its own, and the
        table scrolls sideways if they don't fit. Until then Title takes the room that's left;
        after, that would shrink Title whenever another column got wider."""
        if self.tree.column("#0", "stretch"):
            self.tree.column("#0", stretch=False)

    def on_press(self, event):
        if self.tree.identify_region(event.x, event.y) == "separator":
            self.free_widths()   # then Tk's own dragging starts

    def on_double_click(self, event):
        """A row: open it. The right edge of a heading: fit that column to its contents. A
        heading itself: nothing more here (Tk sorts again, as for any second click)."""
        region = self.tree.identify_region(event.x, event.y)
        if region == "separator":
            self.fit_columns(self.tree.identify_column(event.x))
            return "break"   # or Tk would start dragging the edge
        if region in ("tree", "cell"):
            self.open_selected()
        return None

    def fit_columns(self, *columns):
        """Make each column as wide as its heading and the longest text in the list, whichever
        is wider. A column is given by its name, or as Tk numbers it ("#0", "#1"...)."""
        self.free_widths()
        tree, style = self.tree, ttk.Style(self.win)
        names = list(COLUMNS)

        def font(name):
            return tkfont.nametofont(str(style.lookup(name, "font") or "TkDefaultFont"))

        text, head = font("Treeview"), font("Treeview.Heading")
        room = round(16 * theme.text_scale())   # the space around the text
        rows = tree.get_children()
        for column in columns:
            name = names[int(column[1:])] if column.startswith("#") else column
            # with room for the sort arrow, so that sorting later doesn't cut the heading off
            widest = head.measure(COLUMNS[name][0] + " ▼")
            for row in rows:
                value = tree.item(row, "text") if name == "#0" else tree.set(row, name)
                widest = max(widest, text.measure(value))
            indent = 0
            if name == "#0":   # the first column's text starts further in (Tk's room for a tree's arrows)
                indent = round(24 * theme.text_scale())
            tree.column(name, width=widest + room + indent)

    # ----- the selected video -----
    def selected(self):
        try:
            sel = self.tree.selection()
        except tk.TclError:
            return None
        return self.shown[int(sel[0])] if sel and int(sel[0]) < len(self.shown) else None

    def show_detail(self):
        """The line under the list: a message about the library first (it reads the notes
        folder, or couldn't be read or searched), else about the selected video."""
        notice = ("The notes folder is being read. The list updates when it's done."
                  if self.app.rebuilding else self.read_error or self.search_error)
        if notice:
            self.detail.set(notice)
            return
        e = self.selected()
        if not e:
            if not self.entries:
                self.detail.set("Your library is empty. Export a note, or click Rescan Folder.")
            elif (self.hits is not None and WHERE[self.where.get()] != "anywhere"
                  and len(library.search_terms(self.query.get())) > 1):
                self.detail.set("Nothing matches. Clear the filters, change the search, or choose "
                                "Words anywhere next to it.")
            else:
                self.detail.set("Nothing matches. Clear the filters or change the search.")
            return
        missing = self.missing.get(e.key)
        if missing:
            where = "; ".join(f"{st}: {p or 'no path kept'}" for st, p in missing)
            self.detail.set(f"Note not found ({where}). It was moved, renamed or deleted. Rescan Folder "
                            "finds a moved note; Remove from Library takes the video out.")
            return
        snippet = self.hits.get(e.key, (0, ""))[1] if self.hits else ""
        self.detail.set(snippet or next(iter(e.paths.values()), ""))

    def focus_results(self):
        self.tree.focus_set()
        if self.tree.selection():
            self.tree.focus(self.tree.selection()[0])

    def popup(self, event):
        if self.tree.identify_region(event.x, event.y) in ("heading", "separator"):
            self.heading_column = self.tree.identify_column(event.x)
            self.heading_menu.tk_popup(event.x_root, event.y_root)
            return
        row = self.tree.identify_row(event.y)
        if row:
            self.tree.selection_set(row)
            self.menu.tk_popup(event.x_root, event.y_root)

    def note_path(self, e):
        """The video's note: the style exported last, if it's still there."""
        for st in e.styles:
            path = e.paths.get(st)
            if path and os.path.isfile(path):
                return path
        return None

    def open_found(self):
        """Enter in the search box: if a search is still waiting, do it first, so what opens is a
        match and not the video selected before (0.89)."""
        if self.job:
            self.win.after_cancel(self.job)
            self.run()
        self.open_selected()

    def open_selected(self):
        e = self.selected()
        if not e:
            return
        if self.app.busy:
            self.detail.set("Wait for the summary being written to finish, or click Stop.")
            return
        self.win.destroy()
        self.app.open_recent(e.key)

    def open_note(self):
        e = self.selected()
        path = self.note_path(e) if e else None
        if e and not path:
            dialogs.showinfo("Note Not Found", "The note isn't where it was exported. Click Rescan "
                             "Folder to find it if it was moved.", parent=self.win)
        elif path:
            self._open(path)

    def open_folder(self):
        e = self.selected()
        path = self.note_path(e) if e else None
        if e and not path:
            dialogs.showinfo("Folder Not Found", "The note isn't where it was exported, so its folder "
                             "can't be opened. Click Rescan Folder to find it if it was moved.", parent=self.win)
        elif path:
            self._open(os.path.dirname(path))

    def _open(self, path):
        try:
            osc.open_file(path)
        except OSError as e:
            dialogs.showwarning("Couldn't Open It", f"{path}\n\n{e}", parent=self.win)

    def watch(self):
        e = self.selected()
        if e and e.url.startswith(("https://", "http://")):
            webbrowser.open(e.url)

    def remove(self):
        e = self.selected()
        if e and self.app.remove_from_library(e.key, parent=self.win):
            self.refresh()

    def rescan(self):
        if not self.app.rebuilding:
            self.app.rescan_library()
        self.show_detail()   # says the folder is being read, until it's done
