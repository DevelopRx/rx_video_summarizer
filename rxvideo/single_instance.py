"""One window per app_data folder. Two windows would share settings.json and the Recent list,
and the one that saved last would undo the other's changes (a new custom style, say).

The first window holds a lock on app_data/app.lock for as long as it runs. The operating
system lets go of it when the program ends, even after a crash, so a stale lock can't keep
the program from starting. The first window also listens on this computer only (127.0.0.1,
never the network) for a short "show" message: starting the program again sends it, and the
open window comes to the front. Copies of the program in other folders have their own
app_data, and so their own window.
"""
import contextlib
import os
import queue
import socket
import sys
import threading

from .config import DATA_FOLDER, log

LOCK_FILE = DATA_FOLDER / "app.lock"
PORT_FILE = DATA_FOLDER / "app.port"   # where the open window listens, and its process ID
MESSAGE, REPLY = b"show rx-video-summarizer\n", b"ok\n"
POLL_MS = 300   # how often the window checks for a "show" message


class SingleInstance:
    """lock = SingleInstance(); if not lock.acquire(): lock.ask_to_show() and stop."""

    def __init__(self, lock_file=LOCK_FILE, port_file=PORT_FILE):
        self.lock_file, self.port_file = lock_file, port_file
        self.handle = None   # the open lock file, kept open while the program runs
        self.server = None
        self.requests = queue.Queue()

    # ----- the lock -----
    def acquire(self):
        """True if this is the only window for this app_data folder (the lock is now held)."""
        try:
            self.lock_file.parent.mkdir(parents=True, exist_ok=True)
            handle = open(self.lock_file, "a+b")   # noqa: SIM115 - held open on purpose
        except OSError:
            log.warning("Couldn't open %s; allowing more than one window", self.lock_file, exc_info=True)
            return True
        try:
            if sys.platform.startswith("win"):
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:   # another window holds it
            handle.close()
            return False
        self.handle = handle
        return True

    def release(self):
        if self.server:
            with contextlib.suppress(OSError):
                self.server.close()
            with contextlib.suppress(OSError):
                self.port_file.unlink()
            self.server = None
        if self.handle:
            with contextlib.suppress(OSError):
                self.handle.close()   # closing the file lets go of the lock
            self.handle = None

    # ----- the second start: ask the open window to come to the front -----
    def ask_to_show(self, timeout=3):
        """Ask the open window to come to the front. True if it answered."""
        try:
            port, _, pid = self.port_file.read_text(encoding="ascii").strip().partition(" ")
            port = int(port)
            _allow_to_take_front(int(pid) if pid.isdigit() else None)
            with socket.create_connection(("127.0.0.1", port), timeout=timeout) as conn:
                conn.sendall(MESSAGE)
                return conn.recv(16) == REPLY
        except (OSError, ValueError):
            log.warning("Couldn't reach the open window", exc_info=True)
            return False

    # ----- the first window: listen for "show" -----
    def listen(self):
        """Start listening for "show" messages (on 127.0.0.1 only), and note the port."""
        try:
            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            server.bind(("127.0.0.1", 0))   # this computer only; any free port
            server.listen(4)
            tmp = self.port_file.with_name(self.port_file.name + ".tmp")
            tmp.write_text(f"{server.getsockname()[1]} {os.getpid()}", encoding="ascii")
            os.replace(tmp, self.port_file)
        except OSError:
            log.warning("Couldn't listen for a second start; it will just say the window is open",
                        exc_info=True)
            return
        self.server = server
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while self.server:
            try:
                conn, _ = self.server.accept()
            except OSError:   # closed when the program ends
                return
            with conn:
                try:
                    conn.settimeout(2)
                    if conn.recv(64) == MESSAGE:
                        self.requests.put("show")
                        conn.sendall(REPLY)
                except OSError:
                    pass

    def watch(self, root, show):
        """Call show() on the window's own thread whenever a "show" message arrived."""
        def check():
            try:
                while True:
                    self.requests.get_nowait()
                    show()
            except queue.Empty:
                pass
            root.after(POLL_MS, check)
        root.after(POLL_MS, check)


def _allow_to_take_front(pid):
    """Windows: let the open window come to the front. Windows lets only the program you're
    using take the front; any other just flashes on the taskbar. The program you've just
    started counts as the one you're using, so it hands that right to the open window."""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        ASFW_ANY = -1   # any process, if the open window's process ID isn't known
        ctypes.windll.user32.AllowSetForegroundWindow(pid if pid else ASFW_ANY)
    except Exception:
        log.warning("Couldn't let the open window come to the front", exc_info=True)


def bring_to_front(root):
    """Show the window and bring it to the front, even if it was minimized."""
    root.deiconify()
    root.lift()
    if sys.platform.startswith("win"):
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = int(root.wm_frame(), 16)   # the window as Windows knows it (with its title bar)
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)   # SW_RESTORE: un-minimize
            user32.SetForegroundWindow(hwnd)   # allowed, thanks to _allow_to_take_front
        except Exception:
            log.warning("Couldn't bring the window to the front", exc_info=True)
    root.attributes("-topmost", True)   # a nudge for systems that need it
    root.after(300, lambda: root.attributes("-topmost", False))
    root.focus_force()
