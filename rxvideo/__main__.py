"""Starts the program: python -m rxvideo, or the rx_video_summarizer.py launcher.

    --doctor   check Python, yt-dlp, the JavaScript runtime, curl_cffi, Pillow, fpdf2 and
               Claude Code, and print what to fix. The .exe prints into the command prompt it
               was started from; started any other way, it shows the report in a window.

Only one window opens per app_data folder: starting the program again brings it to the front."""
import logging
import sys
import threading
import traceback

from . import compat
from .config import setup_logging
from .messages import ALREADY_OPEN, js_runtime_help
from .single_instance import SingleInstance, bring_to_front

log = logging.getLogger(__name__)


def _log_uncaught(exc, value, tb):
    """An error nothing else caught (for example while the window is being built): keep it
    in the log file, which the .exe has no console to show it in."""
    if not issubclass(exc, (KeyboardInterrupt, SystemExit)):
        log.critical("The program stopped because of an error", exc_info=(exc, value, tb))
    sys.__excepthook__(exc, value, tb)


def _console_for_doctor():
    """The .exe is a windowed program, so it has no console and print() would go nowhere.
    On Windows, print into the command prompt it was started from instead, if there is one."""
    if sys.stdout is not None or not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        if ctypes.windll.kernel32.AttachConsole(-1):   # ATTACH_PARENT_PROCESS
            sys.stdout = sys.stderr = open("CONOUT$", "w")
            print()   # the prompt doesn't wait for a windowed program: start on a new line
    except Exception:
        pass


def _doctor(argv):
    _console_for_doctor()
    if sys.stdout is not None:
        return compat.print_doctor_report()
    text, code = compat.doctor_report()   # nowhere to print: show it in a window
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        (messagebox.showerror if code else messagebox.showinfo)("Check Setup", text, parent=root)
        root.destroy()
    except Exception:
        pass
    return code


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--doctor" in argv:
        raise SystemExit(_doctor(argv))
    setup_logging()
    sys.excepthook = _log_uncaught
    try:
        import tkinter as tk
    except ImportError:
        raise SystemExit(
            f"Tkinter (needed for the window) is missing from this Python: {sys.executable}\n"
            "Windows: run the Python installer again, choose Modify, and tick 'tcl/tk and IDLE'.\n"
            "Linux: sudo apt install python3-tk") from None
    if sys.platform.startswith("win"):
        import ctypes
        try:  # sharper text on high-DPI Windows screens
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        try:  # show this app's icon on the Windows taskbar instead of Python's
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DevelopRx.RxVideoSummarizer")
        except Exception:
            pass
    from .gui.app import App
    from .gui.widgets import dialogs

    instance = SingleInstance()
    if not instance.acquire():   # a window is already open: bring it forward instead
        log.info("Already open: asking that window to come to the front")
        if not instance.ask_to_show():
            from tkinter import messagebox  # a plain message box: there's no main window here
            root = tk.Tk()
            root.withdraw()
            messagebox.showinfo("Already Open", ALREADY_OPEN, parent=root)
            root.destroy()
        return
    instance.listen()
    root = tk.Tk()
    instance.watch(root, lambda: bring_to_front(root))

    def report_tk_error(exc, value, tb):  # an error in a window callback: keep a trace of it
        log.error("Error in a window callback", exc_info=(exc, value, tb))
        traceback.print_exception(exc, value, tb)

    root.report_callback_exception = report_tk_error
    App(root)
    problem = compat.setup_problem()
    if problem:  # warn right away instead of after the first click
        root.after(400, lambda: dialogs.showwarning("Setup Problem", str(problem)))
    else:  # is there a JavaScript runtime for YouTube? (runs programs, so not on the window's time)
        found = []

        def probe():
            try:
                found.append(compat.js_runtime_problem())
            except Exception:
                log.warning("Couldn't check for a JavaScript runtime", exc_info=True)
                found.append(None)

        threading.Thread(target=probe, daemon=True).start()

        def report():
            if not found:
                root.after(300, report)
            elif found[0]:
                dialogs.showwarning("Setup Problem", js_runtime_help(found[0]))
        root.after(800, report)
    try:
        root.mainloop()
    finally:
        instance.release()


if __name__ == "__main__":
    main()
