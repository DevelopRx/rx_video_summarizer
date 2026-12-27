"""Small window parts: tooltips, message and confirmation dialogs, a scrolled text box with a
themed scroll bar, the window icon and the clipboard. Colors come from theme.palette."""

import re
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from ..config import asset_path
from . import conventions as osc
from . import theme
from .tokens import SPACE

TEXT_SIZES = (8, 24, 11)     # smallest, largest, normal size (points) of the reading text


READING_CHARS = 120          # longest lines in a wide window, in characters


# Tk's own fonts, made one point larger by "Larger buttons and labels"
UI_FONT_NAMES = ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkTooltipFont",
                 "TkCaptionFont", "TkSmallCaptionFont", "TkIconFont", "TkFixedFont")


# Things in a message that you can click to copy: web links, indented command lines,
# and commands set off by two spaces ("run  ollama list  in PowerShell").
_COMMAND = (r"(?:\"[^\"\n]+\"|conda|pip|py|python[\w.]*|irm|winget|ollama|yt-dlp|setx?)"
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
            p = theme.palette
            tk.Label(tip, text=self.text, justify="left", background=p.surface_alt, foreground=p.text,
                     relief="flat", borderwidth=0, highlightthickness=1, highlightbackground=p.border_strong,
                     wraplength=380, padx=SPACE.xs, pady=SPACE.xxs,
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


class ScrolledText(tk.Text):
    """A Text box with a themed (ttk) scroll bar, which also follows dark mode, unlike Tk's
    own ScrolledText. Put it in a window with pack, grid or a Notebook, like any widget:
    those reach the frame around it."""

    def __init__(self, master=None, **options):
        self.frame = ttk.Frame(master)
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(0, weight=1)
        self.vbar = ttk.Scrollbar(self.frame, orient="vertical")
        super().__init__(self.frame, yscrollcommand=self.vbar.set, **options)
        self.grid(row=0, column=0, sticky="nsew")
        self.vbar.grid(row=0, column=1, sticky="ns")
        self.vbar.configure(command=self.yview)
        theme.style_text(self)
        own = set(vars(tk.Text))
        for name in (set(vars(tk.Pack)) | set(vars(tk.Grid)) | set(vars(tk.Place))) - own:
            if not name.startswith("_") and name not in ("config", "configure"):
                setattr(self, name, getattr(self.frame, name))

    def __str__(self):
        return str(self.frame)


class MessageDialog:
    """Like Tk's message boxes, but the text can be selected and copied, links and commands
    in it are in the link color (click one to copy it), and it follows light and dark mode."""

    ICONS = {"error": "::tk::icons::error", "warning": "::tk::icons::warning",
             "info": "::tk::icons::information"}

    def __init__(self, kind, title, message, parent=None):
        win = self.win = tk.Toplevel(parent)
        win.title(title)
        win.transient(parent)
        win.resizable(True, True)
        theme.window_opened(win)
        frame = ttk.Frame(win, padding=(SPACE.md, SPACE.md, SPACE.md, SPACE.sm))
        frame.pack(fill="both", expand=True)
        bottom = ttk.Frame(frame)
        bottom.pack(side="bottom", fill="x", pady=(SPACE.sm, 0))
        ok = ttk.Button(bottom, text="OK", command=self.close, default="active", style="Accent.TButton")
        ok.pack(side="right")
        copy_all = ttk.Button(bottom, text="Copy all", command=lambda: self.copy(message, "the message"))
        copy_all.pack(side="right", padx=(0, SPACE.xs))
        self.note = tk.StringVar()
        ttk.Label(bottom, textvariable=self.note, style="Muted.TLabel").pack(side="left")
        try:  # Tk's own error / warning / info picture
            tk.Label(frame, image=self.ICONS[kind], background=theme.palette.bg).pack(
                side="left", anchor="n", padx=(0, SPACE.sm))
        except (tk.TclError, KeyError):
            pass
        p = theme.palette
        text = self.text = tk.Text(frame, wrap="word", width=64, height=4, relief="flat",
                                   borderwidth=0, highlightthickness=0, background=p.bg, foreground=p.text,
                                   selectbackground=p.accent, selectforeground=p.on_accent,
                                   font=tkfont.nametofont("TkDefaultFont"), cursor="arrow")
        text._restyle = lambda pal: text.configure(background=pal.bg, foreground=pal.text) or \
            text.tag_configure("copy", foreground=pal.accent_text)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True)
        text.tag_configure("copy", foreground=p.accent_text, underline=True)
        text.tag_bind("copy", "<Enter>", lambda _e: text.configure(cursor="hand2"))
        text.tag_bind("copy", "<Leave>", lambda _e: text.configure(cursor="arrow"))
        text.tag_bind("copy", "<Button-1>", self.on_click)
        self.insert(message)
        text.configure(state="disabled")  # read-only, but you can still select and copy
        if text.tag_ranges("copy"):
            self.note.set("Click a link or command to copy it.")
        text.bind("<Control-c>", lambda _e: self.copy_selection())
        text.bind("<Control-a>", lambda _e: (text.tag_add("sel", "1.0", "end-1c"), "break")[1])
        win.bind("<Return>", lambda e: (copy_all if e.widget is copy_all else ok).invoke())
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


class ConfirmDialog:
    """A question with two or three buttons named for what they do ("Replace", "Delete",
    "Cancel"), never Yes and No, in the order of the system (dialog_button_order). Return
    presses the button with the focus, at first the default one; Esc cancels. .answer: the chosen value, or None for Cancel."""

    def __init__(self, title, message, action, parent, *, danger=False, default="cancel",
                 other=None, cancel="Cancel"):
        """action: the button for True; other: an optional (label, value) button, such as
        ("Don't save", False); default: "action" or "cancel", for Return."""
        self.answer = None
        win = self.win = tk.Toplevel(parent)
        win.title(title)
        win.transient(parent)
        win.resizable(False, False)
        theme.window_opened(win)
        frame = ttk.Frame(win, padding=SPACE.md)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=message, wraplength=440, justify="left").pack(anchor="w")
        row = ttk.Frame(frame)
        row.pack(anchor="e", pady=(SPACE.md, 0))
        act = ttk.Button(row, text=action, command=lambda: self.close(True),
                         style="Emphasis.TButton" if danger else "Accent.TButton")
        stop = ttk.Button(row, text=cancel, command=lambda: self.close(None))
        buttons = osc.dialog_button_order(act, stop)
        if other:
            label, value = other
            extra = ttk.Button(row, text=label, command=lambda: self.close(value))
            buttons.insert(buttons.index(stop), extra)   # Save, Don't save, Cancel (Windows) / Don't save, Cancel, Save
        for i, button in enumerate(buttons):
            button.grid(row=0, column=i, padx=(SPACE.xs if i else 0, 0))
        first = act if default == "action" else stop
        win.bind("<Return>", lambda e: (e.widget if e.widget in buttons else first).invoke())
        win.bind("<Escape>", lambda _e: self.close(None))
        win.protocol("WM_DELETE_WINDOW", lambda: self.close(None))
        win.update_idletasks()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - win.winfo_reqwidth()) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - win.winfo_reqheight()) // 3)
        win.geometry(f"+{x}+{y}")
        first.focus_set()
        previous = win.grab_current()
        try:
            win.grab_set()
        except tk.TclError:
            pass
        win.wait_window()
        try:
            if previous is not None and previous.winfo_exists():
                previous.grab_set()
        except tk.TclError:
            pass

    def close(self, value):
        self.answer = value
        try:
            self.win.grab_release()
        except tk.TclError:
            pass
        self.win.destroy()


def link_at(box, x, y):
    """The web address under the mouse in a Text box (the video's link, or one in the show
    notes), or ''."""
    index = box.index(f"@{x},{y}")
    tags = box.tag_names(index)
    name = next((t for t in tags if t.startswith("web_")), "link" if "link" in tags else None)
    place = box.tag_prevrange(name, f"{index} + 1 chars") if name else ()
    return box.get(*place).strip() if place else ""


def install_edit_menus(root):
    """Right-click on any text box or field: Cut, Copy, Paste and Select All, with the
    shortcuts shown the system's way. Cut and Paste are left out where nothing can be typed.
    On a link, Copy Link comes first (0.87)."""
    menu = tk.Menu(root, tearoff=0)

    def copy_link(link):
        root.clipboard_clear()
        root.clipboard_append(link)

    def show(event):
        widget = event.widget
        try:
            editable = str(widget.cget("state")) not in ("disabled", "readonly")
        except tk.TclError:
            editable = True
        menu.delete(0, "end")
        link = link_at(widget, event.x, event.y) if isinstance(widget, tk.Text) else ""
        if link:
            menu.add_command(label="Copy Link", command=lambda: copy_link(link))
            menu.add_separator()
        for label, virtual, key, needs_edit in (("Cut", "<<Cut>>", "X", True), ("Copy", "<<Copy>>", "C", False),
                                                ("Paste", "<<Paste>>", "V", True),
                                                ("Select All", "<<SelectAll>>", "A", False)):
            if editable or not needs_edit:
                menu.add_command(label=label, accelerator=osc.accel(key),
                                 command=lambda w=widget, v=virtual: w.event_generate(v))
        theme.style_menu(menu)
        widget.focus_set()
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    for class_name in ("Text", "TEntry", "TCombobox"):
        osc.bind_class_context_menu(root, class_name, show)


class _Dialogs:
    """showinfo / showwarning / showerror with copyable text (see MessageDialog), and confirm.
    Dialogs belong to the main window unless another parent is given; the window sets .parent."""

    parent = None

    def confirm(self, title, message, action, parent=None, **options):
        """True if the action button was chosen, None for Cancel (see ConfirmDialog)."""
        return ConfirmDialog(title, message, action, parent or self.parent, **options).answer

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
