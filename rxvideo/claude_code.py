"""Claude Code: using your Claude Pro/Max plan through the Claude Code command-line tool.
Claude Code is a program, not a web server: each request runs `claude -p` in the
background, sends the prompt on its input and reads the answer as it streams out."""
import contextlib
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from . import compat
from .config import DEFAULT_MODEL, REQUEST_TIMEOUT, SERVICES
from .errors import (
    OVERFLOW_RE,
    Cancelled,
    ClaudeBadModelName,
    ClaudeFailed,
    ClaudeModelUnavailable,
    ClaudeNotClaude,
    ClaudeNotInstalled,
    ClaudeNotResponding,
    ClaudeNotSignedIn,
    ClaudeStopped,
    ClaudeTooOld,
    ClaudeUsageLimit,
    ClaudeWontStart,
    ContextOverflow,
)
from .models import Answer

log = logging.getLogger(__name__)

_PRESET = SERVICES.get("Claude Code", {})
_MODELS = _PRESET.get("models")
MODELS = ([str(m) for m in _MODELS if str(m).strip()] if isinstance(_MODELS, list) else []) \
    or ["sonnet", "haiku", "opus"]   # Claude Code's model names


def _context_from_preset(value, default=200_000):
    try:
        return int(value) if int(value) > 0 else default
    except (TypeError, ValueError):
        return default


CONTEXT = _context_from_preset(_PRESET.get("context"))
EFFORT = {"off": "low", "low": "low", "medium": "medium", "high": "high"}   # Reasoning -> --effort
TRANSLATE_CHARS = 30_000   # Claude handles big translation parts: fewer runs
_NO_WINDOW = 0x08000000 if sys.platform.startswith("win") else 0   # no console window pops up


def is_claude_code(server):
    """True when the Server box holds the Claude Code command instead of a web address."""
    s = (server or "").strip().strip('"')
    name = re.split(r"[\\/]", s)[-1].lower()  # works for C:\...\claude.exe on any system
    return bool(s) and "://" not in s and name in ("claude", "claude.exe", "claude.cmd")


def _is_desktop_app(path):
    """The Claude desktop app puts a 'Claude.exe' shortcut in ...\\Microsoft\\WindowsApps.
    It opens the desktop app, not Claude Code, so it must never be used."""
    return "\\microsoft\\windowsapps\\" in str(path).replace("/", "\\").lower()


def _is_bundled(path):
    """Claude Code inside the Claude desktop app (...\\Claude\\claude-code\\<version>\\claude.exe)."""
    return "\\claude\\claude-code\\" in str(path).replace("/", "\\").lower()


def _version_key(path):
    return tuple(int(x) for x in re.findall(r"\d+", Path(path).parent.name)) or (0,)


def _claude_candidates(command):
    """Places Claude Code may be, best first."""
    windows = sys.platform.startswith("win")
    names = [command + ext for ext in (".exe", ".cmd")] if windows and not Path(command).suffix else [command]
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        for name in names:
            if folder:
                yield Path(folder.strip('"')) / name
    home = Path.home()  # usual install places, in case they aren't on the PATH yet
    appdata = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    yield from (home / ".local" / "bin" / "claude.exe", home / ".local" / "bin" / "claude",
                appdata / "npm" / "claude.cmd", home / ".claude" / "local" / "claude")
    # last resort: the copy that comes with the Claude desktop app (newest version first)
    bundles = [appdata / "Claude" / "claude-code"]
    try:
        bundles += list((local / "Packages").glob("Claude_*/LocalCache/Roaming/Claude/claude-code"))
    except OSError:
        pass
    for bundle in bundles:
        try:
            yield from sorted(bundle.glob("*/claude.exe"), key=_version_key, reverse=True)
        except OSError:
            pass


def find_claude(command="claude"):
    """The full path of the Claude Code program, or None if it can't be found."""
    command = (command or "claude").strip().strip('"')
    if re.search(r"[\\/]", command):  # a full path was typed
        return command if Path(command).is_file() and not _is_desktop_app(command) else None
    for place in _claude_candidates(command):
        try:
            if place.is_file() and not _is_desktop_app(place) and \
                    (sys.platform.startswith("win") or os.access(place, os.X_OK)):
                return str(place)
        except OSError:
            continue
    return None


def desktop_app_installed():
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    try:
        return ((local / "Microsoft" / "WindowsApps" / "Claude.exe").exists()
                or (local / "AnthropicClaude").is_dir()
                or any((local / "Packages").glob("Claude_*")))
    except OSError:
        return False


def _claude_env():
    """The environment for Claude Code: yours, without the settings that would make it bill
    an API account or a cloud provider instead of your plan, and with safe mode switched on
    (as well as --safe-mode on the command line)."""
    env = dict(os.environ)
    for name in compat.CLAUDE_BILLING_ENV:
        env.pop(name, None)
    env[compat.CLAUDE_SAFE_MODE_ENV] = "1"
    return env


@contextlib.contextmanager
def _claude_workdir():
    """A new, empty, private folder to run Claude Code in (removed afterwards), so it never
    sees or touches your files. It is made fresh each time, rather than reusing one name in
    the shared temp folder, so another user of the PC can't prepare it with settings or
    hooks for Claude Code to pick up."""
    folder = tempfile.mkdtemp(prefix="rx_video_summarizer_claude_")
    try:
        yield Path(folder)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _claude_exe(command):
    exe = find_claude(command)
    if not exe:
        raise ClaudeNotInstalled(command=command or "claude", desktop_app=desktop_app_installed())
    return exe


def _run_claude(exe, args, timeout=60):
    try:
        with _claude_workdir() as workdir:
            return subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", stdin=subprocess.DEVNULL, timeout=timeout,
                                  env=_claude_env(), cwd=workdir, creationflags=_NO_WINDOW,
                                  check=False)
    except subprocess.TimeoutExpired:
        raise ClaudeNotResponding(timeout=timeout) from None
    except OSError as e:
        raise ClaudeWontStart(str(e), exe=exe, reinstall=True) from e


def status(command="claude"):
    """Check that Claude Code is installed and signed in. Returns a dict with its version,
    sign-in method and path, or raises the ClaudeCodeError that says what to do."""
    exe = _claude_exe(command)
    version = _run_claude(exe, ["--version"], timeout=60)
    if version.returncode != 0 or "claude code" not in version.stdout.lower():
        found = (version.stderr or version.stdout).strip()[-800:] or f"exit code {version.returncode}"
        raise ClaudeNotClaude(found, exe=exe)
    auth = _run_claude(exe, ["auth", "status"], timeout=60)
    try:
        info = json.loads(auth.stdout)
    except ValueError:
        info = None
    if not isinstance(info, dict):
        text = (auth.stderr + auth.stdout).lower()
        if "unknown" in text or "error: " in text:
            raise ClaudeTooOld()
        info = {}
    method = info.get("authMethod") or ("none" if auth.returncode else "claude.ai")
    if auth.returncode != 0 or method == "none":
        raise ClaudeNotSignedIn(bundled=_is_bundled(exe))
    return {"version": version.stdout.strip(), "auth_method": method, "path": exe}


def _claude_prompt(messages):
    """Claude Code takes one system prompt and one message: fold a conversation into it."""
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    turns = [m for m in messages if m["role"] != "system"]
    if len(turns) == 1:
        return system, turns[0]["content"]
    parts = ["The conversation so far:"]
    for m in turns:
        tag = "user" if m["role"] == "user" else "assistant"
        parts.append(f"<{tag}>\n{m['content']}\n</{tag}>")
    parts.append("Reply to the last user message.")
    return system, "\n\n".join(parts)


def _error_from(message):
    """The error for what Claude Code reported (its words decide which)."""
    text = (message or "").strip()
    if not text:
        return ClaudeStopped()
    low = text.lower()
    if OVERFLOW_RE.search(text):
        return ContextOverflow(text, service="Claude Code")
    if "/login" in low or "not logged in" in low or "invalid api key" in low or "oauth" in low \
            or "authentication" in low or "token expired" in low:
        return ClaudeNotSignedIn(text[:300])
    if "limit" in low and ("usage" in low or "reached" in low or "rate" in low):
        return ClaudeUsageLimit(text[:400])
    if "model" in low and ("not available" in low or "not found" in low or "invalid" in low):
        return ClaudeModelUnavailable(text[:400])
    if "unknown option" in low or "unknown command" in low:
        return ClaudeTooOld(text)
    return ClaudeFailed(text[:1500])


class _ProcessHandle:
    """Lets the Stop button end a running Claude Code process (CancelToken calls close)."""

    def __init__(self, proc):
        self.proc = proc
        self.fp = None

    def close(self):
        """End Claude Code and every process it started. Started as claude.cmd, the real work
        happens in a node.exe it starts, which killing only the wrapper would leave running."""
        try:
            if sys.platform.startswith("win"):
                if self.proc.poll() is None:   # (an ended process's number may be reused)
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=_NO_WINDOW, timeout=10, check=False)
            else:
                os.killpg(self.proc.pid, signal.SIGKILL)   # it runs in its own process group
        except Exception:
            pass
        try:
            self.proc.kill()
        except Exception:
            pass


def _model_args(endpoint):
    """["--model", name] for the Model box, [] for "auto" (Claude Code's default). Raises
    ClaudeBadModelName for anything that isn't a plain model name."""
    model = (endpoint.model or "").strip()
    if not model or model.lower() == DEFAULT_MODEL:
        return []
    if not re.fullmatch(compat.CLAUDE_MODEL_RE, model):
        raise ClaudeBadModelName(model=model)
    return ["--model", model]


def _arguments(exe, system_file, endpoint):
    # --safe-mode leaves out your own CLAUDE.md, hooks, plugins and skills: they could change
    # the summaries or run commands on every request
    args = [exe, *compat.CLAUDE_CODE_ARGS, "--system-prompt-file", str(system_file),
            compat.CLAUDE_SAFE_MODE_ARG, *_model_args(endpoint)]
    if endpoint.reasoning in EFFORT:
        args += ["--effort", EFFORT[endpoint.reasoning]]
    return args


class _StreamReader:
    """Reads Claude Code's stream-json output, line by line."""

    def __init__(self, on_text, on_thinking):
        self.on_text, self.on_thinking = on_text, on_thinking
        self.pieces, self.result, self.cut_off = [], None, False

    def feed(self, line):
        try:
            event = json.loads(line)
        except ValueError:
            return
        if not isinstance(event, dict):
            return
        kind = event.get("type")
        if kind == "stream_event":
            ev = event.get("event") or {}
            if ev.get("type") == "content_block_delta":
                delta = ev.get("delta") or {}
                if delta.get("type") == "text_delta" and delta.get("text"):
                    self.pieces.append(delta["text"])
                    if self.on_text:
                        self.on_text(delta["text"])
                elif delta.get("type") == "thinking_delta" and self.on_thinking:
                    self.on_thinking()
            elif ev.get("type") == "message_delta":
                if (ev.get("delta") or {}).get("stop_reason") == "max_tokens":
                    self.cut_off = True
        elif kind == "result":
            self.result = event

    def answer(self, error_text, exit_code):
        """The Answer, or the error to raise for what Claude Code reported."""
        result = self.result
        if result is None:
            if not error_text.strip() and exit_code:
                raise ClaudeStopped(exit_code=exit_code, timeout=REQUEST_TIMEOUT)
            raise _error_from(error_text)
        if result.get("is_error") or result.get("subtype") not in (None, "success"):
            message = result.get("result") or "; ".join(map(str, result.get("errors") or [])) \
                or result.get("subtype")
            raise _error_from(str(message))
        text = "".join(self.pieces)
        if not text:  # nothing streamed: use the final text
            text = result.get("result") or ""
            if self.on_text and text:
                self.on_text(text)
        return Answer(text, cut_off=self.cut_off or result.get("stop_reason") == "max_tokens")


def chat(endpoint, messages, on_text=None, on_thinking=None, cancel=None):
    """Ask Claude through Claude Code (your Claude plan). endpoint.server is the command.
    Returns an Answer."""
    exe = _claude_exe(endpoint.server)
    _model_args(endpoint)   # a bad model name: say so before starting anything
    system, prompt = _claude_prompt(messages)
    reader = _StreamReader(on_text, on_thinking)
    errors = []
    with _claude_workdir() as workdir:
        system_file = workdir / "system_prompt.txt"
        system_file.write_text(system or "You are a helpful assistant.", encoding="utf-8")
        try:
            proc = subprocess.Popen(_arguments(exe, system_file, endpoint), stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                    encoding="utf-8", errors="replace", env=_claude_env(), cwd=workdir,
                                    creationflags=_NO_WINDOW,
                                    # its own process group, so Stop can end everything it starts
                                    start_new_session=not sys.platform.startswith("win"))
        except OSError as e:
            raise ClaudeWontStart(str(e), exe=exe) from e
        handle = _ProcessHandle(proc)
        if cancel is not None:
            cancel.attach(handle)
        timer = threading.Timer(REQUEST_TIMEOUT, handle.close)
        timer.daemon = True
        timer.start()

        def feed():
            try:
                proc.stdin.write(prompt)
                proc.stdin.close()
            except Exception:
                log.debug("Couldn't send the prompt to Claude Code", exc_info=True)

        def drain():
            errors.append(proc.stderr.read())

        threading.Thread(target=feed, daemon=True).start()
        err_thread = threading.Thread(target=drain, daemon=True)
        err_thread.start()
        try:
            for line in proc.stdout:
                reader.feed(line)
            proc.wait()
        finally:
            timer.cancel()
            if proc.poll() is None:  # left the loop on an error: don't leave Claude Code running
                handle.close()
                proc.wait()
        err_thread.join(timeout=5)
    if cancel is not None:
        cancel.detach()
        if cancel.cancelled():
            raise Cancelled()
    # A Claude Code without --safe-mode answers "unknown option": reported as too old
    # (ClaudeTooOld), never run again without it
    return reader.answer("".join(e for e in errors if e), proc.returncode)
