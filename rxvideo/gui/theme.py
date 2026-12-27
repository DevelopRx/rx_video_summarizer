"""The window's look, from the tokens (tokens.py): fonts, ttk styles and the classic Tk widgets
(text boxes, lists, menus) that ttk styles don't reach. apply() can be called again at any
time to switch between light and dark: it restyles every window that's open.

Style names used by the window:
    Accent.TButton      the one primary action (Summarize)
    TButton             every other button (secondary)
    Emphasis.TButton    a secondary button in bold, for the action that's likely next
    Subtle.TButton      a quiet button without a frame (Show settings, Open folder)
    Card.T*             widgets inside a card (the Settings panel): surface background
    Muted.TLabel        secondary text;  Status.T* the status bar
    Filled.TEntry       a box filled in by the program (Note name): gray until you click in it
"""
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from . import conventions as osc
from .tokens import SIZE, SPACE, TYPE_PT, Palette

palette = Palette(dark=False)   # the colors in use now (theme.palette.text, ...)
_fonts = {}   # named fonts made here; kept, because Tk deletes a named font with its Python object

# Tk's own named fonts that the window uses: set to the type ramp's body size
BODY_FONTS = ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkTooltipFont",
              "TkCaptionFont", "TkSmallCaptionFont", "TkIconFont")
# The program's own named fonts: (size above the body size, weight)
APP_FONTS = {"AppBold": (0, "bold"), "AppCaption": (TYPE_PT["caption"] - TYPE_PT["body"], "normal"),
             "AppSubtitle": (TYPE_PT["subtitle"] - TYPE_PT["body"], "bold"),
             "AppTitle": (TYPE_PT["title"] - TYPE_PT["body"], "bold"),
             "AppMenu": (2, "normal"),   # the Recent list
             "AppTab": (1, "normal"), "AppTabBold": (1, "bold")}
LINE_PX = 17   # a line of body text at 100% display scaling, in pixels (Segoe UI, 10 pt)


# ----- fonts -----
def setup_fonts(root):
    """The system's UI font at the type ramp's sizes. Call once, before building the window."""
    for name in BODY_FONTS:
        try:
            tkfont.nametofont(name).configure(size=TYPE_PT["body"])
        except tk.TclError:
            pass
    family = tkfont.nametofont("TkDefaultFont").actual("family")
    if _fonts.get("_root") is not root:   # fonts belong to one Tk: make them again for a new one
        _fonts.clear()
        _fonts["_root"] = root
    for name in APP_FONTS:
        if name not in _fonts:
            _fonts[name] = tkfont.Font(root, name=name, family=family, exists=name in tkfont.names(root))
    sync_fonts()


def sync_fonts():
    """Keep the program's fonts in step with Tk's body font (after Larger buttons and labels)."""
    body = tkfont.nametofont("TkDefaultFont").actual("size")
    for name, (extra, weight) in APP_FONTS.items():
        _fonts[name].configure(size=max(6, body + extra), weight=weight)


def text_scale():
    """How much taller the window's text is than at 100% display scaling (1.25 at 125%, more
    with Larger buttons and labels), for sizes given in pixels. Never less than 1."""
    return max(1.0, tkfont.nametofont("TkDefaultFont").metrics("linespace") / LINE_PX)


# ----- colors -----
def resolve(mode):
    """True for dark, from the Appearance setting: "light", "dark" or "system"."""
    if mode == "dark":
        return True
    if mode == "light":
        return False
    return osc.system_is_dark()


def apply(root, dark):
    """Style everything for light (dark=False) or dark mode, including the windows already open."""
    global palette
    palette = p = Palette(dark)
    _style_ttk(ttk.Style(root), p)
    _defaults_for_new_widgets(root, p)
    restyle_tree(root)


def _style_ttk(s, p):
    s.theme_use("clam")   # the built-in theme that can be restyled the most, on every system
    # check boxes, radio buttons and arrows sized from the text, so they grow with the display
    # scaling (125%, 150%...) and with Larger buttons and labels, as the text does
    unit = tkfont.nametofont("TkDefaultFont").metrics("linespace")
    s.configure(".", background=p.bg, foreground=p.text, bordercolor=p.border_strong,
                focuscolor=p.focus, lightcolor=p.surface, darkcolor=p.surface, troughcolor=p.surface_alt,
                selectbackground=p.accent, selectforeground=p.on_accent, fieldbackground=p.surface,
                insertcolor=p.text, arrowcolor=p.text, font="TkDefaultFont")
    s.map(".", foreground=[("disabled", p.disabled_text)])
    # frames and labels
    s.configure("TFrame", background=p.bg)
    s.configure("Card.TFrame", background=p.surface, bordercolor=p.border, relief="solid", borderwidth=1)
    s.configure("CardBody.TFrame", background=p.surface)
    s.configure("Status.TFrame", background=p.surface_alt, bordercolor=p.border, relief="solid", borderwidth=0)
    s.configure("Divider.TFrame", background=p.border)
    s.configure("TLabel", background=p.bg, foreground=p.text)
    s.configure("Muted.TLabel", background=p.bg, foreground=p.text_muted)
    s.configure("Card.TLabel", background=p.surface, foreground=p.text)
    s.configure("CardMuted.TLabel", background=p.surface, foreground=p.text_muted)
    s.configure("Subtitle.TLabel", background=p.surface, foreground=p.text, font="AppSubtitle")
    s.configure("CardHeading.TLabel", background=p.surface, foreground=p.text, font="AppBold")
    s.configure("Status.TLabel", background=p.surface_alt, foreground=p.text_muted, font="TkDefaultFont")
    s.configure("Empty.TLabel", background=p.surface, foreground=p.text_muted)
    s.configure("EmptyTitle.TLabel", background=p.surface, foreground=p.text, font="AppSubtitle")
    s.configure("Empty.TFrame", background=p.surface)
    # buttons: secondary, primary (accent), emphasized, subtle
    pad = (SPACE.sm, SPACE.xxs + 1)
    s.configure("TButton", padding=pad, background=p.surface, foreground=p.text, bordercolor=p.border_strong,
                lightcolor=p.surface, darkcolor=p.surface, focusthickness=1, focuscolor=p.focus, anchor="center",
                width=-6)   # (clam makes every button at least 11 characters wide)
    s.map("TButton", background=[("disabled", p.bg), ("pressed", p.border), ("active", p.surface_alt)],
          lightcolor=[("disabled", p.bg), ("pressed", p.border), ("active", p.surface_alt)],
          darkcolor=[("disabled", p.bg), ("pressed", p.border), ("active", p.surface_alt)],
          bordercolor=[("focus", p.focus), ("disabled", p.border)],
          foreground=[("disabled", p.disabled_text)])
    s.configure("Emphasis.TButton", font="AppBold")
    s.configure("Tool.TButton", padding=SPACE.xxs + 2, width=0, relief="flat", background=p.surface,
                bordercolor=p.surface, lightcolor=p.surface, darkcolor=p.surface, font="AppBold")
    s.map("Tool.TButton", bordercolor=[("active", p.border)])
    s.configure("Accent.TButton", padding=pad, background=p.accent, foreground=p.on_accent,
                bordercolor=p.accent, lightcolor=p.accent, darkcolor=p.accent, font="AppBold",
                focuscolor=p.on_accent)
    s.map("Accent.TButton",
          background=[("disabled", p.surface_alt), ("pressed", p.accent_hover), ("active", p.accent_hover)],
          lightcolor=[("disabled", p.surface_alt), ("pressed", p.accent_hover), ("active", p.accent_hover)],
          darkcolor=[("disabled", p.surface_alt), ("pressed", p.accent_hover), ("active", p.accent_hover)],
          bordercolor=[("focus", p.focus), ("disabled", p.border)],
          foreground=[("disabled", p.disabled_text)])
    for name, back in (("Subtle.TButton", p.bg), ("CardSubtle.TButton", p.surface)):
        s.configure(name, padding=pad, background=back, foreground=p.accent_text, bordercolor=back,
                    lightcolor=back, darkcolor=back, relief="flat")
        s.map(name, background=[("pressed", p.border), ("active", p.surface_alt)],
              lightcolor=[("active", p.surface_alt)], darkcolor=[("active", p.surface_alt)],
              bordercolor=[("focus", p.focus), ("active", p.surface_alt)],
              foreground=[("disabled", p.disabled_text)])
    s.configure("TMenubutton", padding=pad, background=p.surface, foreground=p.text, bordercolor=p.border_strong,
                lightcolor=p.surface, darkcolor=p.surface, arrowcolor=p.text)
    s.map("TMenubutton", background=[("disabled", p.bg), ("active", p.surface_alt)],
          bordercolor=[("focus", p.focus)], arrowcolor=[("disabled", p.disabled_text)])
    # inputs
    field = dict(fieldbackground=p.surface, foreground=p.text, bordercolor=p.border_strong,
                 lightcolor=p.surface, darkcolor=p.surface, insertcolor=p.text, padding=SPACE.xxs + 1)
    s.configure("TEntry", **field)
    s.map("TEntry", bordercolor=[("focus", p.focus)], lightcolor=[("focus", p.focus)],
          fieldbackground=[("disabled", p.surface_alt), ("readonly", p.surface_alt)],
          foreground=[("disabled", p.disabled_text)])
    s.configure("Filled.TEntry", **dict(field, fieldbackground=p.surface_alt, lightcolor=p.surface_alt))
    s.map("Filled.TEntry", bordercolor=[("focus", p.focus)], lightcolor=[("focus", p.focus)],
          fieldbackground=[("focus", p.surface)])
    s.configure("TCombobox", **dict(field, background=p.surface, arrowcolor=p.text, arrowsize=round(unit * 0.85)))
    s.map("TCombobox", bordercolor=[("focus", p.focus)], lightcolor=[("focus", p.focus)],
          fieldbackground=[("readonly", p.surface), ("disabled", p.surface_alt)],
          background=[("active", p.surface_alt), ("pressed", p.surface_alt)],
          selectbackground=[("readonly", p.surface)], selectforeground=[("readonly", p.text)],
          foreground=[("disabled", p.disabled_text)], arrowcolor=[("disabled", p.disabled_text)])
    for prefix, back in (("", p.bg), ("Card.", p.surface)):
        for kind in ("TCheckbutton", "TRadiobutton"):
            s.configure(prefix + kind, background=back, foreground=p.text, indicatorbackground=p.surface,
                        indicatorforeground=p.accent, upperbordercolor=p.border_strong,
                        lowerbordercolor=p.border_strong, focuscolor=p.focus, indicatormargin=(0, 0, SPACE.xs, 0),
                        indicatorsize=round(unit * 0.7))
            s.map(prefix + kind, background=[("active", back)],
                  indicatorbackground=[("pressed", p.surface_alt), ("selected", p.surface)],
                  upperbordercolor=[("focus", p.focus)], lowerbordercolor=[("focus", p.focus)],
                  foreground=[("disabled", p.disabled_text)])
    # tabs: the one you're on in the surface color (the brightest in light and dark), bold, with
    # full-strength text; the others on the window background, in muted text
    s.configure("App.TNotebook", background=p.bg, bordercolor=p.border, tabmargins=(0, SPACE.xxs, 0, 0),
                lightcolor=p.surface, darkcolor=p.surface)
    s.configure("App.TNotebook.Tab", padding=(SPACE.md + 2, SPACE.xxs + 2), font="AppTab",
                background=p.bg, lightcolor=p.bg, darkcolor=p.border,
                bordercolor=p.border, foreground=p.text_muted)
    s.map("App.TNotebook.Tab",
          background=[("selected", p.surface), ("active", p.surface_alt)],
          lightcolor=[("selected", p.surface), ("active", p.surface_alt)],
          darkcolor=[("selected", p.accent)], bordercolor=[("selected", p.accent)],
          foreground=[("selected", p.text), ("active", p.text)], font=[("selected", "AppTabBold")],
          expand=[("selected", (1, 2, 1, 0))])
    # scroll bars, progress, separators
    for bar in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
        s.configure(bar, background=p.surface_alt, troughcolor=p.surface, bordercolor=p.surface,
                    lightcolor=p.surface_alt, darkcolor=p.surface_alt, arrowcolor=p.text_muted, gripcount=0,
                    arrowsize=round(unit * 0.85))
        s.map(bar, background=[("active", p.border), ("pressed", p.border_strong)],
              lightcolor=[("active", p.border)], darkcolor=[("active", p.border)])
    # the Library's table: Tk's rows are 20 px whatever the text size, which cut the text off at 125%
    s.configure("Treeview", rowheight=unit + 5)
    s.configure("TProgressbar", background=p.accent, troughcolor=p.surface, bordercolor=p.border,
                lightcolor=p.accent, darkcolor=p.accent, thickness=6)
    s.configure("TSeparator", background=p.border)


def _defaults_for_new_widgets(root, p):
    """Colors for classic Tk widgets created from now on (dialogs, menus, the lists of drop-down boxes)."""
    for pattern, values in (
            ("*Text", dict(background=p.surface, foreground=p.text, insertBackground=p.text,
                           selectBackground=p.accent, selectForeground=p.on_accent,
                           inactiveSelectBackground=p.border)),
            ("*Listbox", dict(background=p.surface, foreground=p.text, selectBackground=p.accent,
                              selectForeground=p.on_accent, disabledForeground=p.disabled_text)),
            ("*Menu", dict(background=p.surface, foreground=p.text, activeBackground=p.accent,
                           activeForeground=p.on_accent, selectColor=p.text,
                           disabledForeground=p.disabled_text)),
            ("*TCombobox*Listbox", dict(background=p.surface, foreground=p.text, selectBackground=p.accent,
                                        selectForeground=p.on_accent)),
            ("*Toplevel", dict(background=p.bg))):
        for option, value in values.items():
            root.option_add(f"{pattern}.{option}", value)


def style_text(widget, p=None):
    """A classic Text or Listbox in the current colors, with a 1 px border that turns into
    the focus color when it has the keyboard."""
    p = p or palette
    options = dict(background=p.surface, foreground=p.text, selectbackground=p.accent,
                   selectforeground=p.on_accent, highlightthickness=SIZE.border,
                   highlightbackground=p.border, highlightcolor=p.focus, relief="flat", borderwidth=0)
    if widget.winfo_class() == "Text":
        options.update(insertbackground=p.text, inactiveselectbackground=p.border)
    else:
        options.update(disabledforeground=p.disabled_text, activestyle="none")
    widget.configure(**options)


def style_menu(menu, p=None):
    p = p or palette
    menu.configure(background=p.surface, foreground=p.text, activebackground=p.accent,
                   activeforeground=p.on_accent, selectcolor=p.text, disabledforeground=p.disabled_text,
                   relief="solid", borderwidth=1, activeborderwidth=0)   # a 1 px edge, so it stands out


def restyle_tree(widget):
    """Restyle an open window and everything in it: classic Tk widgets get the current colors,
    widgets with a _restyle(palette) function (the reading boxes) run it, and on Windows the
    title bar matches."""
    try:
        kind = widget.winfo_class()
    except tk.TclError:
        return
    try:
        restyle = getattr(widget, "_restyle", None)
        if restyle is not None:
            restyle(palette)
        elif kind in ("Text", "Listbox"):
            style_text(widget)
        elif kind == "Menu":
            style_menu(widget)
        elif kind in ("Tk", "Toplevel"):
            widget.configure(background=palette.bg)
            osc.set_title_bar_dark(widget, palette.dark)
        elif kind == "TCombobox":
            _style_popdown(widget)
    except tk.TclError:
        pass
    for child in widget.winfo_children():
        restyle_tree(child)


def _style_popdown(combobox):
    """A drop-down box's list was made with the colors of its time: give it the current ones."""
    popdown = combobox.tk.eval(f"ttk::combobox::PopdownWindow {combobox}")
    combobox.tk.call(f"{popdown}.f.l", "configure", "-background", palette.surface, "-foreground", palette.text,
                     "-selectbackground", palette.accent, "-selectforeground", palette.on_accent)


def window_opened(window):
    """Call for each new Toplevel: its title bar follows light and dark mode on Windows."""
    window.configure(background=palette.bg)
    osc.set_title_bar_dark(window, palette.dark)
