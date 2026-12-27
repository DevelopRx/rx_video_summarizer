"""The main window. It lays out the parts (the link and style rows, the Settings panel, the
three tabs and the export row), keeps the program's state, and starts jobs. Jobs run in the
background (jobs.py) and send messages; each kind of message has a handler method here
(see self.handlers), and only those handlers, on the window's thread, change the state."""
import logging
import re
import sqlite3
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
    numbered_note,
    play_ding,
    same_file,
    safe_name,
    shorten_title,
    summary_date,
    thumbnail_markdown,
    transcript_link,
    transcript_name,
    video_meta,
    write_transcript,
)
from .. import library
from ..history import (
    choice_setting,
    history_dir,
    int_setting,
    load_settings,
    save_settings,
)
from ..links import clean_link, is_video_link, url_at, video_key
from ..messages import NOT_A_VIDEO_LINK, PDF_MISSING
from ..models import Answer, QuestionRequest, SummaryRequest
from ..pdf_export import write_pdf
from .. import shownotes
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
from .jobs import JobRunner, run_doctor, run_question, run_rebuild, run_summary, run_test
from ..library_import import SECTIONS_MARK, needs_mark, new_notes, notes_for_video, summary_from_markdown
from .library_window import LibraryWindow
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


EDIT_STYLES = "Edit styles..."   # the last line of the Style list: opens the style editor (0.81)
NOTES_EDITED = ""   # in App.edited, in place of a style: the video's show notes were edited
QA_EDITED = "?"     # the same for its questions and answers (0.87)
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
        self.unexported = set()   # (video key, style) of summaries written but not exported yet
        self.edited = set()       # (video key, style) of summaries you edited and didn't export yet
        self.asked = set()        # video keys with new questions and answers you didn't export yet
        self.shown_before = None  # (video key, style) shown when a summary job started, if it fails
        self.note_paths = {}      # video key -> {style: path of its exported note}
        self.rebuilding = False
        self.library_window = None   # the Library window, when open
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
        self.save_warned = False   # warned once that the library can't be written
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
            "rebuild_progress": self.on_rebuild_progress, "rebuild_done": self.on_rebuild_done,
        }
        self.jobs = JobRunner(root, self.handlers, self.internal_error)

        root.title(APP_NAME)
        set_window_icon(root)
        saved = load_settings()
        self._size_window(saved)
        # the look: the system's font at the guide's sizes, and the colors for light or dark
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
        for var in (*self.settings.variables(), self.style, self.include_qa,
                    self.include_show_notes, self.settings_open, self.larger_ui, self.appearance):
            var.trace_add("write", lambda *_: self.schedule_save())
        for var in (self.settings.service, self.settings.model, self.settings.context):
            var.trace_add("write", lambda *_: self.update_settings_summary())
        root.after(400, self.first_run_library)

    # ======================================================================
    # Building the window
    # ======================================================================
    def _size_window(self, saved):
        """The size and place the window had last time, if it's still on the screen; otherwise
        a size for the screen and the display scaling (125%, 150%, ...), centered."""
        root = self.root
        scale = max(1.0, root.winfo_fpixels("1i") / 96)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.minsize(min(int(980 * scale), sw), min(int(600 * scale), sh))   # every control keeps room
        place = re.fullmatch(r"(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)", str(saved.get("window") or ""))
        if place:
            # past the left or top edge, Tk writes "+-7" (0.89: the program didn't start again)
            w, h, x, y = (int(v.replace("+-", "-")) for v in place.groups())
            if w <= sw and h <= sh and -w // 2 < x < sw - 100 and 0 <= y < sh - 100:
                root.geometry(f"{w}x{h}+{x}+{y}")   # ("-7" would be 7 pixels from the right)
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
        for name in ("bold", "heading", "title", "italic", "bold_italic", "heading_italic"):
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
        self.settings.on_folder = lambda folder: self.root.after_idle(lambda: self.offer_rescan(folder))
        tabs = self.tabs = ttk.Notebook(main, style="App.TNotebook")
        tabs.grid(row=2, column=0, sticky="nsew", pady=(SPACE.md, 0))
        main.rowconfigure(2, weight=1)
        self.summary_tab = SummaryTab(tabs, self.fonts, self.video_length, self.open_video_at, self.open_video,
                                      on_paste=self.paste_link_box, on_done=self.finish_edit,
                                      on_cancel=self.cancel_edit,
                                      on_day=lambda day: self.transcript_tab.set_day(day))
        self.transcript_tab = TranscriptTab(tabs, self.fonts, self.video_length, self.open_video_at,
                                            find_key=osc.accel("F"), on_open_video=self.open_video)
        self.ask_tab = AskTab(tabs, self.fonts, self.video_length, self.open_video_at, self.ask, self.clear_questions,
                              on_edit=self.edit_questions, on_done=self.finish_questions,
                              on_cancel=self.cancel_questions)
        tabs.add(self.summary_tab.frame, text="Summary")
        tabs.add(self.transcript_tab.frame, text="Transcript")
        tabs.add(self.ask_tab.frame, text="Ask video")
        for box in (self.summary_tab.box, self.summary_tab.editor.box, self.transcript_tab.box, self.ask_tab.box,
                    self.ask_tab.editor.box):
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
        self.recent_menu = tk.Menu(self.recent_btn, tearoff=0, font="AppMenu", postcommand=self.fill_recent_menu)
        self.recent_btn["menu"] = self.recent_menu
        self.recent_btn.pack(side="left")
        Tooltip(self.recent_btn, "Open a video you summarized before, with its transcript, summaries "
                                 "and questions. No new download, no AI.")
        self.library_btn = ttk.Button(buttons, text="Library", command=self.search_library)
        self.library_btn.pack(side="left", padx=(SPACE.xs, 0))
        Tooltip(self.library_btn, "Find any video you exported: search, filter and sort them all "
                                  f"({osc.accel('K')}).")
        self.paste_btn = ttk.Button(buttons, text="Paste", command=self.paste)
        self.paste_btn.pack(side="left", padx=(SPACE.xs, 0))
        Tooltip(self.paste_btn, "Paste the link from the clipboard, without its tracking and playlist extras "
                                f"({osc.accel('V', shift=True)}). Bold when the clipboard holds a YouTube "
                                "or Rumble link.")
        self.clear_btn = ttk.Button(buttons, text="Clear", command=self.clear_window)
        self.clear_btn.pack(side="left", padx=(SPACE.xs, 0))
        Tooltip(self.clear_btn, "Empty the link box and the three tabs, to start with another video. Your "
                                "notes and your library stay as they are.")
        self.go_btn = ttk.Button(buttons, text="Summarize", command=self.start, style="Accent.TButton", width=12)
        self.go_btn.pack(side="left", padx=(SPACE.xs, 0))
        Tooltip(self.go_btn, "Download the captions, again if the video is already here, and write the "
                             "summary (Enter in the link box). Regenerate uses the transcript you have.")
        self.stop_btn = ttk.Button(buttons, text="Stop", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=(SPACE.xs, 0))
        Tooltip(self.stop_btn, "Stop what's running (Esc). Text written so far stays.")

        row = ttk.Frame(head)
        ttk.Label(head, text="Style").grid(row=1, column=0, sticky="w", padx=(0, SPACE.sm), pady=(SPACE.xs, 0))
        row.grid(row=1, column=1, columnspan=2, sticky="ew", pady=(SPACE.xs, 0))
        saved_styles = saved.get("custom_styles")
        self.custom_styles = ([st for st in saved_styles if isinstance(st, dict)]
                              if isinstance(saved_styles, list) else [])
        apply_custom_styles(self.custom_styles)
        self.style = tk.StringVar(value=choice_setting(saved.get("style"), STYLES, "Key Points"))
        self.style_box = ttk.Combobox(row, textvariable=self.style, values=[*STYLES, EDIT_STYLES], state="readonly", width=20,
                                      postcommand=self.refresh_style_list)
        self.style_box.pack(side="left")
        self.style_box.bind("<<ComboboxSelected>>", lambda _e: self.on_style_selected())
        Tooltip(self.style_box, "How the summary is written. The last line, Edit styles..., is for adding "
                                "your own styles, with your own instructions for the AI.")
        self.style_before = self.style.get()   # back to it after Edit styles...
        self.style_list_open = False
        self.style.trace_add("write", self.remember_style)
        self.watch_style_list()
        self.regen_btn = ttk.Button(row, text="Regenerate", command=self.regenerate, state="disabled")
        self.regen_btn.pack(side="left", padx=(SPACE.xs, 0))
        Tooltip(self.regen_btn, "Write the chosen style again from the same transcript, without downloading "
                                f"it again ({osc.accel('R')}).")
        self.edit_btn = ttk.Button(row, text="Edit summary", command=self.edit_summary, state="disabled")
        self.edit_btn.pack(side="left", padx=(SPACE.xs, 0))
        Tooltip(self.edit_btn, "Change the summary yourself, and the show notes if they're included "
                               f"({osc.accel('E')}). Export Markdown then saves it as you left it.")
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
        are packed first so a narrow window can't push them out. (Every note has its properties,
        and the transcript has a file of its own, so neither has a checkbox since 0.70.)"""
        row = ttk.Frame(main)
        row.grid(row=3, column=0, sticky="ew", pady=(SPACE.sm, 0))
        open_btn = ttk.Button(row, text="Open folder", command=self.open_output_dir, style="Subtle.TButton")
        open_btn.pack(side="right", padx=(SPACE.xs, 0))
        Tooltip(open_btn, "Open the folder of the note you just exported (or the output folder).")
        export_btn = ttk.Button(row, text="Export Markdown", command=self.export_markdown)
        export_btn.pack(side="right")
        Tooltip(export_btn, f"Save the note as a Markdown file ({osc.accel('S')}), with the video's "
                            "transcript in a file of its own, add it to your library, and save a PDF "
                            "too if Also save PDF is checked.")
        copy_btn = ttk.Button(row, text="Copy", command=self.copy_summary)
        copy_btn.pack(side="right", padx=(0, SPACE.xs))
        Tooltip(copy_btn, f"Copy the note to the clipboard as Markdown, with what's checked "
                          f"({osc.accel('C', shift=True)}).")
        self.include_qa = tk.BooleanVar(value=bool(saved.get("include_qa", True)))
        ttk.Checkbutton(row, text="Q&A", variable=self.include_qa).pack(side="right", padx=(0, SPACE.md))
        self.include_show_notes = tk.BooleanVar(value=bool(saved.get("include_show_notes", True)))
        notes_check = ttk.Checkbutton(row, text="Show notes", variable=self.include_show_notes)
        notes_check.pack(side="right", padx=(0, SPACE.sm))
        Tooltip(notes_check, "Add the video's whole description, its links clickable. Edit summary "
                             "lets you take out what you don't want.")
        ttk.Label(row, text="Include", style="Muted.TLabel").pack(side="right", padx=(SPACE.lg, SPACE.sm))
        ttk.Label(row, text="Note name").pack(side="left")
        self.note_name = tk.StringVar()
        # filled in by the program: gray like a filled-in field, white while you edit it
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
                "include_qa": bool(self.include_qa.get()),
                "include_show_notes": bool(self.include_show_notes.get()),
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
                                    ("title", 5, "bold"), ("code", -1, "normal"),
                                    ("italic", 0, "normal"), ("bold_italic", 0, "bold"),
                                    ("heading_italic", 2, "bold")):
            self.fonts[name].configure(size=size + extra, weight=weight,
                                       slant="italic" if name.endswith("italic") else "roman")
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
        key = video_key(clean_link(text))
        shown = self.video.key if self.video else self.transcript_tab.key
        if key != shown and self.has_edits():   # your own work isn't cleared by a pasted link
            self.status.set("What you edited isn't exported yet, so it stays here. Export it first, "
                            "or click Summarize to go on with the new link.")
            return
        if (shown is not None or self.summary_tab.has_text()) and key != shown:
            self.clear_video()
        if key != shown:
            self.say_if_in_library(key)

    def say_if_in_library(self, key):
        """A link to a video you exported before: say so, and when (it opens from the library,
        with no download)."""
        try:
            styles = library.exported_styles(key)
        except (sqlite3.Error, OSError):
            return
        if styles:
            names = ", ".join(st for st, _day in styles)
            day = summary_date(styles[0][1]).removeprefix("Summarized ") or styles[0][1]
            self.status.set(f"Already in your library ({names}, exported {day}). Open it from "
                            "Recent Videos or the Library window (Ctrl+K).")

    def clear_video(self):
        self.video = self.summary = self.current_style = None
        self.summary_done = False
        self.note_name.set("")
        self.summary_tab.clear()
        self.transcript_tab.clear()
        self.ask_tab.show([])
        self.status.set("New link: click Summarize.")
        self.set_busy(False)

    def clear_window(self):
        """Clear (0.87): an empty link box and empty tabs. Asks first if that would lose a summary
        or edits you didn't export; what's in the library and the notes isn't touched."""
        if self.busy:
            return
        self.finish_edit()
        key = self.video.key if self.video else None
        if key and any(k == key for k, _st in self.unexported | self.edited):
            if not dialogs.confirm(
                    "Clear Without Exporting", f"\"{self.video.title}\" has a summary or changes you haven't "
                    "exported. Clearing loses them.\n\nTo keep them, choose Cancel and click Export "
                    "Markdown first.", "Clear without exporting", danger=True):
                return
            for kept in (self.unexported, self.edited):
                kept.difference_update([item for item in kept if item[0] == key])
            for kept in (self.cache, self.summaries, self.qa, self.last_style, self.note_paths):
                kept.pop(key, None)   # the library still has what you exported
            self.asked.discard(key)
        self.url.set("")
        self.ask_tab.question.set("")
        self.clear_video()
        self.tabs.select(0)
        self.link_entry.focus_set()
        self.status.set("Cleared. Paste a YouTube or Rumble link and click Summarize.")

    @staticmethod
    def transcript_note(video):
        """Short description for the status bar, e.g. 'Transcript: German (auto-generated captions)'."""
        if not video.language and not video.source:   # brought in from a note: not known
            return "Transcript from your notes."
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
        if not self.ask_if_in_library(video_key(url)):
            return
        if not self.leave_edits(video_key(url), self.style.get()):
            return
        self.run_job(url, video_key(url), TEMPERATURE, reload=True)

    def ask_if_in_library(self, key):
        """Summarize with the link of a video you exported before (found by its ID, whatever its
        notes are called): ask first. Open it from the library (no download, no AI), summarize
        it again, or cancel. True to go on summarizing. Not asked for the video on screen:
        choosing another style for it and clicking Summarize is what you meant."""
        if self.busy or (self.video and self.video.key == key):
            return True
        try:
            brief = library.kept_brief(key)
        except (sqlite3.Error, OSError) as e:
            self.library_failed(e)
            return True
        if not brief:
            return True
        title, styles = brief
        style = self.style.get()
        kept = "\n".join(f"  {st}, exported {summary_date(day).removeprefix('Summarized ') or day or 'earlier'}"
                         for st, day in styles)
        again = (f"Summarize again writes a new {style} summary; exporting it replaces the "
                 f"{style} note." if style in dict(styles) else
                 f"Summarize again writes a {style} summary, which it doesn't have yet.")
        answer = dialogs.confirm(
            "Already in Your Library",
            f"\"{title}\" is already in your library:\n\n{kept}\n\nOpen it to see what you "
            f"exported, with no download and no AI. Summarize again downloads the transcript again. {again}",
            "Open from library", default="action", other=("Summarize again", "again"))
        if answer is True:
            self.open_recent(key)
        return answer == "again"

    def regenerate(self):
        """Write the chosen style again from the transcript already here, without downloading it
        (it is downloaded only if there is none: a video brought in from an old note)."""
        if self.busy:
            return
        if self.video and self.video.key in self.cache and self.leave_edits(self.video.key, self.style.get()):
            self.run_job(self.video.url, self.video.key, REGEN_TEMPERATURE)

    # ----- editing the summary (0.80) -----
    def edit_summary(self):
        """Edit summary (Ctrl+E): the Summary tab becomes an editor for the summary shown."""
        if self.busy or self.summary_tab.editing or not self.video or self.summary is None or not self.summary_done:
            return
        self.tabs.select(0)
        included = self.include_show_notes.get()
        self.summary_tab.edit(self.summary_tab.full_text(self.video, self.summary, self.current_style),
                              shownotes.shown_text(self.video, self.summary_tab.chapters_shown) if included else None)
        self.update_button_styles()
        self.status.set("Editing the summary. Click Done to keep your changes, or Cancel to drop them. "
                        + ("The show notes are under the summary." if included else
                           "To edit the show notes too, check Show notes first."))

    def finish_edit(self):
        """Done: keep the edited summary and go back to reading. Copy, Export and anything that
        shows another summary do this first, so an edit is never lost on the way (nor one of the
        questions and answers)."""
        self.finish_questions()
        tab = self.summary_tab
        if not tab.editing:
            return
        (text, notes), changed = tab.editor.parts(), tab.editor.changed()
        tab.stop_editing()
        key, style = self.video.key, self.current_style
        before = "\n".join(line.rstrip() for line in
                           tab.full_text(self.video, self.summary, style).split("\n")).strip("\n")
        new_text = bool(text) and text != before
        new_notes = notes is not None and notes != "\n".join(
            line.rstrip() for line in shownotes.shown_text(self.video, tab.chapters_shown).split("\n")).strip("\n")
        if changed and (new_text or new_notes):
            if new_text:
                self.summary = self.summary.replace(text=text, edited=True)
                self.summaries.setdefault(key, {})[style] = self.summary
                self.edited.add((key, style))
            if new_notes:   # the video's, so for all its styles
                self.video = self.cache[key] = self.video.replace(show_notes=notes)
                self.edited.add((key, NOTES_EDITED))
            self.unexported.add((key, style))
            tab.show(self.video, self.summary, style)
            self.status.set("Your changes are kept. Export Markdown saves them in the note and your library.")
        elif changed and not text:
            self.status.set("Nothing was left of the summary, so it stays as it was.")
        else:
            self.status.set("The summary wasn't changed.")
        self.update_button_styles()

    def restore_show_notes(self):
        """Edit > Restore Original Show Notes: the video's description again, instead of your version."""
        self.finish_edit()
        if self.busy or not self.video or self.video.show_notes is None:
            self.status.set("The show notes are the original ones." if self.video else "There's no video open.")
            return
        if not dialogs.confirm("Restore Show Notes", "Replace the show notes you edited with the video's "
                               "original description?", "Restore", danger=True):
            return
        key = self.video.key
        self.video = self.cache[key] = self.video.replace(show_notes=None)
        self.edited.add((key, NOTES_EDITED))   # (not exported yet)
        if self.summary is not None:
            self.unexported.add((key, self.current_style))
            self.summary_tab.show(self.video, self.summary, self.current_style)
        self.status.set("The original show notes are back. Export Markdown saves them in the note.")

    def cancel_edit(self):
        """Cancel: back to the summary as it was, after a question if something was changed."""
        tab = self.summary_tab
        if not tab.editing:
            return
        if tab.editor.changed() and not dialogs.confirm(
                "Discard Changes", "Discard the changes you made to the summary since you clicked "
                "Edit summary?", "Discard changes", danger=True):
            tab.editor.box.focus_set()
            return
        tab.stop_editing()
        self.update_button_styles()
        self.status.set("The summary is as it was before you edited it.")

    # ----- editing the questions and answers (0.87) -----
    def edit_shown(self):
        """Ctrl+E: edit what's in the tab in front (the summary, unless it's Ask video)."""
        if self.tabs.index("current") == 2:
            self.edit_questions()
        else:
            self.edit_summary()

    def edit_questions(self):
        """Edit Q&A: the Ask video tab becomes an editor for the questions and answers."""
        history = self.qa.get(self.video.key) if self.video else None
        if self.busy or self.ask_tab.editing or not history:
            return
        self.tabs.select(2)
        self.ask_tab.edit(history)
        self.update_button_styles()
        self.status.set("Editing the questions and answers. Each question is a line like **Q: this**, with its "
                        "answer under it. Click Done to keep your changes, or Cancel to drop them.")

    def finish_questions(self):
        """Done on the Ask video tab: keep the questions and answers as you left them."""
        tab = self.ask_tab
        if not tab.editing:
            return
        text, changed = tab.editor.text(), tab.editor.changed()
        tab.stop_editing()
        key = self.video.key
        history = self.qa.get(key, [])
        edited = tab.edited_history(text, history) if changed else history
        if [(q, a.text) for q, a in edited] != [(q, a.text) for q, a in tab.edited_history(tab.edit_text(history), history)]:
            self.qa[key] = edited
            self.edited.add((key, QA_EDITED))
            if self.summary is not None:
                self.unexported.add((key, self.current_style))
            tab.show(edited)
            self.status.set("Your changes are kept. Export Markdown saves them in the note and your library"
                            + ("." if self.include_qa.get() else ", if you check Q&A."))
        else:
            self.status.set("The questions and answers weren't changed.")
        self.update_button_styles()

    def cancel_questions(self):
        """Cancel on the Ask video tab, after a question if something was changed."""
        tab = self.ask_tab
        if not tab.editing:
            return
        if tab.editor.changed() and not dialogs.confirm(
                "Discard Changes", "Discard the changes you made to the questions and answers since you "
                "clicked Edit Q&A?", "Discard changes", danger=True):
            tab.editor.box.focus_set()
            return
        tab.stop_editing()
        self.update_button_styles()
        self.status.set("The questions and answers are as they were before you edited them.")

    def has_edits(self):
        """True while the video shown is being edited, or has edits that aren't exported."""
        return self.summary_tab.editing or self.ask_tab.editing or bool(self.video and any(key == self.video.key for key, _st in self.edited))

    def leave_edits(self, key, style):
        """Before a new summary of video key in style (style None: another video is opened): if
        that would replace or leave a summary you edited and didn't export, ask. True to go on."""
        self.finish_edit()
        shown = self.video.key if self.video else None
        if (key, style) in self.edited:
            what = f"You edited the {style} summary and haven't exported it. A new one replaces it."
        elif shown and shown != key and any(k == shown for k, _st in self.edited):
            own = "the questions and answers" if {st for k, st in self.edited if k == shown} == {QA_EDITED} \
                else "a summary"
            what = (f"You edited {own} of \"{self.video.title}\" and haven't exported it. Going on to "
                    "another video leaves it behind.")
        else:
            return True
        return bool(dialogs.confirm("Edits Not Exported", f"{what}\n\nTo keep your edits, choose Cancel and "
                                    "click Export Markdown first.", "Continue without exporting", danger=True))

    def run_job(self, url, key, temperature, reload=False):
        """Start a summary. reload (Summarize): download the transcript again, even if the video is
        already here. Otherwise (Regenerate) the transcript that's here is used."""
        if self.busy or self.settings.key_missing():
            return
        if key not in self.cache:
            self.load_saved(key)  # a video from the library: its notes' name, summaries and questions
        cached = self.cache.get(key)
        name_hint = previous = None
        if cached is not None and reload:
            name_hint, previous, cached = cached.base_name, cached, None
        elif cached is not None and not cached.text:
            name_hint = cached.base_name   # its notes' name, not a new one from the AI
            cached = None   # brought in from an old note without its transcript: download it
        if self.video and self.video.key == key and self.note_name.get().strip():
            name_hint = strip_style_suffix(self.note_name.get())  # keep a name you edited
        previous_key = self.video.key if self.video else None
        self.shown_before = (previous_key, self.current_style) if self.summary is not None else None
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
                                 temperature=temperature, name_hint=name_hint, cached=cached,
                                 previous=previous, translate=self.settings.translate.get())
        self.job_key, self.job_service = key, endpoint.label
        self.jobs.start("summary", run_summary, request, dict(self.ctx_cache))
        self.set_busy(True)

    def restore_shown(self):
        """The job ended before it brought a transcript (stopped, no network, no captions): the video
        as it was before is still here, so show it again. True if there was one."""
        key = self.job_key
        if self.video is not None or key not in self.cache:
            return False
        shown_key, style = self.shown_before or (None, None)
        kept = self.summaries.get(key, {})
        if shown_key != key or style not in kept:
            style = self.last_style.get(key) if self.last_style.get(key) in kept else next(iter(kept), None)
        if style:
            self.show_saved_summary(key, style)
        else:
            self.video = self.cache[key]
            self.summary_tab.begin(self.video)
        self.transcript_tab.show(self.video)
        self.ask_tab.show(self.qa.get(key, []))
        return True

    def ask(self):
        if self.busy or not self.video or not self.video.text or not self.ask_tab.question.get().strip():
            return
        if self.settings.key_missing():
            return
        self.finish_questions()   # the new one goes under them, as you left them
        question = self.ask_tab.take_question()
        key = self.video.key
        self.ask_tab.start_answer(question)
        endpoint = self.settings.endpoint()
        request = QuestionRequest(video=self.video, question=question, history=tuple(self.qa.get(key, [])),
                                  endpoint=endpoint, summary=self.summary.text if self.summary else "",
                                  translate=self.settings.translate.get())
        self.job_key, self.job_service = key, endpoint.label
        self.jobs.start("ask", run_question, request, dict(self.ctx_cache))
        self.set_busy(True)

    def stop(self):
        """Stop the running job. Text written so far stays on screen."""
        if not self.busy:
            return
        self.jobs.stop()
        took = self.elapsed()
        kind = self.jobs.kind
        if kind == "summary" and self.restore_shown():   # stopped before the download was done
            self.set_busy(False)
            self.status.set(f"Stopped after {took}. The transcript you had is still here: Regenerate uses it.")
            return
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
            self.clear_btn.configure(state="disabled")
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
            self.clear_btn.configure(state="normal")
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
        self.edit_btn.configure(state="normal" if done and not self.summary_tab.editing else "disabled")
        asked = bool(self.video and self.qa.get(self.video.key)) and not self.busy
        self.ask_tab.edit_btn.configure(state="normal" if asked and not self.ask_tab.editing else "disabled")
        if hasattr(self, "menus"):
            self.menus.update_state()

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
        kept = self.export_target(video, done.style, search_folder=False)[0]
        if kept:   # the video already has notes: show the name the note will really get
            self.note_name.set(kept.stem)
        self.summaries.setdefault(video.key, {})[done.style] = summary
        self.last_style[video.key] = done.style
        self.unexported.add((video.key, done.style))   # kept only once it's exported
        self.edited.discard((video.key, done.style))   # (you agreed to replace it)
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
        self.asked.add(key)   # in no note or library until you export with Q&A checked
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

    KEPT_TRANSCRIPT = "\n\nThe transcript you had is still here: Regenerate uses it, without a download."

    def on_no_transcript(self, message):
        restored = self.restore_shown()
        self.set_busy(False)
        if restored:
            message += self.KEPT_TRANSCRIPT
        else:
            self.summary_tab.clear()
        self.status.set("No transcript available for this video.")
        dialogs.showwarning("No Transcript", message)

    def on_error(self, message):
        if self.jobs.kind == "summary" and self.restore_shown() and self.video.text:
            message += self.KEPT_TRANSCRIPT
        self.set_busy(False)  # keep any text already written
        self.status.set("Something went wrong.")
        dialogs.showerror("Error", message)

    def on_test_done(self, value):
        endpoint, models, error = value
        self.settings.test_btn.configure(text="Test connection", state="normal")
        name = endpoint.label
        if error:
            self.status.set(f"Couldn't connect to {name}.")
            dialogs.showerror("Connection Failed", error)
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

    # ======================================================================
    # Recent videos and styles
    # ======================================================================
    def library_failed(self, error):
        """The library couldn't be read or written: say so once a session (the notes are fine)."""
        log.warning("Library problem", exc_info=error)
        if not self.save_warned:
            self.save_warned = True
            self.root.after_idle(lambda: dialogs.showwarning(
                "Library Problem",
                f"The library couldn't be used:\n\n{error}\n\nIt is kept in\n{library.db_path()}\n\n"
                "Your notes are fine. If this keeps happening, use File > Rebuild Library from Folder."
                "\n\n(This message appears once per session.)"))

    def load_saved(self, key):
        """Bring a video from the library into this session. False if it isn't there."""
        try:
            kept = library.load(key)
        except (sqlite3.Error, OSError) as e:
            self.library_failed(e)
            return False
        if not kept:
            return False
        video = kept.video
        if (key, NOTES_EDITED) in self.edited and key in self.cache:   # edited, not exported yet
            video = video.replace(show_notes=self.cache[key].show_notes)
        self.cache[key] = video
        self.summaries[key] = {**kept.summaries, **self.summaries.get(key, {})}
        self.note_paths[key] = kept.paths
        if not self.qa.get(key):
            self.qa[key] = kept.questions
        if kept.style and key not in self.last_style:
            self.last_style[key] = kept.style
        return True

    def fill_recent_menu(self, menu=None):
        """The Recent button's list (or the one in the Video menu): the last videos opened or
        exported, from the library."""
        menu = menu or self.recent_menu
        menu.delete(0, "end")
        try:
            entries = library.recent()
        except (sqlite3.Error, OSError) as e:
            entries = []
            self.library_failed(e)
        if not entries:
            menu.add_command(label="No Videos in Your Library Yet" if not self.rebuilding
                             else "Building Your Library...", state="disabled")
        short = lambda text, n: text if len(text) <= n else text[:n - 1].rstrip() + "…"
        for e in entries:
            label = short(str(e.get("title") or "Untitled video"), 70)
            if e.get("channel"):
                label += "   ·   " + short(str(e["channel"]), 30)
            menu.add_command(label=label, command=lambda k=e["key"]: self.open_recent(k))
        menu.add_separator()
        menu.add_command(label="Library...", command=self.search_library)

    def open_recent(self, key):
        """Show a video from the library: the summary exported last, the transcript and the
        questions. No download, no AI."""
        if self.busy or not self.leave_edits(key, None):
            return
        if not self.load_saved(key):
            if key not in self.cache:
                dialogs.showwarning("Couldn't Open the Video",
                                    "This video isn't in the library any more. Paste its link and "
                                    "click Summarize instead.")
                return
        video = self.cache[key]
        self.url.set(video.url or key)
        saved = list(self.summaries.get(key, {}))
        style = next((st for st in (self.last_style.get(key), self.style.get()) if st in saved),
                     saved[0] if saved else None)
        self.status_note = self.transcript_note(video) if video.text else \
            "No transcript was kept (the note had none): Regenerate downloads it."

        if style:
            if style in STYLES:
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
        try:
            library.touch(key)   # now the most recent
        except (sqlite3.Error, OSError) as e:
            self.library_failed(e)
        kept = f"Summaries kept: {', '.join(saved)}. " if saved else ""
        self.status.set(f"Opened from your library: no download and no AI. {kept}{self.status_note} "
                        "Click Regenerate for a new summary.")

    def show_saved_summary(self, key, style):
        self.finish_edit()
        video, summary = self.cache[key], self.summaries[key][style]
        self.video, self.summary, self.current_style, self.summary_done = video, summary, style, True
        self.summary_tab.show(video, summary, style)
        path = self.note_paths.get(key, {}).get(style)
        if style not in STYLES and path:   # e.g. "Unknown style", from an old note's name
            self.note_name.set(Path(path).stem)
        else:
            self.note_name.set(with_style_suffix(video.base_name or shorten_title(video.title), style))
        self.last_style[key] = style
        self.update_button_styles()

    def refresh_style_list(self):
        """Just before the Style list opens: mark the styles this video already has a summary
        in (kept for Recent too), e.g. "Detailed Notes  ✓"."""
        kept = self.summaries.get(self.video.key, {}) if self.video else {}
        self.style_box.configure(values=[f"{st}{KEPT_MARK}" if st in kept else st for st in STYLES] + [EDIT_STYLES])
        self.style_list_open = True

    def remember_style(self, *_args):
        """The style as it is now, however it was set: Edit styles... goes back to it."""
        if self.style.get() in STYLES:
            self.style_before = self.style.get()

    def watch_style_list(self):
        """Note when the Style list closes, also with Esc and nothing picked (0.82)."""
        def closed():
            self.style_list_open = False
        try:   # Tk has no public way to the list's own window
            popdown = self.root.tk.call("ttk::combobox::PopdownWindow", self.style_box)
            # when idle: a line that was picked is reported first
            self.root.tk.call("bind", popdown, "<Unmap>",
                              self.root.register(lambda: self.root.after_idle(closed)))
        except tk.TclError:
            log.debug("Couldn't watch the Style list", exc_info=True)

    def on_style_selected(self):
        """Picking a style you already summarized this video in shows that summary again.
        Edit styles... opens the style editor, and the style stays as it was; reached with the
        mouse wheel or the arrow keys, without opening the list, it does nothing."""
        picked, self.style_list_open = self.style_list_open, False
        if self.style.get() == EDIT_STYLES:
            self.style.set(self.style_before if self.style_before in STYLES else "Key Points")
            if picked:
                self.root.after_idle(self.edit_styles)
            return
        if self.style.get().endswith(KEPT_MARK):   # the list's mark isn't part of the name
            self.style.set(self.style.get()[:-len(KEPT_MARK)])
        key, style = (self.video.key if self.video else None), self.style.get()
        if self.busy or not key or style == self.current_style or style not in self.summaries.get(key, {}) \
                or key not in self.cache:
            return
        self.show_saved_summary(key, style)
        self.status.set(f"This is the {style} summary you made before. Click Regenerate for a new one.")

    def remove_from_library(self, key=None, parent=None):
        """Take a video out of the library: the one on screen, or key (from the Library window).
        Its notes on disk are not touched. True if it was removed."""
        key = key or (self.video.key if self.video else None)
        try:
            brief = library.kept_brief(key) if key else None
        except (sqlite3.Error, OSError) as e:
            self.library_failed(e)
            return False
        if not brief:
            dialogs.showinfo("Remove from Library", "The video on screen isn't in your library. "
                             "Videos are added when you export a note.", parent=parent)
            return False
        if not dialogs.confirm(
                "Remove from Library",
                f"Remove \"{brief[0]}\" from your library?\n\nIts transcript, summaries and "
                "questions are removed from the library. Your exported notes are not touched: Rescan "
                "in the Library window, or File > Rebuild Library from Folder, brings it back from them.",
                "Remove", danger=True, parent=parent):
            return False
        try:
            library.remove(key)
        except (sqlite3.Error, OSError) as e:
            self.library_failed(e)
            return False
        self.note_paths.pop(key, None)
        self.status.set("Removed from your library. Your notes are still in their folder.")
        self.refresh_library_window()
        return True

    def clear_questions(self):
        if self.busy and self.jobs.kind == "ask":
            return
        tab, key = self.ask_tab, self.video.key if self.video else None
        unsaved = (key, QA_EDITED) in self.edited or key in self.asked or (tab.editing and tab.editor.changed())
        if unsaved and self.qa.get(key) and not dialogs.confirm(
                "Clear Questions", "Some of these questions and answers, or your changes to them, aren't in a "
                "note or your library. Clearing loses them.", "Clear questions", danger=True):
            return
        if tab.editing:
            tab.stop_editing()
        self.qa.pop(key, None)
        self.edited.discard((key, QA_EDITED))
        self.asked.discard(key)
        self.ask_tab.show([])
        self.update_button_styles()

    def styles_changed(self, select=None):
        """Called by the style editor after a save or delete."""
        apply_custom_styles(self.custom_styles)
        self.style_box.configure(values=[*STYLES, EDIT_STYLES])
        if select in STYLES:
            self.style.set(select)
        elif self.style.get() not in STYLES:
            self.style.set("Key Points")
        save_settings(self.current_settings())

    # ======================================================================
    # Copy and export
    # ======================================================================
    def window_markdown(self, image_ref=None, include_qa=False, image_zoom=None, mark=False):
        """The Summary tab as Markdown: the same lines in the same order, with headings, bold
        text, bullets, timestamps (as links) and the thumbnail.
        Then the show notes and the questions, if checked. image_zoom (e.g. "33%") shows the
        thumbnail smaller, the way Typora does: <img ... style="zoom:33%;" />. mark: if the summary
        has a heading such as "## Questions" itself, a comment says where it ends (0.89)."""
        video = self.video
        url = video.url if video else ""
        title = video.title if video else "Video"
        image = image_ref or (video.thumb_url if video else "")
        image_md = thumbnail_markdown(title, image, url, image_zoom)
        if self.summary_tab.has_text():
            md = self.summary_tab.markdown(url, image_md)
        else:  # no summary yet (stopped, or still working): start with the video's details
            meta = video_meta(video)
            md = (f"# {escape_plain(title)}\n\n" + (f"{escape_plain(meta)}\n\n" if meta else "")
                  + (f"<{url}>\n" if url and re.fullmatch(r"https?://[^\s<>]+", url) else ""))
        if mark and needs_mark(md):
            md = f"{md.rstrip()}\n\n{SECTIONS_MARK}\n"
        if video and self.include_show_notes.get():
            notes = shownotes.note_markdown(video, self.summary_tab.chapters_shown)   # as the tab shows them
            if notes:
                md += f"\n{notes}"
        if include_qa and video:
            questions = AskTab.markdown(self.qa.get(video.key, []), url, video.duration)
            if questions:
                md += f"\n## Questions\n\n{questions}\n"
        return md

    def edited_notes_included(self):
        """True if the note gets show notes you edited (none at all counts, if you took them out)."""
        return bool(self.include_show_notes.get() and self.video and self.video.show_notes is not None)

    def summary_created(self):
        """The day the summary shown was written ('2026-12-18'), or '' if not known."""
        return self.summary.created if self.summary is not None else ""

    def copy_summary(self):
        """Copy as Markdown, the way Export Markdown writes the note: the note properties (YAML),
        the summary (if there is one), and the show notes and questions if they are checked."""
        self.finish_edit()
        if not self.video and not self.summary_tab.has_text():
            self.status.set("Nothing to copy yet. Summarize a video first.")
            return
        qa = self.include_qa.get()
        md = self.window_markdown(None, qa)
        if self.video:
            md = front_matter(self.video, self.current_style, self.summary_created(),
                              edited_notes=self.edited_notes_included()) + md
        self.root.clipboard_clear()
        self.root.clipboard_append(md)
        has_summary = self.summary is not None or not self.video
        parts = (["the YAML properties"] if self.video else []) + \
            (["the summary"] if has_summary else ["the video details"]) + \
            [name for name, on in (("the show notes", "\n## Show Notes\n" in md),
                                   ("the Q&A", qa and "## Questions" in md)) if on]
        joined = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
        self.status.set(f"Copied {joined} to the clipboard as Markdown.")

    def export_markdown(self):
        """Write the note (with its properties), the video's transcript file and the thumbnail,
        add them to the library, and save the PDF if checked."""
        self.finish_edit()
        if not self.video or self.summary is None:
            dialogs.showinfo("Nothing to Export", "Summarize a video first.")
            return
        if self.rebuilding:
            dialogs.showinfo("Library Is Being Rebuilt", "Your library is being rebuilt from the notes "
                             "folder. Export again when it's done (see the status line).")
            return
        base = self.settings.output_dir.get().strip() or default_output_dir()
        typed = self.note_name.get().strip()
        file_name = (safe_name(typed) if typed else
                     with_style_suffix(shorten_title(self.video.title), self.current_style))
        kept, earlier, where = self.export_target(self.video, self.current_style)
        keep_beside = None   # "Keep both": the earlier note, which the new one mustn't replace
        if where == "folder":   # a note of this video the library didn't know about
            answer = dialogs.confirm(
                "Replace Note",
                f"Your notes folder already has a {self.current_style} note of this video "
                f"(found by its link, not its name):\n\n{earlier}\n\nReplace it with this summary, "
                "keeping its name? Or keep both: the new note is saved as "
                f"\"{file_name}\" (numbered if that's the earlier note's name) and the earlier one stays.",
                "Replace note", danger=True, other=("Keep both", "both"))
            if answer is None:
                return
            if answer == "both":
                keep_beside, kept, earlier = earlier, None, None
        elif earlier and not dialogs.confirm(
                "Replace Note",
                f"This video already has a {self.current_style} note:\n\n{earlier}\n\n"
                "Replace it with this summary? The new note takes its place and keeps its name, "
                f"so the video still has one {self.current_style} note.",
                "Replace note", danger=True):
            return
        target = kept or note_path(self.video, base, file_name)
        if keep_beside and same_file(target, keep_beside):
            target = numbered_note(target)   # 0.72: "Keep both" keeps both, whatever the names
        self.note_name.set(target.stem)
        if not earlier and target.exists() and not dialogs.confirm(
                "Replace Note",
                f"A note with this name already exists:\n\n{target}\n\n"
                "Replace it? To keep both, choose Cancel, change the note name and export again.",
                "Replace note", danger=True):
            return
        qa = self.include_qa.get()
        video, style = self.video, self.current_style
        has_transcript = bool(video.text)
        image = {}

        def make_markdown(ref):
            image["ref"] = ref   # the thumbnail's place next to the note, for the PDF too
            props = front_matter(video, style, self.summary_created(),
                                 transcript_name(target) if has_transcript else None,
                                 self.edited_notes_included())
            md = props + self.window_markdown(ref, qa, image_zoom=EXPORT_THUMB_ZOOM, mark=True)
            return md + (f"\n{transcript_link(target)}\n" if has_transcript else "")

        try:
            md_path = export_note(video, base, file_name, make_markdown, target)
        except (OSError, ValueError) as e:
            log.warning("Couldn't write the note %s", target, exc_info=True)
            dialogs.showerror("Export Failed", f"Couldn't write the note:\n\n{e}")
            return
        problem = None
        try:
            write_transcript(video, md_path, self.summary_created())
        except (OSError, ValueError) as e:   # the note is there: carry on, and say so at the end
            log.warning("Couldn't write the transcript file of %s", md_path, exc_info=True)
            problem = e
        self.last_note = md_path
        save_settings(self.current_settings())
        # are the show notes you edited in a file now, for a rebuild? (the note, or the transcript)
        notes_kept = self.edited_notes_included() or (has_transcript and problem is None)
        in_library = self.add_to_library(md_path, qa, notes_kept)
        extras = ["its transcript file"] if has_transcript and problem is None else []
        if self.settings.save_pdf.get():
            self.status.set("Saving the PDF...")
            self.root.update_idletasks()
            if self.save_pdf(md_path, image.get("ref"), qa):
                extras.append("the PDF")
        saved = f"\"{md_path.name}\"" + (f" with {' and '.join(extras)}" if extras else "")
        self.status.set(f"Exported {saved}" + (", and added it to your library." if in_library else ".")
                        + " Click Open folder to see it.")
        play_ding()  # the note is written
        if problem is not None:
            dialogs.showwarning("Transcript Not Saved", "The note was saved, but not the video's transcript "
                                f"file:\n\n{problem}\n\nIf it's open in another program, close it and export again.")

    def export_target(self, video, style, search_folder=True):
        """Where this video's note in this style goes, found by the video's ID, never its name
        (the AI may suggest a different name each time). Returns (path, earlier note, where).
        search_folder=False: only what the library knows (no folder read, for the name shown
        after a summary; Export looks in the folder):
        - where "library": the library has a note of the video in this style in the output
          folder: that file, same name (it is replaced: one note per video and style).
        - where "folder": the library has none, but the output folder has a note of the video
          in this style it doesn't know about (another copy of the program wrote it, or the
          library is out of date): that file; Export asks whether to replace it or keep both.
        - Notes of the video in other styles only: their folder, with the folder's name and this
          style's ending (earlier note None).
        - Nothing: (None, None, None), and the note is named from the Note name box."""
        base = Path(self.settings.output_dir.get().strip() or default_output_dir()).expanduser()
        try:
            base = base.resolve()
            paths = library.note_paths(video.key)
        except (sqlite3.Error, OSError):
            return None, None, None
        notes = {}
        for st, p in paths.items():
            path = Path(p) if p else None
            try:
                if path and path.is_file() and path.resolve().is_relative_to(base):
                    notes[st] = path
            except OSError:
                continue
        if style in notes:
            return notes[style], notes[style], "library"
        found = []
        if search_folder:
            try:
                found = notes_for_video(base, video.key, skip=library.known_paths())
            except (sqlite3.Error, OSError) as e:   # the library alone decides, as without a folder search
                log.warning("Couldn't look for notes of %s in %s: %s", video.key, base, e)
        same = next((path for st, path in found if st == style), None)
        if same:
            return same, same, "folder"
        folders = sorted(notes.values()) + [path for _st, path in found]
        if not folders:
            return None, None, None
        folder = folders[0].parent
        name = re.sub(r" \(\d+\)$", "", folder.name)   # "Solar (2)": a second video called Solar
        return folder / f"{with_style_suffix(name, style)}.md", None, None

    def add_to_library(self, md_path, qa, notes_kept=True):
        """Keep the exported note in the library: the video, the summary as exported and, if
        Q&A was checked, the questions. notes_kept: show notes you edited are in the exported
        files too, so they count as exported. True if kept."""
        video, style = self.video, self.current_style
        # as the tab shows it, whatever headings it has (0.89: a "## Questions" of its own cut it off)
        summary = (self.summary or Answer("")).with_text(
            summary_from_markdown(self.summary_tab.markdown(video.url, "", header=False)))
        if summary.edited:   # exactly as you left it, whatever headings you used
            summary = self.summary
        try:
            library.save_export(video, style, summary, md_path, self.qa.get(video.key, []) if qa else None)
        except (sqlite3.Error, OSError) as e:
            self.library_failed(e)
            return False
        self.unexported.discard((video.key, style))
        self.edited.discard((video.key, style))
        if notes_kept:
            self.edited.discard((video.key, NOTES_EDITED))
        if qa:
            self.edited.discard((video.key, QA_EDITED))
            self.asked.discard(video.key)
        self.summaries.setdefault(video.key, {})[style] = summary
        self.note_paths.setdefault(video.key, {})[style] = str(md_path)
        self.refresh_library_window()
        return True

    def save_pdf(self, md_path, image_ref, qa):
        """The note as a PDF next to it, with bookmarks. The PDF leaves out the YAML properties
        (they're for Markdown apps) and the transcript (it has a file of its own). Says why if
        it can't be saved; the note is saved anyway."""
        pdf_path = md_path.with_suffix(".pdf")
        md = self.window_markdown(image_ref, qa)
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

    # ======================================================================
    # The library: search, rebuild
    # ======================================================================
    def search_library(self):
        """The Library window (Ctrl+K). Only one: a second call brings it to the front."""
        win = self.library_window
        if win is not None and win.alive():
            win.raise_()
            return
        self.library_window = LibraryWindow(self)

    def refresh_library_window(self):
        if self.library_window is not None and self.library_window.alive():
            self.library_window.refresh()

    def library_parent(self):
        """Dialogs about the library go over the Library window when it's open."""
        win = self.library_window
        return win.win if win is not None and win.alive() else None

    def first_run_library(self):
        """The first time 0.70 or later runs: build the library from the notes folder (and the
        Recent videos kept by 0.61 and earlier), in the background."""
        try:
            if library.exists():
                return
            library.connect().close()   # created, so this happens once
        except (sqlite3.Error, OSError) as e:
            self.library_failed(e)
            return
        folder = Path(self.settings.output_dir.get().strip() or default_output_dir()).expanduser()
        if folder.is_dir() and any(folder.rglob("*.md")):
            self.start_rebuild(folder, "first")

    def rebuild_library(self):
        """File > Rebuild Library from Folder: read every note in a folder and replace the library."""
        if self.rebuilding:
            return
        from tkinter import filedialog
        start = Path(self.settings.output_dir.get().strip() or default_output_dir()).expanduser()
        folder = filedialog.askdirectory(parent=self.root, title="Rebuild Library from Folder",
                                         initialdir=str(start) if start.is_dir() else None, mustexist=True)
        if not folder:
            return
        if not dialogs.confirm(
                "Rebuild Library",
                f"Rebuild your library from the notes in\n{folder}?\n\nThe library is replaced by what "
                "those notes hold (a note you edited counts as edited). Videos that aren't in this "
                "folder are taken out of the library. Nothing in the folder is changed.", "Rebuild"):
            return
        self.start_rebuild(Path(folder))

    def rescan_library(self, folder=None):
        """Rescan (the Library window, or a new output folder): add the notes in the folder that
        the library doesn't have, and find notes it lost track of. Nothing is taken out."""
        if self.rebuilding:
            return
        folder = Path(folder or self.settings.output_dir.get().strip() or default_output_dir()).expanduser()
        if not folder.is_dir():
            dialogs.showinfo("Folder Doesn't Exist", f"{folder}\n\nThere are no notes to read there.")
            return
        self.start_rebuild(folder, "rescan")

    def offer_rescan(self, folder):
        """The output folder was changed: if it has notes the library doesn't know, offer to add them."""
        folder = Path(folder).expanduser()
        if self.rebuilding or not folder.is_dir():
            return
        try:
            new = new_notes(folder)   # only what a rescan would add (0.72)
        except (sqlite3.Error, OSError) as e:
            log.warning("Couldn't look for new notes in %s: %s", folder, e)
            return
        if new and dialogs.confirm(
                "Add Notes to Your Library",
                f"{folder}\n\nhas {new} note{'s' if new != 1 else ''} your library doesn't have. Add "
                f"{'them' if new != 1 else 'it'} to your library? Nothing is taken out of the library, and "
                "nothing in the folder is changed.", "Add to library", default="action"):
            self.start_rebuild(folder, "rescan")

    REBUILD_WORDS = {"first": "Building your library", "rebuild": "Rebuilding your library",
                     "rescan": "Reading new notes into your library"}

    def start_rebuild(self, folder, mode="rebuild"):
        self.rebuilding = True
        self.status.set(f"{self.REBUILD_WORDS[mode]} from {folder}...")
        self.jobs.start_side_job(run_rebuild, str(folder), str(history_dir()), mode)
        self.refresh_library_window()

    def on_rebuild_progress(self, value):
        done, total, mode = value
        self.status.set(f"{self.REBUILD_WORDS[mode]}: {done} of {total} notes read...")

    def on_rebuild_done(self, value):
        result, error, mode = value
        self.rebuilding = False
        self.refresh_library_window()
        if error:
            self.status.set("The library couldn't be read from the folder (see the message).")
            dialogs.showerror("Library Not Built" if mode != "rescan" else "Notes Not Added",
                              f"The notes couldn't be read into the library:\n\n{error}\n\n"
                              "Nothing was changed. Details are in the log file.", parent=self.library_parent())
            return
        if mode == "rescan":
            report, merged = result
            lines = [f"Read {report.notes} note{'s' if report.notes != 1 else ''} of {report.videos} "
                     f"video{'s' if report.videos != 1 else ''} in\n{report.folder}"]
            plural = lambda n, one, many: f"{n} {one if n == 1 else many}"
            changes = [plural(n, one, many) for n, one, many in (
                (merged.videos, "video added", "videos added"),
                (merged.notes, "note added to a video already kept", "notes added to videos already kept"),
                (merged.moved, "moved note found again", "moved notes found again")) if n]
            lines.append("Added to your library: " + ", ".join(changes) + "." if changes
                         else "Your library already had all of them.")
            if report.unreadable:
                lines.append("Not read:\n  " + "\n  ".join(f"{Path(p).name}: {why}" for p, why in report.unreadable[:15]))
            self.status.set("Rescan done: " + (", ".join(changes) if changes else "nothing new") + ".")
            dialogs.showinfo("Rescan Done", "\n\n".join(lines), parent=self.library_parent())
            return
        report, first = result, mode == "first"
        lines = [f"{report.videos} video{'s' if report.videos != 1 else ''} from {report.notes} "
                 f"note{'s' if report.notes != 1 else ''} in\n{report.folder}"]
        if report.from_recent:
            lines.append(f"{report.from_recent} completed from the Recent videos kept by earlier versions "
                         "(their transcripts and descriptions).")
        if report.without_transcript:
            lines.append(f"{len(report.without_transcript)} without a transcript (the note had none); "
                         "Regenerate downloads it:\n  " + "\n  ".join(report.without_transcript[:15])
                         + ("\n  ..." if len(report.without_transcript) > 15 else ""))
        if report.duplicates:
            lines.append("Notes for the same video and style; the newest was used:\n  " + "\n  ".join(
                f"{Path(kept).name}  (not {Path(skipped).parent.name}\\{Path(skipped).name})"
                for kept, skipped in report.duplicates))
        if report.unreadable:
            lines.append("Not read:\n  " + "\n  ".join(f"{Path(p).name}: {why}" for p, why in report.unreadable[:15]))
        self.status.set(f"Library {'built' if first else 'rebuilt'}: {report.videos} videos. "
                        "Open them from Recent Videos or the Library window (Ctrl+K).")
        dialogs.showinfo("Library Built" if first else "Library Rebuilt", "\n\n".join(lines),
                         parent=self.library_parent())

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
        osc.bind_shortcut(root, "e", self.edit_shown)
        osc.bind_shortcut(root, "k", self.search_library)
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
            (self.ask_tab.editor.box if self.ask_tab.editing else self.ask_tab.entry).focus_set()

    def open_settings(self):
        """Settings (Ctrl+, or Cmd+,): show the Settings card and put the keyboard on its first box."""
        self.show_settings(True)
        self.settings.service_box.focus_set()

    def edit_styles(self):
        StyleEditor(self)

    def check_setup(self):
        """Help > Check Setup: the --doctor checks, in the background (they run other programs)."""
        self.status.set("Checking the setup (Python, yt-dlp, the JavaScript runtime, fpdf2)...")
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
        self.finish_edit()
        if self.unexported:
            count = len(self.unexported)
            if not dialogs.confirm(
                    "Close Without Exporting",
                    f"{count} summar{'ies' if count != 1 else 'y'} you wrote in this session "
                    f"{'have' if count != 1 else 'has'} not been exported. Only exported videos are "
                    "kept in your library, so closing now loses "
                    f"{'them' if count != 1 else 'it'}.\n\nClose anyway?", "Close without exporting",
                    danger=True):
                return
        elif (any(st == QA_EDITED for _key, st in self.edited)   # exported without Q&A, or asked since
                or any(self.qa.get(key) for key in self.asked)):
            if not dialogs.confirm(
                    "Close Without Exporting", "You have questions and answers, or changes to them, that aren't "
                    "in a note or your library. Closing now loses them.\n\nTo keep them, choose Cancel, check "
                    "Q&A and click Export Markdown.\n\nClose anyway?", "Close without exporting", danger=True):
                return
        if self.busy and self.jobs.token is not None:
            # stop the job, so it doesn't go on after the window is gone
            self.jobs.token.cancel()
        if self.save_job:
            self.root.after_cancel(self.save_job)
            self.save_job = None
        save_settings(self.current_settings())
        self.root.destroy()
