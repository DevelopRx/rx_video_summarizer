"""The main window. It lays out the parts (the link and style rows, the Settings panel, the
three tabs and the export row), keeps the program's state, and starts jobs. Jobs run in the
background (jobs.py) and send messages; each kind of message has a handler method here
(see self.handlers), and only those handlers, on the window's thread, change the state."""
import html
import logging
import re
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk

from .. import APP_NAME
from ..ai_client import auto_choice, can_chat
from ..config import (
    DATA_FOLDER_PROBLEM,
    SERVICES_PROBLEM,
    DEFAULT_MODEL,
    LOG_FILE,
    REGEN_TEMPERATURE,
    TEMPERATURE,
    default_output_dir,
    program_folder,
)
from ..export import (
    EXPORT_THUMB_ZOOM,
    escape_plain,
    export_note,
    front_matter,
    note_path,
    play_ding,
    safe_name,
    shorten_title,
)
from ..history import (
    choice_setting,
    forget_video,
    forget_videos,
    history_dir,
    int_setting,
    kept_video_files,
    load_settings,
    load_video,
    recent_videos,
    save_settings,
    save_video,
)
from ..links import clean_link, is_video_link, url_at, video_key
from ..messages import NOT_A_VIDEO_LINK, PDF_MISSING
from ..models import Answer, QuestionRequest, SummaryRequest
from ..pdf_export import write_pdf
from ..stylebook import (
    STYLES,
    apply_custom_styles,
    strip_style_suffix,
    style_spec,
    with_style_suffix,
)
from ..summarize import drop_title_heading
from . import conventions as osc
from . import theme
from .jobs import JobRunner, run_doctor, run_question, run_summary, run_test
from .menus import MenuBar
from .settings_panel import APPEARANCES, SettingsPanel
from .style_editor import StyleEditor
from .tabs import AskTab, SummaryTab, TranscriptTab
from .tokens import SIZE, SPACE
from .widgets import (
    TEXT_SIZES,
    UI_FONT_NAMES,
    Tooltip,
    clipboard_sequence,
    clipboard_text_size,
    dialogs,
    install_edit_menus,
    set_window_icon,
)

log = logging.getLogger(__name__)


KEPT_MARK = "  ✓"   # after a style in the Style list: this video already has a summary in it
SYSTEM_CHECK_MS = 10_000   # with Appearance set to System, how often to look for a change


class App:
    def __init__(self, root):
        self.root = root
        dialogs.parent = root
        # ----- state (changed only on this thread) -----
        self.cache = {}        # video key -> Video (transcript, thumbnail, note name) while the app is open
        self.qa = {}           # video key -> [(question, Answer), ...]
        self.summaries = {}    # video key -> {style: Answer}, the latest summary in each style
        self.last_style = {}   # video key -> the style shown last (opened first from Recent)
        self.ctx_cache = {}    # (server, model) -> detected context length (None: none found)
        self.forgotten = set()   # videos whose kept copy was cleared: kept again only for new work
        self.video = None      # the Video shown
        self.summary = None    # the Answer shown in the Summary tab
        self.current_style = None
        self.summary_done = False
        self.busy = False
        self.job_key = None
        self.job_service = None
        self.status_note = ""
        self.step_text = ""
        self.started = time.monotonic()
        self.last_note = None
        self.save_warned = False   # warned once that Recent videos can't be saved
        self.clip_state = None
        self.save_job = None
        self.handlers = {
            "step": self.on_step, "context": self.on_context, "video": self.on_video,
            "live_reset": self.on_live_reset, "live_thinking": self.on_live_thinking,
            "live_text": self.on_live_text, "summary": self.on_summary,
            "translation_part": self.on_translation_part, "translation": self.on_translation,
            "translation_failed": self.on_translation_failed, "ask_reset": self.on_ask_reset,
            "ask_text": self.on_ask_text, "ask_done": self.on_ask_done, "ask_error": self.on_ask_error,
            "no_transcript": self.on_no_transcript, "error": self.on_error, "test_done": self.on_test_done,
            "doctor_done": self.on_doctor_done, "system_dark": self.on_system_dark,
        }
        self.jobs = JobRunner(root, self.handlers, self.internal_error)

        root.title(APP_NAME)
        set_window_icon(root)
        saved = load_settings()
        self._size_window(saved)
        # the look: the system's font at the guide's sizes, and the colours for light or dark
        theme.setup_fonts(root)
        self.appearance = tk.StringVar(value=choice_setting(saved.get("appearance"),
                                                            [v for v, _ in APPEARANCES], "system"))
        self.dark = theme.resolve(self.appearance.get())
        theme.apply(root, self.dark)
        self._setup_fonts(saved)
        self._build(saved)
        self.menus = MenuBar(self)
        self._bind_keys()
        self.apply_text_size()
        self.show_settings(self.settings_open.get())
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(50, self.jobs.poll)
        root.after(300, self.watch_clipboard)
        root.after(SYSTEM_CHECK_MS, self.check_system_appearance)
        self.update_button_styles()
        problems = " ".join(p for p in (DATA_FOLDER_PROBLEM, SERVICES_PROBLEM) if p)
        if problems:
            self.status.set(problems)
        # Save settings shortly after any change, not only when the window is closed
        # (stopping the program from PyCharm, or a crash, skips that).
        for var in (*self.settings.variables(), self.style, self.include_transcript, self.include_qa,
                    self.front_matter, self.settings_open, self.larger_ui, self.appearance):
            var.trace_add("write", lambda *_: self.schedule_save())
        for var in (self.settings.service, self.settings.model, self.settings.context):
            var.trace_add("write", lambda *_: self.update_settings_summary())

    # ======================================================================
    # Building the window
    # ======================================================================
    def _size_window(self, saved):
        """The size and place the window had last time, if it's still on the screen; otherwise
        a size for the screen and the display scaling (125%, 150%, ...), centred."""
        root = self.root
        scale = max(1.0, root.winfo_fpixels("1i") / 96)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.minsize(min(int(980 * scale), sw), min(int(600 * scale), sh))   # every control keeps room
        place = re.fullmatch(r"(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)", str(saved.get("window") or ""))
        if place:
            w, h, x, y = (int(v) for v in place.groups())
            if w <= sw and h <= sh and -w // 2 < x < sw - 100 and 0 <= y < sh - 100:
                root.geometry(f"{w}x{h}{x:+d}{y:+d}")
                if saved.get("maximized") is True and osc.IS_WIN:
                    root.after_idle(lambda: root.state("zoomed"))
                return
        width = min(int(1120 * scale), int(sw * 0.94))
        height = min(int(800 * scale), int(sh * 0.86))
        root.geometry(f"{width}x{height}+{max(0, (sw - width) // 2)}+{max(0, (sh - height) // 3)}")

    def _setup_fonts(self, saved):
        self.text_size = int_setting(saved.get("text_size"), TEXT_SIZES[2], TEXT_SIZES[0], TEXT_SIZES[1])
        text_font = tkfont.nametofont("TkTextFont").copy()
        self.fonts = {"text": text_font}
        for name in ("bold", "heading", "title"):
            self.fonts[name] = text_font.copy()
        self.fonts["code"] = tkfont.nametofont("TkFixedFont").copy()   # code blocks in summaries
        self.ui_fonts = {}   # Tk's own fonts, as they were, for "Larger buttons and labels"
        for name in UI_FONT_NAMES:
            try:
                self.ui_fonts[name] = tkfont.nametofont(name).actual("size")
            except tk.TclError:
                pass
        self.larger_ui = tk.BooleanVar(value=bool(saved.get("larger_ui", False)))
        self.apply_ui_size()

    def _build(self, saved):
        """The window, top to bottom: the video link and style rows, the Settings card, the
        three tabs, the note and export row, and the status bar. Laid out with grid, every
        gap from the spacing tokens."""
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        main = self.main = ttk.Frame(root, padding=(SPACE.md, SPACE.md, SPACE.md, SPACE.sm))
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(0, weight=1)
        self._build_header(main, saved)
        self.settings = SettingsPanel(main, saved, on_test=self.test_connection, on_zoom=self.zoom_text,
                                      larger_ui=self.larger_ui, on_larger_ui=self.apply_ui_size,
                                      announce=self.status_set, appearance=self.appearance,
                                      on_appearance=self.set_appearance)
        tabs = self.tabs = ttk.Notebook(main, style="App.TNotebook")
        tabs.grid(row=2, column=0, sticky="nsew", pady=(SPACE.md, 0))
        main.rowconfigure(2, weight=1)
        self.summary_tab = SummaryTab(tabs, self.fonts, self.video_length, self.open_video_at, self.open_video,
                                      on_paste=self.paste_link_box)
        self.transcript_tab = TranscriptTab(tabs, self.fonts, self.video_length, self.open_video_at,
                                            find_key=osc.accel("F"))
        self.ask_tab = AskTab(tabs, self.fonts, self.video_length, self.open_video_at, self.ask, self.clear_questions)
        tabs.add(self.summary_tab.frame, text="Summary")
        tabs.add(self.transcript_tab.frame, text="Transcript")
        tabs.add(self.ask_tab.frame, text="Ask video")
        for box in (self.summary_tab.box, self.transcript_tab.box, self.ask_tab.box):
            osc.bind_zoom_wheel(box, self.zoom_text)
        self.ask_tab.show([])
        self._build_export_row(main, saved)
        self._build_status_bar(root)

    def _build_header(self, main, saved):
        """The video link row and the style row. Their names share one column, so the boxes
        line up; Summarize is the window's one primary (accent) button."""
        head = ttk.Frame(main)
        head.grid(row=0, column=0, sticky="ew")
        head.columnconfigure(1, weight=1)
        ttk.Label(head, text="Video link").grid(row=0, column=0, sticky="w", padx=(0, SPACE.sm))
        self.url = tk.StringVar()
        entry = self.link_entry = ttk.Entry(head, textvariable=self.url)
        entry.grid(row=0, column=1, sticky="ew")
        entry.bind("<Return>", lambda _e: self.start())
        entry.focus_set()
        self.url.trace_add("write", lambda *_: self.on_link_changed())
        buttons = ttk.Frame(head)
        buttons.grid(row=0, column=2, sticky="e", padx=(SPACE.xs, 0))
        self.recent_btn = ttk.Menubutton(buttons, text="Recent")
        self.recent_menu = tk.Menu(self.recent_btn, tearoff=0, postcommand=self.fill_recent_menu)
        self.recent_btn["menu"] = self.recent_menu
        self.recent_btn.pack(side="left")
        Tooltip(self.recent_btn, "Open a video you summarized before, with its transcript, summaries "
                                 "and questions. No new download, no AI.")
        self.paste_btn = ttk.Button(buttons, text="Paste", command=self.paste)
        self.paste_btn.pack(side="left", padx=(SPACE.xs, 0))
        Tooltip(self.paste_btn, "Paste the link from the clipboard, without its tracking and playlist extras "
                                f"({osc.accel('V', shift=True)}). Bold when the clipboard holds a YouTube "
                                "or Rumble link.")
        self.go_btn = ttk.Button(buttons, text="Summarize", command=self.start, style="Accent.TButton", width=12)
        self.go_btn.pack(side="left", padx=(SPACE.xs, 0))
        Tooltip(self.go_btn, "Download the captions and write the summary (Enter in the link box).")
        self.stop_btn = ttk.Button(buttons, text="Stop", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=(SPACE.xs, 0))
        Tooltip(self.stop_btn, "Stop what's running (Esc). Text written so far stays.")

        row = self.style_row = ttk.Frame(head)   # (Settings is placed after this row)
        ttk.Label(head, text="Style").grid(row=1, column=0, sticky="w", padx=(0, SPACE.sm), pady=(SPACE.xs, 0))
        row.grid(row=1, column=1, columnspan=2, sticky="ew", pady=(SPACE.xs, 0))
        saved_styles = saved.get("custom_styles")
        self.custom_styles = ([st for st in saved_styles if isinstance(st, dict)]
                              if isinstance(saved_styles, list) else [])
        apply_custom_styles(self.custom_styles)
        self.style = tk.StringVar(value=choice_setting(saved.get("style"), STYLES, "Key Points"))
        self.style_box = ttk.Combobox(row, textvariable=self.style, values=list(STYLES), state="readonly", width=20,
                                      postcommand=self.refresh_style_list)
        self.style_box.pack(side="left")
        self.style_box.bind("<<ComboboxSelected>>", lambda _e: self.on_style_selected())
        self.regen_btn = ttk.Button(row, text="Regenerate", command=self.regenerate, state="disabled")
        self.regen_btn.pack(side="left", padx=(SPACE.xs, 0))
        Tooltip(self.regen_btn, "Write the chosen style again from the same transcript, without downloading "
                                f"it again ({osc.accel('R')}).")
        edit_btn = ttk.Button(row, text="Edit styles...", command=self.edit_styles)
        edit_btn.pack(side="left", padx=(SPACE.xs, 0))
        Tooltip(edit_btn, "Add your own summary styles, with your own instructions for the AI.")
        self.settings_open = tk.BooleanVar(value=bool(saved.get("settings_open", True)))
        self.settings_btn = ttk.Button(row, command=self.toggle_settings, style="Subtle.TButton", width=14)
        self.settings_btn.pack(side="right")
        Tooltip(self.settings_btn, "Show or hide the AI service, output folder, appearance and text size "
                                   f"settings ({osc.accel('comma')}).")
        self.settings_summary = tk.StringVar()
        ttk.Label(row, textvariable=self.settings_summary, style="Muted.TLabel",
                  anchor="e", width=1).pack(side="right", fill="x", expand=True, padx=(SPACE.md, SPACE.xs))

    def _build_export_row(self, main, saved):
        """The note name, what to include, and Copy / Export Markdown / Open folder. The buttons
        are packed first so a narrow window can't push them out."""
        row = ttk.Frame(main)
        row.grid(row=3, column=0, sticky="ew", pady=(SPACE.sm, 0))
        open_btn = ttk.Button(row, text="Open folder", command=self.open_output_dir, style="Subtle.TButton")
        open_btn.pack(side="right", padx=(SPACE.xs, 0))
        Tooltip(open_btn, "Open the folder of the note you just exported (or the output folder).")
        export_btn = ttk.Button(row, text="Export Markdown", command=self.export_markdown)
        export_btn.pack(side="right")
        Tooltip(export_btn, f"Save the note as a Markdown file ({osc.accel('S')}), and as a PDF too if "
                            "Also save PDF is ticked.")
        copy_btn = ttk.Button(row, text="Copy", command=self.copy_summary)
        copy_btn.pack(side="right", padx=(0, SPACE.xs))
        Tooltip(copy_btn, f"Copy the note to the clipboard as Markdown, with what's ticked "
                          f"({osc.accel('C', shift=True)}).")
        self.include_qa = tk.BooleanVar(value=bool(saved.get("include_qa", True)))
        ttk.Checkbutton(row, text="Q&A", variable=self.include_qa).pack(side="right", padx=(0, SPACE.md))
        self.include_transcript = tk.BooleanVar(value=bool(saved.get("include_transcript", True)))
        ttk.Checkbutton(row, text="Transcript", variable=self.include_transcript).pack(side="right", padx=(0, SPACE.sm))
        self.front_matter = tk.BooleanVar(value=bool(saved.get("front_matter", True)))
        yaml_check = ttk.Checkbutton(row, text="Note properties (YAML)", variable=self.front_matter)
        yaml_check.pack(side="right", padx=(0, SPACE.sm))
        Tooltip(yaml_check, "Start the note with properties (title, channel, link, dates, tags) "
                            "for Obsidian and similar apps.")
        ttk.Label(row, text="Include", style="Muted.TLabel").pack(side="right", padx=(SPACE.lg, SPACE.sm))
        ttk.Label(row, text="Note name").pack(side="left")
        self.note_name = tk.StringVar()
        # filled in by the program: grey like a filled-in field, white while you edit it
        note_entry = ttk.Entry(row, textvariable=self.note_name, style="Filled.TEntry", width=12)
        note_entry.pack(side="left", fill="x", expand=True, padx=(SPACE.sm, 0))
        Tooltip(note_entry, "Suggested by the AI and used for the folder and file names. You can edit it.")

    def _build_status_bar(self, root):
        """The status line along the bottom of the window, with a progress bar while a job runs."""
        bar = ttk.Frame(root, style="Status.TFrame", padding=(SPACE.md, SPACE.xxs + 1))
        bar.grid(row=2, column=0, sticky="ew")
        ttk.Frame(root, style="Divider.TFrame", height=SIZE.border).grid(row=1, column=0, sticky="ew")
        bar.columnconfigure(0, weight=1)
        self.status = tk.StringVar(value="Paste a YouTube or Rumble link and click Summarize.")
        label = ttk.Label(bar, textvariable=self.status, style="Status.TLabel", anchor="w", justify="left")
        label.grid(row=0, column=0, sticky="ew")
        label.bind("<Configure>", lambda e: label.configure(wraplength=max(50, e.width - 4)))
        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=140)
        self.progress_shown = False

    def show_progress(self, busy):
        """The progress bar in the status bar moves while a job runs."""
        if busy and not self.progress_shown:
            self.progress.grid(row=0, column=1, sticky="e", padx=(SPACE.md, 0))
            self.progress.start(15)
        elif not busy and self.progress_shown:
            self.progress.stop()
            self.progress.grid_remove()
        self.progress_shown = busy

    # ======================================================================
    # Settings, text size
    # ======================================================================
    def current_settings(self):
        if self.root.state() == "normal":   # where the window is, for next time (not while maximized)
            self.window_place = self.root.geometry()
        return {**self.settings.saved(), "style": self.style.get(), "appearance": self.appearance.get(),
                "window": getattr(self, "window_place", None), "maximized": self.root.state() == "zoomed",
                "include_transcript": bool(self.include_transcript.get()),
                "include_qa": bool(self.include_qa.get()), "front_matter": bool(self.front_matter.get()),
                "custom_styles": self.custom_styles, "settings_open": bool(self.settings_open.get()),
                "text_size": self.text_size, "larger_ui": bool(self.larger_ui.get())}

    def schedule_save(self):
        """Save the settings in a moment (typing in a box saves once, after the last key)."""
        try:
            if self.save_job:
                self.root.after_cancel(self.save_job)
            self.save_job = self.root.after(1500, self.save_now)
        except (tk.TclError, AttributeError):
            pass   # the window is closing, or still being built

    def save_now(self):
        self.save_job = None
        save_settings(self.current_settings())

    def show_settings(self, show):
        self.settings_open.set(show)
        if show:
            self.settings.frame.grid(row=1, column=0, sticky="ew", pady=(SPACE.md, 0))
        else:
            self.settings.frame.grid_remove()
        self.settings_btn.configure(text=("Hide settings" if show else "Show settings"))
        self.update_settings_summary()

    def toggle_settings(self):
        self.show_settings(not self.settings_open.get())

    def update_settings_summary(self):
        """When Settings is folded away, show the service and model next to its button."""
        self.settings_summary.set("" if self.settings_open.get() else self.settings.summary_text())

    def apply_text_size(self):
        """Set the reading text (Summary, Transcript, Ask video) to self.text_size points."""
        size = self.text_size
        for name, extra, weight in (("text", 0, "normal"), ("bold", 0, "bold"), ("heading", 2, "bold"),
                                    ("title", 5, "bold"), ("code", -1, "normal")):
            self.fonts[name].configure(size=size + extra, weight=weight)
        if hasattr(self, "settings"):
            self.settings.text_size_label.set(f"{size} pt")
            self.transcript_tab.set_indent()

    def zoom_text(self, step):
        """Ctrl+plus / Ctrl+minus / Ctrl+0 (and the − + buttons in Settings)."""
        size = TEXT_SIZES[2] if step == 0 else self.text_size + step
        size = min(TEXT_SIZES[1], max(TEXT_SIZES[0], size))
        if size != self.text_size:
            self.text_size = size
            self.apply_text_size()
            self.schedule_save()
            mod = osc.MOD_LABEL
            self.status.set(f"Text size: {size} pt ({mod}+plus / {mod}+minus, {mod}+0 for normal).")
        return "break"

    def apply_ui_size(self):
        """'Larger buttons and labels': one point larger for all of Tk's own fonts."""
        step = 1 if self.larger_ui.get() else 0
        for name, size in self.ui_fonts.items():
            tkfont.nametofont(name).configure(size=size + step if size > 0 else size - step)
        theme.sync_fonts()   # the bold, caption, heading and tab fonts follow
        theme.apply(self.root, self.dark)   # and the check boxes and arrows, sized from the text

    def status_set(self, text):
        self.status.set(text)

    # ----- light and dark -----
    def set_appearance(self, mode=None):
        """Appearance: "system", "light" or "dark" (from Settings or View > Appearance)."""
        if mode:
            self.appearance.set(mode)
        self.apply_dark(theme.resolve(self.appearance.get()))
        names = dict(APPEARANCES)
        self.status.set(f"Appearance: {names.get(self.appearance.get(), 'System')}.")

    def apply_dark(self, dark):
        if dark != self.dark:
            self.dark = dark
            theme.apply(self.root, dark)

    def check_system_appearance(self):
        """With Appearance set to System, follow the computer when it switches between light
        and dark. The check runs programs on Linux and macOS, so it runs in the background."""
        if self.appearance.get() == "system":
            self.jobs.start_side_job(lambda post, _token: post("system_dark", osc.system_is_dark()))
        self.root.after(SYSTEM_CHECK_MS, self.check_system_appearance)

    def on_system_dark(self, dark):
        if self.appearance.get() == "system":
            self.apply_dark(dark)

    # ======================================================================
    # The video shown
    # ======================================================================
    def video_length(self):
        return self.video.duration if self.video else 0

    def open_video(self):
        if self.video and self.video.url:
            webbrowser.open(self.video.url)

    def open_video_at(self, seconds):
        if self.video and self.video.url:
            webbrowser.open(url_at(self.video.url, seconds))

    def open_find(self, _event=None):
        """Ctrl+F: go to the Transcript tab and put the cursor in the Find box."""
        self.tabs.select(1)
        self.transcript_tab.open_find()
        return "break"

    def paste(self):
        """Paste the link from the clipboard, without its tracking and playlist extras."""
        try:
            text = self.root.clipboard_get().strip()
        except tk.TclError:
            return
        link = clean_link(text)
        self.url.set(link)
        if link != text and not self.busy:
            self.status.set("Pasted the link without its extra parts (tracking, playlist or start time).")

    def on_link_changed(self):
        """A different video's link in the box (pasted or typed): clear the three tabs, so
        they never show one video's summary under another video's link."""
        if self.busy:
            return
        text = self.url.get().strip()
        if not is_video_link(text):
            return
        shown = self.video.key if self.video else self.transcript_tab.key
        if shown is None and not self.summary_tab.has_text():
            return
        if video_key(clean_link(text)) != shown:
            self.clear_video()

    def clear_video(self):
        self.video = self.summary = self.current_style = None
        self.summary_done = False
        self.note_name.set("")
        self.summary_tab.clear()
        self.transcript_tab.clear()
        self.ask_tab.show([])
        self.status.set("New link: click Summarize.")
        self.set_busy(False)

    @staticmethod
    def transcript_note(video):
        """Short description for the status bar, e.g. 'Transcript: German (auto-generated captions)'."""
        note = f"Transcript: {video.language or 'unknown language'} ({video.source or 'captions'})"
        if not video.is_english and video.translated:
            note += f", translated by {video.translated_by or 'YouTube'}"
        return note + "."

    # ======================================================================
    # Jobs
    # ======================================================================
    def start(self):
        url = clean_link(self.url.get())
        if not url:
            dialogs.showinfo("No Link", "Paste a YouTube or Rumble link first.")
            return
        if url != self.url.get():
            self.url.set(url)  # a link typed or pasted with Ctrl+V is cleaned too
        if not is_video_link(url):
            dialogs.showinfo("Not a Video Link", NOT_A_VIDEO_LINK)
            return
        self.run_job(url, video_key(url), TEMPERATURE)

    def regenerate(self):
        """Write the chosen style again from the transcript already downloaded."""
        if self.video and self.video.key in self.cache:
            self.run_job(self.video.url, self.video.key, REGEN_TEMPERATURE)

    def run_job(self, url, key, temperature):
        if self.busy or self.settings.key_missing():
            return
        if key not in self.cache:
            self.load_saved(key)  # a video from Recent: no new download
        cached = self.cache.get(key)
        name_hint = None
        if self.video and self.video.key == key and self.note_name.get().strip():
            name_hint = strip_style_suffix(self.note_name.get())  # keep a name you edited
        previous_key = self.video.key if self.video else None
        self.video, self.summary, self.summary_done = None, None, False
        self.note_name.set("")
        if cached:  # show the title right away; the summary is written below it
            self.summary_tab.begin(cached)
        else:
            self.summary_tab.clear()
            self.transcript_tab.clear()
        if key != previous_key:
            self.ask_tab.show(self.qa.get(key, []))
        endpoint = self.settings.endpoint()
        request = SummaryRequest(url=url, key=key, style=style_spec(self.style.get()), endpoint=endpoint,
                                 temperature=temperature, name_hint=name_hint, cached=cached)
        self.job_key, self.job_service = key, endpoint.label
        self.jobs.start("summary", run_summary, request, dict(self.ctx_cache))
        self.set_busy(True)

    def ask(self):
        if self.busy or not self.video or not self.video.text or not self.ask_tab.question.get().strip():
            return
        if self.settings.key_missing():
            return
        question = self.ask_tab.take_question()
        key = self.video.key
        self.ask_tab.start_answer(question)
        endpoint = self.settings.endpoint()
        request = QuestionRequest(video=self.video, question=question, history=tuple(self.qa.get(key, [])),
                                  endpoint=endpoint, summary=self.summary.text if self.summary else "")
        self.job_key, self.job_service = key, endpoint.label
        self.jobs.start("ask", run_question, request, dict(self.ctx_cache))
        self.set_busy(True)

    def stop(self):
        """Stop the running job. Text written so far stays on screen."""
        if not self.busy:
            return
        self.jobs.stop()
        took = self.elapsed()
        if self.video is None and self.job_key in self.cache:
            self.video = self.cache[self.job_key]  # so Regenerate can use the transcript
        kind = self.jobs.kind
        self.set_busy(False)
        if kind == "ask":
            self.ask_tab.note("\n[Stopped]\n")
        else:
            if self.summary_tab.has_text() and not (self.summary is not None and self.summary_done):
                self.summary_tab.note("\n\n[Stopped]")
            if self.video and not self.video.is_english and not self.video.translated:
                self.transcript_tab.show(self.video)  # drop a half-finished translation
        self.status.set(f"Stopped after {took}. Click Summarize or Regenerate to start again.")

    def test_connection(self):
        """Check that the server answers and list its models (the result comes as test_done)."""
        if self.settings.key_missing():
            return
        endpoint = self.settings.endpoint()
        self.settings.test_btn.configure(text="Testing...", state="disabled")
        self.status.set(f"Contacting {endpoint.label} at {endpoint.server} ...")
        self.jobs.start_side_job(run_test, endpoint)

    # ----- busy state -----
    def set_busy(self, busy):
        self.busy = busy
        if busy:
            self.started = time.monotonic()
            self.go_btn.configure(text="Working...", state="disabled")
            self.recent_btn.configure(state="disabled")
            self.regen_btn.configure(state="disabled")
            self.stop_btn.configure(state="normal")
            self.root.title(f"Working... — {APP_NAME}")
            self.set_step(f"Checking {self.job_label()}")
            self.tick()
            self.root.configure(cursor="watch")
        else:
            self.root.configure(cursor="")
            self.go_btn.configure(text="Summarize", state="normal")
            self.recent_btn.configure(state="normal")
            self.stop_btn.configure(state="disabled")
            self.regen_btn.configure(state="normal" if self.video else "disabled")
            self.root.title(APP_NAME)
        self.ask_tab.set_ready(bool(self.video and self.video.text) and not busy)
        self.show_progress(busy)
        self.update_button_styles()
        if hasattr(self, "menus"):
            self.menus.update_state()

    def update_button_styles(self):
        """Stop in bold while something is running, and Regenerate in bold once a summary is done
        (the likely next action; Summarize stays the one primary button)."""
        self.stop_btn.configure(style="Emphasis.TButton" if self.busy else "TButton")
        done = not self.busy and self.summary_done and self.summary is not None
        self.regen_btn.configure(style="Emphasis.TButton" if done else "TButton")

    def job_label(self):
        """The running (or last) job's service, for messages about it."""
        return self.job_service or self.settings.endpoint().label

    def set_step(self, text):
        self.step_text = text.rstrip(". ")
        self.status.set(f"{self.step_text}...  {self.elapsed()}")

    def elapsed(self):
        secs = int(time.monotonic() - self.started)
        return f"{secs // 60}:{secs % 60:02d}"

    def tick(self):
        if self.busy:
            self.status.set(f"{self.step_text}...  {self.elapsed()}")
            self.root.after(500, self.tick)

    def watch_clipboard(self):
        """Bold Paste when the clipboard holds a YouTube or Rumble link that isn't already in the
        link box. On Windows the clipboard is only read after it changes, and never when it holds
        a lot of text (a link is short), so big clipboards don't slow the window down."""
        seq = clipboard_sequence()
        state = (seq, self.url.get())
        if seq is not None and state == self.clip_state:
            try:
                self.root.after(500, self.watch_clipboard)
            except tk.TclError:
                pass
            return
        self.clip_state = state
        text = ""
        size = clipboard_text_size()
        if size is None or 0 < size <= 2000:
            try:
                text = self.root.clipboard_get().strip()
            except tk.TclError:  # empty, or not text
                text = ""
        bold = (0 < len(text) < 300 and "\n" not in text and is_video_link(text)
                and clean_link(text) != clean_link(self.url.get()))
        try:
            self.paste_btn.configure(style="Emphasis.TButton" if bold else "TButton")
            self.root.after(500 if seq is not None else 1500, self.watch_clipboard)
        except tk.TclError:
            pass  # the window is closing

    # ======================================================================
    # Messages from jobs (on the window's thread)
    # ======================================================================
    def on_step(self, text):
        if self.busy:
            self.set_step(text)

    def on_context(self, found):
        self.ctx_cache[found.cache_key] = found.detected
        note = f"Context: {found.tokens:,} tokens ({found.how})."
        if found.how == "assumed":
            note = (f"Context: {found.tokens:,} tokens (assumed: if your model is loaded with more, "
                    f"set the Context box).")
        self.status_note = (self.status_note + " " + note).strip()

    def on_video(self, value):
        video, reused = value
        self.cache[video.key] = video
        self.video = video
        if not reused or self.transcript_tab.key != video.key:
            self.transcript_tab.show(video)
        if not reused:
            self.summary_tab.begin(video)
            self.remember(video.key, new_work=True)  # keep the transcript for next time
        self.ask_tab.show(self.qa.get(video.key, []))
        self.status_note = self.transcript_note(video)
        self.set_step(f"Waiting for {self.job_label()} to start writing")

    def on_live_reset(self, label):
        title = self.video.title if self.video else ""
        self.summary_tab.reset_live(label, lambda text: drop_title_heading(Answer(text), title).text)

    def on_live_thinking(self, _value):
        thinking = f"{self.job_label()} is thinking"
        if self.busy and not self.summary_tab.writer.buf and self.step_text != thinking:
            self.set_step(thinking)

    def on_live_text(self, piece):
        if self.busy and self.step_text == f"{self.job_label()} is thinking":
            self.set_step("Writing the summary")
        self.summary_tab.feed(piece)

    def on_summary(self, done):
        video, summary = done.video, done.summary
        self.cache[video.key] = video
        self.video, self.summary, self.current_style, self.summary_done = video, summary, done.style, True
        self.note_name.set(done.note_name)
        self.summaries.setdefault(video.key, {})[done.style] = summary
        self.remember(video.key, done.style, new_work=True)
        view = self.summary_tab.box.yview()[0]
        self.summary_tab.show(video, summary, done.style)
        self.summary_tab.box.yview_moveto(view)
        cut = " The summary was cut off (see the note at its end)." if summary.cut_off else ""
        if summary.notes_cut:
            cut += " Some details may be missing (see the note at its end)."
        if summary.incomplete:
            cut += " The summary may be incomplete (see the note at its end)."
        if done.translating:  # stay busy until the transcript is translated
            self.transcript_tab.show(video, translating=True)
            self.set_step("Translating the transcript into English")
        else:
            took = self.elapsed()
            self.set_busy(False)
            self.status.set(f"Done in {took}. {self.status_note}{cut} Note name: {done.note_name}")

    def on_translation_part(self, partial):
        if self.video:
            self.transcript_tab.show(self.video, partial=partial)

    def on_translation(self, value):
        key, paras, translator = value
        took = self.elapsed()
        self.set_busy(False)
        if key not in self.cache:
            return
        video = self.cache[key].replace(paras_en=paras, translated_by=translator,
                                        text_en=" ".join(text for _, text in paras))
        self.cache[key] = video
        if self.video and self.video.key == key:
            self.video = video
            self.transcript_tab.show(video)
        self.remember(key, new_work=True)
        self.status.set(f"Done in {took}. Transcript translated from {video.language}. "
                        f"Note name: {self.note_name.get()}")

    def on_translation_failed(self, problem):
        self.set_busy(False)
        if self.video:
            self.transcript_tab.show(self.video)
        self.status.set("Summary done, but the transcript couldn't be translated.")
        language = self.video.language if self.video else "video's"
        dialogs.showwarning(
            "Translation Failed",
            f"The summary is done, but the {language} transcript couldn't be translated into "
            f"English:\n\n{problem}\n\nThe Transcript tab shows the original. Click Regenerate to try again.")

    def on_ask_reset(self, _value):
        self.ask_tab.writer.reset(None)

    def on_ask_text(self, piece):
        if self.busy and self.step_text != "Writing the answer":
            self.set_step("Writing the answer")
        self.ask_tab.writer.feed(piece)

    def on_ask_done(self, value):
        key, question, answer = value
        self.qa.setdefault(key, []).append((question, answer))
        self.remember(key, new_work=True)
        took = self.elapsed()
        self.set_busy(False)
        self.ask_tab.show(self.qa[key])
        self.ask_tab.box.see("end")
        cut = (" The answer was cut off at the model's output limit." if answer.cut_off else
               " The answer may be incomplete: the connection ended early." if answer.incomplete else "")
        self.status.set(f"Answered in {took}.{cut}")
        self.ask_tab.entry.focus_set()

    def on_ask_error(self, message):
        self.set_busy(False)
        self.ask_tab.note("\n[No answer: see the error message]\n")
        self.status.set("The question couldn't be answered.")
        dialogs.showerror("Error", message)

    def on_no_transcript(self, message):
        self.set_busy(False)
        self.summary_tab.clear()
        self.status.set("No transcript available for this video.")
        dialogs.showwarning("No Transcript", message)

    def on_error(self, message):
        self.set_busy(False)  # keep any text already written
        self.status.set("Something went wrong.")
        dialogs.showerror("Error", message)

    def on_test_done(self, value):
        endpoint, models, error, claude_info = value
        self.settings.test_btn.configure(text="Test connection", state="normal")
        name = endpoint.label
        if error:
            self.status.set(f"Couldn't connect to {name}.")
            dialogs.showerror("Connection Failed", error)
        elif claude_info is not None:
            self.show_claude_result(models, claude_info)
        else:
            self.show_test_result(endpoint, models)

    def internal_error(self, kind, error):
        """A message from a job couldn't be shown: stop the job and say what happened."""
        try:
            if kind == "test_done":
                self.settings.test_btn.configure(text="Test connection", state="normal")
            elif self.busy:
                self.jobs.stop()
                self.set_busy(False)
            self.status.set("Something went wrong inside the program (see the message).")
            dialogs.showerror(
                "Unexpected Error",
                "Something went wrong inside the program while it was showing a result:\n\n"
                f"{type(error).__name__}: {error}\n\nThe details are in the log file:\n{LOG_FILE}")
        except Exception:
            log.exception("Couldn't report an error")

    # ----- Test connection results -----
    def show_test_result(self, endpoint, models):
        name, preset = endpoint.label, endpoint.preset
        if preset.get("auto_filter"):
            models = [m for m in models if m.endswith(preset["auto_filter"])]
        typed = self.settings.model.get().strip()
        suggested = [preset["model"]] if preset["model"] != DEFAULT_MODEL else []
        chat_models = [m for m in models if can_chat(m)]
        self.settings.set_models(dict.fromkeys(suggested + [DEFAULT_MODEL] + chat_models))
        if not chat_models:
            self.status.set(f"Connected, but {name} reported no chat models.")
            dialogs.showwarning(
                "No Model Found",
                f"{name} is answering at {endpoint.server}, but it didn't report a model that can "
                "write summaries.\n\nLoad a chat model, or type a model name in the Model box.")
            return
        shown = chat_models[:25]
        listing = "\n".join(f"  •  {m}" for m in shown)
        more = (f"\n  ... and {len(chat_models) - len(shown)} more (all are in the Model list)"
                if len(chat_models) > 25 else "")
        skipped = len(models) - len(chat_models)
        skipped_note = (f"\n({skipped} embedding, speech, safety or tool-call-only model{'s' if skipped > 1 else ''} "
                        "not listed: they can't write summaries.)") if skipped else ""
        if typed and typed.lower() != DEFAULT_MODEL:
            using = f"The Model box is set to: {typed}"
            if typed not in models and not (preset.get("router") and typed == preset["model"]):
                using += "\n(That name isn't in the list above; check it if summaries fail.)"
        else:
            choice = auto_choice(chat_models, preset.get("auto_filter"), preset["model"], preset.get("router"))
            using = f"With Model set to 'auto', the program uses: {choice}"
        self.status.set(f"Connected to {name}.")
        dialogs.showinfo(f"Connected to {name}",
                         f"{name} is answering at {endpoint.server}.\n\nModels:\n{listing}{more}{skipped_note}\n\n"
                         f"{using}\nYou can also pick one from the Model list.")

    def show_claude_result(self, models, info):
        self.settings.set_models(models)
        method = info.get("auth_method")
        if method in ("api_key", "api_key_helper"):
            billing = ("\n\nNote: Claude Code is signed in with an API key (Claude Console), so "
                       "summaries are billed to that account, not your Claude plan. To use your "
                       "plan, run  claude auth login  in PowerShell and sign in with your Claude account.")
        elif method == "third_party":
            billing = "\n\nNote: Claude Code is set up for a cloud provider, not your Claude plan."
        else:
            billing = "\n\nSummaries use your Claude plan and count toward the same usage limits as the Claude app."
        model = self.settings.model.get().strip() or "Claude Code's default"
        self.status.set(f"Claude Code is ready ({info.get('version', '').split(' ')[0]}).")
        dialogs.showinfo("Claude Code Is Ready",
                         f"Claude Code is installed and signed in.\n\nVersion: {info.get('version', '?')}\n"
                         f"Program: {info.get('path', '?')}\nModel: {model} (choices: {', '.join(models)})" + billing)

    # ======================================================================
    # Recent videos and styles
    # ======================================================================
    def remember(self, key, style=None, new_work=False):
        """Save what we have about a video, so it can be opened again next time. If that
        fails (disk full, folder gone), say so once: otherwise it would look kept, and isn't.
        After Clear Recent Videos, the video still on screen is kept again only when there's
        new work (a summary, an answer, a translation), not just for looking at it.
        Returns False if it couldn't be saved."""
        if not key or key not in self.cache:
            return True
        if style:
            self.last_style[key] = style
        if key in self.forgotten:
            if not new_work:
                return True
            self.forgotten.discard(key)
        if save_video(self.cache[key], self.summaries.get(key), self.qa.get(key), self.last_style.get(key)):
            return True
        if not self.save_warned:
            self.save_warned = True
            self.root.after_idle(lambda: dialogs.showwarning(
                "Recent Videos Can't Be Saved",
                f"This video couldn't be kept for Recent, because nothing could be written to\n"
                f"{history_dir()}\n\nCheck that the disk isn't full. The summary itself is fine: "
                "use Export Markdown or Copy to keep it.\n\n(This message appears once per session.)"))
        return False

    def load_saved(self, key):
        """Bring a kept video into this session. False if it isn't kept or can't be read."""
        kept = load_video(key)
        if not kept:
            return False
        self.cache[key] = kept.video
        self.summaries[key] = {**kept.summaries, **self.summaries.get(key, {})}
        if not self.qa.get(key):
            self.qa[key] = kept.questions
        if kept.style and key not in self.last_style:
            self.last_style[key] = kept.style
        return True

    def fill_recent_menu(self, menu=None):
        """The Recent button's list (or the one in the Video menu)."""
        menu = menu or self.recent_menu
        menu.delete(0, "end")
        entries = recent_videos()
        if not entries:
            menu.add_command(label="No Recent Videos Yet", state="disabled")
        short = lambda text, n: text if len(text) <= n else text[:n - 1].rstrip() + "…"
        for e in entries:
            label = short(str(e.get("title") or "Untitled video"), 70)
            if e.get("channel"):
                label += "   ·   " + short(str(e["channel"]), 30)
            menu.add_command(label=label, command=lambda k=e["key"]: self.open_recent(k))
        menu.add_separator()
        menu.add_command(label="Clear Recent Videos...", command=self.clear_recent,
                         state="normal" if entries or kept_video_files() else "disabled")

    def open_recent(self, key):
        """Show a kept video: its last summary, the transcript and the questions."""
        if self.busy:
            return
        if key not in self.cache and not self.load_saved(key):
            forget_video(key)   # its files too, not just its place in the list
            dialogs.showwarning("Couldn't Open the Video",
                                "The saved copy of this video couldn't be read, so it was removed "
                                "from the Recent list. Paste its link and click Summarize instead.")
            return
        video = self.cache[key]
        self.url.set(video.url or key)
        saved = [st for st in self.summaries.get(key, {}) if st in STYLES]
        style = next((st for st in (self.last_style.get(key), self.style.get()) if st in saved),
                     saved[0] if saved else None)
        self.status_note = self.transcript_note(video)
        if style:
            self.style.set(style)
            self.show_saved_summary(key, style)
        else:
            self.video, self.summary, self.current_style, self.summary_done = video, None, None, False
            self.summary_tab.begin(video)
            self.summary_tab.note("No summary was kept for this video. Click Summarize to write one.\n")
            self.note_name.set("")
        self.transcript_tab.show(self.video)
        self.ask_tab.show(self.qa.get(key, []))
        self.set_busy(False)
        self.tabs.select(0)
        self.remember(key)  # now the most recent
        kept = f"Summaries kept: {', '.join(saved)}. " if saved else ""
        self.status.set(f"Opened from Recent: no download and no AI. {kept}Click Regenerate for a new summary.")

    def show_saved_summary(self, key, style):
        video, summary = self.cache[key], self.summaries[key][style]
        self.video, self.summary, self.current_style, self.summary_done = video, summary, style, True
        self.summary_tab.show(video, summary, style)
        self.note_name.set(with_style_suffix(video.base_name or shorten_title(video.title), style))
        self.last_style[key] = style
        self.update_button_styles()

    def refresh_style_list(self):
        """Just before the Style list opens: mark the styles this video already has a summary
        in (kept for Recent too), e.g. "Detailed Notes  ✓"."""
        kept = self.summaries.get(self.video.key, {}) if self.video else {}
        self.style_box.configure(values=[f"{st}{KEPT_MARK}" if st in kept else st for st in STYLES])

    def on_style_selected(self):
        """Picking a style you already summarized this video in shows that summary again."""
        if self.style.get().endswith(KEPT_MARK):   # the list's mark isn't part of the name
            self.style.set(self.style.get()[:-len(KEPT_MARK)])
        key, style = (self.video.key if self.video else None), self.style.get()
        if self.busy or not key or style == self.current_style or style not in self.summaries.get(key, {}) \
                or key not in self.cache:
            return
        self.show_saved_summary(key, style)
        self.remember(key)
        self.status.set(f"This is the {style} summary you made before. Click Regenerate for a new one.")

    def clear_recent(self):
        count = len(kept_video_files())   # from the folder: a damaged index can't hide them
        if not count or not dialogs.confirm(
                "Clear Recent Videos",
                f"Delete the {count} kept video{'s' if count != 1 else ''} from this PC?\n\n"
                "Their transcripts, summaries and questions are removed. Notes you exported are not "
                "affected. This can't be undone.", f"Delete {count} video{'s' if count != 1 else ''}",
                danger=True):
            return
        forget_videos()
        # Forget them in this session too, or the next save would write them back. The video
        # on screen stays on screen, but isn't kept again unless there's new work on it.
        shown = self.video.key if self.video else None
        for kept in (self.cache, self.summaries, self.qa, self.last_style):
            for key in [k for k in kept if k != shown]:
                del kept[key]
        if shown:
            self.forgotten.add(shown)
        self.status.set("Recent videos cleared.")

    def clear_questions(self):
        if self.busy and self.jobs.kind == "ask":
            return
        key = self.video.key if self.video else None
        self.qa.pop(key, None)
        self.remember(key)
        self.ask_tab.show([])

    def styles_changed(self, select=None):
        """Called by the style editor after a save or delete."""
        apply_custom_styles(self.custom_styles)
        self.style_box.configure(values=list(STYLES))
        if select in STYLES:
            self.style.set(select)
        elif self.style.get() not in STYLES:
            self.style.set("Key Points")
        save_settings(self.current_settings())

    # ======================================================================
    # Copy and export
    # ======================================================================
    def window_markdown(self, image_ref=None, include_transcript=False, include_qa=False, image_zoom=None):
        """The Summary tab as Markdown: the same lines in the same order, with headings, bold
        text, bullets, timestamps (as links) and the thumbnail, including any edits you made.
        Optionally followed by the questions and the transcript. image_zoom (e.g. "33%") shows
        the thumbnail smaller, the way Typora does: <img ... style="zoom:33%;" />."""
        video = self.video
        url = video.url if video else ""
        title = video.title if video else "Video"
        alt = re.sub(r"[\[\]]", "", title)
        image = image_ref or (video.thumb_url if video else "")
        if image and image_zoom:
            esc = lambda v: html.escape(str(v), quote=True)
            image_md = (f'<a href="{esc(url)}"><img src="{esc(image)}" alt="{esc(alt)}" '
                        f'style="zoom:{image_zoom};" /></a>')
        else:
            image_md = f"[![{alt}]({image})]({url})" if image else ""
        if self.summary_tab.has_text():
            md = self.summary_tab.markdown(url, image_md)
        else:  # no summary yet (stopped, or still working): start with the video's details
            meta = "  ·  ".join(x for x in ((f"Published {video.date}" if video and video.date else ""),
                                           (video.channel if video else "")) if x)
            md = (f"# {escape_plain(title)}\n\n" + (f"{escape_plain(meta)}\n\n" if meta else "")
                  + (f"<{url}>\n" if url and re.fullmatch(r"https?://[^\s<>]+", url) else ""))
        if include_qa and video:
            questions = AskTab.markdown(self.qa.get(video.key, []), url, video.duration)
            if questions:
                md += f"\n## Questions\n\n{questions}\n"
        transcript = self.transcript_tab.markdown(video) if include_transcript else ""
        if transcript:
            md += f"\n## Transcript\n\n{transcript}\n"
        return md

    def copy_summary(self):
        """Copy as Markdown: the summary (if there is one), plus the note properties (YAML),
        the transcript and the questions and answers if they are ticked."""
        if not self.video and not self.summary_tab.has_text():
            self.status.set("Nothing to copy yet. Summarize a video first.")
            return
        transcript, qa = self.include_transcript.get(), self.include_qa.get()
        props = self.front_matter.get() and bool(self.video)
        md = self.window_markdown(None, transcript, qa)
        if props:
            md = front_matter(self.video, self.current_style) + md
        self.root.clipboard_clear()
        self.root.clipboard_append(md)
        has_summary = self.summary is not None or not self.video
        parts = (["the YAML properties"] if props else []) + \
            (["the summary"] if has_summary else ["the video details"]) + \
            [name for name, on in (("the transcript", transcript and "## Transcript" in md),
                                   ("the Q&A", qa and "## Questions" in md)) if on]
        joined = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
        self.status.set(f"Copied {joined} to the clipboard as Markdown.")

    def export_markdown(self):
        if not self.video or self.summary is None:
            dialogs.showinfo("Nothing to Export", "Summarize a video first.")
            return
        base = self.settings.output_dir.get().strip() or default_output_dir()
        typed = self.note_name.get().strip()
        file_name = (safe_name(typed) if typed else
                     with_style_suffix(shorten_title(self.video.title), self.current_style))
        self.note_name.set(file_name)
        target = note_path(self.video, base, file_name)
        if target.exists() and not dialogs.confirm(
                "Replace Note",
                f"A note with this name already exists:\n\n{target}\n\n"
                "Replace it? To keep both, choose Cancel, change the note name and export again.",
                "Replace note", danger=True):
            return
        transcript, qa = self.include_transcript.get(), self.include_qa.get()
        image = {}

        def make_markdown(ref):
            image["ref"] = ref   # the thumbnail's place next to the note, for the PDF too
            props = front_matter(self.video, self.current_style) if self.front_matter.get() else ""
            return props + self.window_markdown(ref, transcript, qa, image_zoom=EXPORT_THUMB_ZOOM)

        try:
            md_path = export_note(self.video, base, file_name, make_markdown)
        except OSError as e:
            dialogs.showerror("Export Failed", f"Couldn't write the note:\n\n{e}")
            return
        self.last_note = md_path
        save_settings(self.current_settings())
        saved = f"\"{md_path.name}\""
        if self.settings.save_pdf.get():
            self.status.set("Saving the PDF...")
            self.root.update_idletasks()
            if self.save_pdf(md_path, image.get("ref"), transcript, qa):
                saved += " and its PDF"
        self.status.set(f"Exported {saved}. Click Open folder to see it.")
        play_ding()  # the note is written

    def save_pdf(self, md_path, image_ref, transcript, qa):
        """The note as a PDF next to it, with bookmarks. The PDF leaves out the YAML properties
        (they're for Markdown apps). Says why if it can't be saved; the note is saved anyway."""
        pdf_path = md_path.with_suffix(".pdf")
        md = self.window_markdown(image_ref, transcript, qa)
        try:
            write_pdf(md, pdf_path, base_folder=md_path.parent, title=self.video.title,
                      author=self.video.channel or "")
            return True
        except ImportError:
            dialogs.showwarning("PDF Not Saved", PDF_MISSING)
        except OSError as e:
            dialogs.showwarning("PDF Not Saved", f"The note was saved, but not the PDF:\n\n{e}\n\n"
                                "If the PDF is open in another program, close it and export again.")
        except Exception as e:   # a problem inside the PDF library: keep the note, say what happened
            log.exception("Couldn't save the PDF %s", pdf_path)
            dialogs.showwarning("PDF Not Saved", f"The note was saved, but the PDF couldn't be made:\n\n"
                                f"{type(e).__name__}: {e}\n\nDetails are in the log file:\n{LOG_FILE}")
        return False

    def open_output_dir(self):
        folder = Path(self.settings.output_dir.get().strip() or default_output_dir()).expanduser()
        if self.last_note and self.last_note.parent.is_dir() and self.last_note.parent.parent == folder:
            folder = self.last_note.parent  # the folder of the note you just exported
        if not folder.is_dir():
            dialogs.showinfo("Folder Doesn't Exist Yet",
                             f"{folder}\n\nIt will be created the first time you export a note.")
            return
        osc.open_file(folder)

    # ======================================================================
    # Commands for the menus and shortcuts
    # ======================================================================
    def _bind_keys(self):
        """Shortcuts, with Ctrl on Windows and Linux and Cmd on macOS (conventions.py)."""
        root = self.root
        for key in ("plus", "equal", "KP_Add"):
            root.bind(f"<{osc.MOD}-{key}>", lambda _e: self.zoom_text(1))
        for key in ("minus", "KP_Subtract"):
            root.bind(f"<{osc.MOD}-{key}>", lambda _e: self.zoom_text(-1))
        root.bind(f"<{osc.MOD}-0>", lambda _e: self.zoom_text(0))
        osc.bind_shortcut(root, "f", self.open_find)
        osc.bind_shortcut(root, "s", self.export_markdown)
        osc.bind_shortcut(root, "c", self.copy_summary, shift=True)
        osc.bind_shortcut(root, "v", self.paste_link_box, shift=True)
        osc.bind_shortcut(root, "r", self.regenerate)
        osc.bind_shortcut(root, "l", self.focus_link)
        osc.bind_shortcut(root, "comma", self.open_settings)
        # Ctrl+Enter summarizes, except while typing in a text box (where Enter is a new line)
        osc.bind_shortcut(root, "Return", lambda: None if isinstance(root.focus_get(), tk.Text) else self.start())
        for number in range(3):
            root.bind(f"<{osc.MOD}-Key-{number + 1}>", lambda _e, n=number: self.select_tab(n))
        if not osc.IS_WIN:   # Windows closes with Alt+F4, which the system handles
            osc.bind_shortcut(root, "q", self.on_close)
        root.bind("<F1>", lambda _e: self.open_readme())
        install_edit_menus(root)   # right-click in text boxes and fields
        root.bind("<Escape>", lambda _e: self.stop())

    def focus_link(self):
        self.link_entry.focus_set()
        self.link_entry.select_range(0, "end")

    def paste_link_box(self):
        """Paste the link from the clipboard into the link box (the empty Summary tab's button too)."""
        self.paste()
        self.focus_link()

    def select_tab(self, index):
        """Ctrl+1, 2, 3: Summary, Transcript, Ask video (with the keyboard in the question box)."""
        self.tabs.select(index)
        if index == 2:
            self.ask_tab.entry.focus_set()

    def open_settings(self):
        """Settings (Ctrl+, or Cmd+,): show the Settings card and put the keyboard on its first box."""
        self.show_settings(True)
        self.settings.service_box.focus_set()

    def edit_styles(self):
        StyleEditor(self)

    def check_setup(self):
        """Help > Check Setup: the --doctor checks, in the background (they run other programs)."""
        self.status.set("Checking the setup (Python, yt-dlp, the JavaScript runtime, fpdf2, Claude Code)...")
        self.jobs.start_side_job(run_doctor)

    def on_doctor_done(self, results):
        failed = [r for r in results if r[0] == "FAIL"]
        lines = []
        for status, what, details in results:
            mark = {"OK": "✓", "WARN": "!", "FAIL": "✗"}.get(status, "·")
            lines.append(f"{mark}  {status}  {what}")
            lines += [f"      {line}" for line in details.splitlines()]
        self.status.set("Setup checked: " + ("something needs fixing (see the message)." if failed else
                                             "everything the program needs is there."))
        show = dialogs.showerror if failed else dialogs.showinfo
        show("Check Setup", "\n".join(lines))

    def show_about(self):
        dialogs.showinfo(f"About {APP_NAME.split(' v')[0]}",
                         f"{APP_NAME}\n\nSummarizes YouTube and Rumble videos from their captions with the "
                         "AI you choose, and saves the result as a Markdown note.\n\n"
                         f"Settings, recent videos and the log are kept in:\n{LOG_FILE.parent}\n\n"
                         "MIT License. Built on yt-dlp, curl_cffi, Pillow and fpdf2; the window uses Tkinter.")

    def open_readme(self):
        readme = program_folder() / "README.md"
        if readme.is_file():
            osc.open_file(readme)
        else:
            dialogs.showinfo("Read Me", f"The README isn't next to the program ({readme}). It comes with "
                                        "the program's download.")

    def open_log(self):
        if LOG_FILE.is_file():
            osc.open_file(LOG_FILE)
        else:
            dialogs.showinfo("Log File", f"There's no log file yet. It will be kept here:\n{LOG_FILE}")

    def on_close(self):
        if self.busy and self.jobs.token is not None:
            # stop the job: this also ends a Claude Code process, which would otherwise go on
            # writing (and using your plan) after the window is gone
            self.jobs.token.cancel()
        if self.save_job:
            self.root.after_cancel(self.save_job)
            self.save_job = None
        save_settings(self.current_settings())
        self.root.destroy()
