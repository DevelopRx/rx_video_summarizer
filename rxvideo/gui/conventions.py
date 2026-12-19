"""Behavior that differs by operating system, in one place: shortcut keys and how menus
show them, where Settings and Quit go, the order of dialog buttons, right-click, the mouse
wheel, whether the system is set to dark mode, and the window's title bar color.
The rest of the window never checks the operating system itself.

(Named conventions.py, not platform.py, so it doesn't hide Python's own platform module.)
"""
import os
import re
import subprocess
import sys
from pathlib import Path

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform.startswith("win")
IS_LINUX = not (IS_MAC or IS_WIN)

MOD = "Command" if IS_MAC else "Control"   # Tk's name for the shortcut key
MOD_LABEL = "Cmd" if IS_MAC else "Ctrl"    # how menus and tooltips show it
# Windows and macOS call it Settings; Linux desktops usually call it Preferences
SETTINGS_LABEL = "Preferences" if IS_LINUX else "Settings"
QUIT_LABEL = "Exit" if IS_WIN else "Quit"
_NO_WINDOW = 0x08000000 if IS_WIN else 0   # no console window flashes up


def accel(key, shift=False):
    """A shortcut as menus show it: accel("S") -> "Ctrl+S" (Windows, Linux) or "Cmd+S" (macOS)."""
    names = {"comma": ",", "plus": "+", "minus": "-", "Return": "Enter", "Escape": "Esc"}
    shown = names.get(key, key.upper() if len(key) == 1 else key)
    return f"{MOD_LABEL}+{'Shift+' if shift else ''}{shown}"


TEXT_CLASSES = ("Text", "Entry", "TEntry")   # the boxes you type in


def bind_shortcut(widget, key, callback, shift=False):
    """MOD+key (Ctrl on Windows and Linux, Cmd on macOS) in widget's window, in both letter
    cases (Tk tells them apart: with Caps Lock on, Ctrl+S arrives as Control-S).

    0.73: a shortcut pressed in another window (the Style editor, the Library, a message) is
    left to that window, so Ctrl+S there never exports a note. And where a text box already
    does something with the same keys (Tk's Ctrl+K deletes to the end of the line), the box no
    longer does: Ctrl+K opens the Library and leaves the text as it is."""
    prefix = f"{MOD}-Shift-" if shift else f"{MOD}-"
    keys = {key.lower(), key.upper()} if len(key) == 1 else {key}
    window = str(widget.winfo_toplevel())

    def run(event):
        try:
            if str(event.widget.winfo_toplevel()) != window:
                return None
        except Exception:   # a widget being destroyed, or one Tk names only by its path
            return None
        callback()
        return "break"

    for k in keys:
        widget.bind_all(f"<{prefix}{k}>", run)
        for cls in TEXT_CLASSES:
            own = f"<{prefix}Key-{k}>"
            if widget.bind_class(cls, own):
                widget.unbind_class(cls, own)


def bind_window_shortcut(window, key, callback):
    """MOD+key in one window only (the Style editor's Ctrl+S: Save), in both letter cases."""
    for k in ({key.lower(), key.upper()} if len(key) == 1 else {key}):
        window.bind(f"<{MOD}-{k}>", lambda _e: (callback(), "break")[1])


def bind_context_menu(widget, callback):
    """Right-click: Button-3 on Windows and Linux; Button-2 and Ctrl-click on macOS."""
    for event in (("<Button-2>", "<Control-Button-1>") if IS_MAC else ("<Button-3>",)):
        widget.bind(event, callback, add="+")


def bind_class_context_menu(root, class_name, callback):
    """Right-click on every widget of a class (such as "Text" or "TEntry"), as bind_context_menu."""
    for event in (("<Button-2>", "<Control-Button-1>") if IS_MAC else ("<Button-3>",)):
        root.bind_class(class_name, event, callback, add="+")


def bind_zoom_wheel(widget, on_step):
    """MOD + mouse wheel: on_step(+1) for bigger, on_step(-1) for smaller, on every system
    (Linux with Tk 8.6 sends Button-4 and Button-5 instead of MouseWheel)."""
    widget.bind(f"<{MOD}-MouseWheel>", lambda e: (on_step(1 if e.delta > 0 else -1), "break")[1])
    if IS_LINUX:
        widget.bind(f"<{MOD}-Button-4>", lambda _e: (on_step(1), "break")[1])
        widget.bind(f"<{MOD}-Button-5>", lambda _e: (on_step(-1), "break")[1])


def dialog_button_order(action, cancel):
    """Left-to-right order of a right-aligned row of dialog buttons: the action first on
    Windows; Cancel first, the action rightmost, on macOS and Linux (GNOME)."""
    return [action, cancel] if IS_WIN else [cancel, action]


def install_mac_app_menu(root, menubar, on_about, on_settings, on_quit):
    """macOS: About, Settings (Cmd+,) and Quit (Cmd+Q) in the menu named after the app,
    where Mac users look for them. Does nothing on other systems."""
    if not IS_MAC:
        return
    import tkinter as tk
    app_menu = tk.Menu(menubar, name="apple")
    app_menu.add_command(label="About Rx Video Summarizer", command=on_about)
    app_menu.add_separator()
    menubar.add_cascade(menu=app_menu)
    root.createcommand("tk::mac::ShowPreferences", on_settings)
    root.createcommand("tk::mac::Quit", on_quit)


def make_dpi_aware():
    """Windows: sharp text on scaled screens (125%, 150%...). Call before creating the window."""
    if IS_WIN:
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass


def open_file(path):
    """Open a file or folder with the program the system uses for it."""
    path = str(path)
    if IS_WIN:
        os.startfile(path)
    elif IS_MAC:
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


# ----- light and dark -----
def system_is_dark():
    """True if the system is set to dark mode, False if light (or if it can't be told).
    Windows: the "app mode" in Settings > Personalization > Colors. macOS: Appearance.
    Linux: GNOME's color scheme or a dark GTK theme, or KDE's color scheme."""
    try:
        if IS_WIN:
            return _windows_dark()
        if IS_MAC:
            return _mac_dark()
        return _linux_dark()
    except Exception:
        return False


def _windows_dark():
    import winreg
    key = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
        value, _kind = winreg.QueryValueEx(k, "AppsUseLightTheme")
    return value == 0


def _mac_dark():
    done = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"], capture_output=True,
                          text=True, timeout=3, check=False)
    return "dark" in done.stdout.lower()


def _linux_dark():
    if "dark" in os.environ.get("GTK_THEME", "").lower():
        return True
    for key in ("color-scheme", "gtk-theme"):
        try:
            done = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", key],
                                  capture_output=True, text=True, timeout=3, check=False)
        except (OSError, subprocess.TimeoutExpired):
            break   # no gsettings: not GNOME
        value = done.stdout.strip().strip("'").lower()
        if done.returncode == 0 and value:
            if "dark" in value:
                return True
            if key == "color-scheme" and value == "prefer-light":
                return False
    kde = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kdeglobals"
    try:
        found = re.search(r"^ColorScheme\s*=\s*(.+)$", kde.read_text(encoding="utf-8", errors="replace"), re.M)
        return bool(found and "dark" in found.group(1).lower())
    except OSError:
        return False


def set_title_bar_dark(window, dark):
    """Windows 10 and 11: a dark title bar for a dark window (otherwise it stays white).
    macOS and Linux draw the title bar to match the system themselves."""
    if not IS_WIN:
        return
    try:
        import ctypes
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        value = ctypes.c_int(1 if dark else 0)
        for attribute in (20, 19):   # DWMWA_USE_IMMERSIVE_DARK_MODE (Windows 11 / older Windows 10)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value),
                                                          ctypes.sizeof(value)) == 0:
                break
        # redraw the frame now, not only the next time the window is activated
        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0027)   # FRAMECHANGED|NOMOVE|NOSIZE|NOZORDER
    except Exception:
        pass
