"""Small window parts: tooltips, message boxes, the window icon and the clipboard."""

import re
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from ..config import asset_path

# --------------------------------------------------------------------------
# GUI
# --------------------------------------------------------------------------
LINK_COLOR = "#1a5fb4"


TEXT_SIZES = (8, 24, 11)     # smallest, largest, normal size (points) of the reading text


READING_CHARS = 120          # longest lines in a wide window, in characters


UI_FONT_NAMES = ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkTooltipFont",
                 "TkCaptionFont", "TkSmallCaptionFont", "TkIconFont", "TkFixedFont")


TAB_COLOR = "#d6dbe2"    # tabs you're not on


TAB_HOVER = "#e7ebf0"    # ... with the mouse over them


TAB_BORDER = "#a9b1bc"


# Things in a message that you can click to copy: web links, indented command lines,
# and commands set off by two spaces ("run  claude update  in PowerShell").
_COMMAND = (r"(?:\"[^\"\n]+\"|claude|conda|pip|py|python[\w.]*|irm|winget|ollama|yt-dlp|setx?)"
            r"(?=\s|$)")   # how a command starts: a program name, or a quoted path


_COPYABLE_RE = re.compile(
    r"https?://[^\s<>\"')\]]+[^\s<>\"')\].,;:]"                  # a link
    r"|(?m:^ {4,}(" + _COMMAND + r".*?)\s*$)"                      # an indented command line
    r"|(?<=\S {2})(" + _COMMAND + r"[^\n]*?)(?= {2}|\s*$)", re.M)  # a command between double spaces


class Tooltip:
    """A small note that appears when the mouse rests on a control."""

    def __init__(self, widget, text, delay=600):
        self.widget, self.text, self.delay = widget, text, delay
        self.tip = self.job = None
        widget.bind("<Enter>", self.schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def schedule(self, _event=None):
        self.cancel()
        self.job = self.widget.after(self.delay, self.show)

    def cancel(self):
        if self.job:
            try:
                self.widget.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None

    def show(self):
        self.job = None
        try:
            if self.tip or not self.widget.winfo_ismapped():
                return
            x, y = self.position()
            tip = self.tip = tk.Toplevel(self.widget)
            tip.wm_overrideredirect(True)
            tk.Label(tip, text=self.text, justify="left", background="#ffffe6", foreground="#222222",
                     relief="solid", borderwidth=1, wraplength=380, padx=6, pady=3,
                     font=tkfont.nametofont("TkTooltipFont")).pack()
            tip.update_idletasks()  # keep it on the screen
            x = min(x, tip.winfo_screenwidth() - tip.winfo_reqwidth() - 4)
            tip.wm_geometry(f"+{max(0, x)}+{y}")
        except tk.TclError:
            self.tip = None

    def position(self):
        """Where the note appears: just below the control."""
        return (self.widget.winfo_rootx() + 12,
                self.widget.winfo_rooty() + self.widget.winfo_height() + 4)

    def hide(self, _event=None):
        self.cancel()
        if self.tip is not None:
            try:
                self.tip.destroy()
            except tk.TclError:
                pass
            self.tip = None


class TagTooltip(Tooltip):
    """A Tooltip for a tagged part of a Text box, such as the thumbnail. It appears
    next to the mouse."""

    def __init__(self, box, tag, text, delay=600):
        self.widget, self.text, self.delay = box, text, delay
        self.tip = self.job = None
        box.tag_bind(tag, "<Enter>", self.schedule, add="+")
        box.tag_bind(tag, "<Leave>", self.hide, add="+")
        box.tag_bind(tag, "<ButtonPress>", self.hide, add="+")

    def position(self):
        return self.widget.winfo_pointerx() + 12, self.widget.winfo_pointery() + 20


MAX_MESSAGE_LINES = 22


class MessageDialog:
    """Like Tk's message boxes, but the text can be selected and copied, and links and
    commands in it are blue: click one to copy it."""

    ICONS = {"error": "::tk::icons::error", "warning": "::tk::icons::warning",
             "info": "::tk::icons::information"}

    def __init__(self, kind, title, message, parent=None):
        win = self.win = tk.Toplevel(parent)
        win.title(title)
        win.transient(parent)
        win.resizable(True, True)
        frame = ttk.Frame(win, padding=(14, 14, 14, 10))
        frame.pack(fill="both", expand=True)
        bottom = ttk.Frame(frame)
        bottom.pack(side="bottom", fill="x", pady=(10, 0))
        ok = ttk.Button(bottom, text="OK", command=self.close, default="active")
        ok.pack(side="right")
        ttk.Button(bottom, text="Copy All", command=lambda: self.copy(message, "the message")).pack(
            side="right", padx=(0, 6))
        self.note = tk.StringVar()
        ttk.Label(bottom, textvariable=self.note, foreground="#666666").pack(side="left")
        try:  # Tk's own error / warning / info picture
            tk.Label(frame, image=self.ICONS[kind]).pack(side="left", anchor="n", padx=(0, 12))
        except (tk.TclError, KeyError):
            pass
        background = ttk.Style(win).lookup("TFrame", "background") or win.cget("background")
        text = self.text = tk.Text(frame, wrap="word", width=64, height=4, relief="flat",
                                   borderwidth=0, highlightthickness=0, background=background,
                                   font=tkfont.nametofont("TkDefaultFont"), cursor="arrow")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True)
        text.tag_configure("copy", foreground=LINK_COLOR, underline=True)
        text.tag_bind("copy", "<Enter>", lambda _e: text.configure(cursor="hand2"))
        text.tag_bind("copy", "<Leave>", lambda _e: text.configure(cursor="arrow"))
        text.tag_bind("copy", "<Button-1>", self.on_click)
        self.insert(message)
        text.configure(state="disabled")  # read-only, but you can still select and copy
        if text.tag_ranges("copy"):
            self.note.set("Click a blue item to copy it.")
        text.bind("<Control-c>", lambda _e: self.copy_selection())
        text.bind("<Control-a>", lambda _e: (text.tag_add("sel", "1.0", "end-1c"), "break")[1])
        win.bind("<Return>", lambda _e: self.close())
        win.bind("<Escape>", lambda _e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        # fit the height to the text (up to 22 lines; it scrolls with the mouse wheel beyond that)
        win.update_idletasks()
        lines = text.count("1.0", "end", "displaylines") or (4,)
        lines = lines[0] if isinstance(lines, tuple) else lines
        text.configure(height=max(3, min(MAX_MESSAGE_LINES, lines)))
        if lines > MAX_MESSAGE_LINES:  # longer messages get a scroll bar
            scroll.pack(side="right", fill="y", before=text)
        win.update_idletasks()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - win.winfo_reqwidth()) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - win.winfo_reqheight()) // 3)
        win.geometry(f"+{x}+{y}")
        ok.focus_set()
        self.previous_grab = win.grab_current()  # e.g. the style editor, if it's open
        try:
            win.grab_set()
        except tk.TclError:
            pass
        win.wait_window()
        try:  # give the grab back, so a window that was modal stays modal
            if self.previous_grab is not None and self.previous_grab.winfo_exists():
                self.previous_grab.grab_set()
        except tk.TclError:
            pass

    def insert(self, message):
        pos = 0
        for m in _COPYABLE_RE.finditer(message):
            group = 1 if m.group(1) else 2 if m.group(2) else 0
            start, end = m.start(group), m.end(group)
            if start < pos:
                continue
            self.text.insert("end", message[pos:start])
            self.text.insert("end", message[start:end], "copy")
            pos = end
        self.text.insert("end", message[pos:])

    def on_click(self, event):
        index = self.text.index(f"@{event.x},{event.y}")
        rng = self.text.tag_prevrange("copy", index + "+1c")
        if rng:
            value = self.text.get(*rng)
            self.copy(value, value if len(value) < 60 else value[:57] + "...")

    def copy_selection(self):
        try:
            self.copy(self.text.get("sel.first", "sel.last"), "the selected text")
        except tk.TclError:
            pass
        return "break"

    def copy(self, value, what):
        self.win.clipboard_clear()
        self.win.clipboard_append(value)
        self.note.set(f"Copied {what}")

    def close(self):
        try:
            self.win.grab_release()
        except tk.TclError:
            pass
        self.win.destroy()


class _Dialogs:
    """showinfo / showwarning / showerror with copyable text (see MessageDialog). Message boxes
    belong to the main window unless another parent is given; the window sets .parent."""

    parent = None

    def showinfo(self, title, message, parent=None, **_options):
        MessageDialog("info", title, message, parent or self.parent)

    def showwarning(self, title, message, parent=None, **_options):
        MessageDialog("warning", title, message, parent or self.parent)

    def showerror(self, title, message, parent=None, **_options):
        MessageDialog("error", title, message, parent or self.parent)


dialogs = _Dialogs()


# Window icon. On Windows the .ico next to the script (or packed into the .exe) is used:
# it has several sizes, so it looks sharpest. Otherwise the PNGs in the assets folder.
ICON_FILE = "RxVideoSummarizer.ico"


ICON_PNG_SIZES = (48, 32, 16)   # assets/icon_48.png, icon_32.png, icon_16.png


def set_window_icon(root):
    """Use the app's icon for this window and every window opened from it."""
    icon_file = asset_path(ICON_FILE)
    if sys.platform.startswith("win") and icon_file:
        try:
            root.iconbitmap(default=str(icon_file))
            return
        except tk.TclError:
            pass
    images = []
    for size in ICON_PNG_SIZES:
        path = asset_path(f"icon_{size}.png")
        if path:
            try:
                images.append(tk.PhotoImage(file=str(path)))
            except tk.TclError:
                pass
    if images:
        root._icon_images = images   # keep references, or Tk drops the images
        try:
            root.iconphoto(True, *images)
        except tk.TclError:
            pass  # keep Tk's own icon rather than fail


FIND_LIMIT = 2000   # most matches highlighted by Find


def clipboard_sequence():
    """Windows' clipboard change counter (cheap: the clipboard isn't opened), or None on
    other systems, where the clipboard is simply checked less often."""
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        return ctypes.windll.user32.GetClipboardSequenceNumber()
    except Exception:
        return None


def clipboard_text_size():
    """How many characters of text the Windows clipboard holds (0 if no text), or None."""
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        if not user32.IsClipboardFormatAvailable(13):  # CF_UNICODETEXT
            return 0
        if not user32.OpenClipboard(None):
            return None
        try:
            user32.GetClipboardData.restype = ctypes.c_void_p
            kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
            kernel32.GlobalSize.restype = ctypes.c_size_t
            handle = user32.GetClipboardData(13)
            return kernel32.GlobalSize(handle) // 2 if handle else 0
        finally:
            user32.CloseClipboard()
    except Exception:
        return None
