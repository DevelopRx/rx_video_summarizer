"""The Settings section: AI service, server, API key, model, reasoning, context, translation,
output folder, appearance (system, light or dark) and text size. It remembers each service's own server, model and context, and gives the
window an Endpoint (models.Endpoint) describing what's set."""
import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from ..config import (
    AUTO_REASONING,
    CONTEXT_CHOICES,
    DEFAULT_API_KEY,
    DEFAULT_MODEL,
    REASONING_CHOICES,
    SERVICES,
    default_output_dir,
    first_service,
)
from ..history import choice_setting
from ..models import Endpoint
from . import conventions as osc
from .tokens import SPACE
from .widgets import Tooltip, dialogs


APPEARANCES = (("system", "System"), ("light", "Light"), ("dark", "Dark"))


class SettingsPanel:
    def __init__(self, parent, saved, on_test, on_zoom, larger_ui, on_larger_ui, announce,
                 appearance=None, on_appearance=None):
        """saved: the settings file's contents; on_test: Test connection; on_zoom(step):
        the − + buttons; larger_ui / on_larger_ui: the checkbox; announce(text): the status line;
        appearance / on_appearance: the Appearance setting (System, Light, Dark) and its change.
        .on_folder(path), set by the window: called when the output folder is changed."""
        self.announce = announce
        self.on_folder = None
        # A card: the settings in rows, each row's name in the first column so they line up
        box = self.frame = ttk.Frame(parent, style="Card.TFrame", padding=(SPACE.md, SPACE.sm))
        box.columnconfigure(1, weight=1)
        rows = []

        def row(label):
            r = len(rows)
            ttk.Label(box, text=label, style="Card.TLabel").grid(
                row=r, column=0, sticky="w", padx=(0, SPACE.sm), pady=(SPACE.xs if r else 0, 0))
            frame = ttk.Frame(box, style="CardBody.TFrame")
            frame.grid(row=r, column=1, sticky="ew", pady=(SPACE.xs if r else 0, 0))
            rows.append(frame)
            return frame

        def label(frame, text):
            ttk.Label(frame, text=text, style="Card.TLabel").pack(side="left", padx=(SPACE.md, SPACE.xs))

        # AI service. The button is packed first so it never gets pushed off the edge.
        line = row("Service")
        self.test_btn = ttk.Button(line, text="Test connection", command=on_test)
        self.test_btn.pack(side="right", padx=(SPACE.sm, 0))
        Tooltip(self.test_btn, "Check that the service answers, and list its models.")
        saved_services = saved.get("services") if isinstance(saved.get("services"), dict) else {}
        self.services = {name: dict(v) for name, v in saved_services.items()
                         if name in SERVICES and isinstance(v, dict)}
        self.session_keys = {}  # API keys typed this session (never saved to disk)
        start = choice_setting(saved.get("service"), SERVICES, first_service())
        self.service = tk.StringVar(value=start)
        self.current = start
        service_box = ttk.Combobox(line, textvariable=self.service, values=list(SERVICES), state="readonly", width=12)
        service_box.pack(side="left")
        service_box.bind("<<ComboboxSelected>>", lambda _e: self.on_service_selected())
        self.service_box = service_box
        label(line, "Server")
        self.server = tk.StringVar()
        ttk.Entry(line, textvariable=self.server, width=18).pack(side="left", fill="x", expand=True)
        label(line, "API key")
        self.api_key = tk.StringVar()
        self.api_entry = ttk.Entry(line, textvariable=self.api_key, show="•", width=18)
        self.api_entry.pack(side="left")
        Tooltip(self.api_entry, "Only for cloud services. Kept while the program is open; never saved to disk.")
        # model
        line = row("Model")
        self.model = tk.StringVar()
        self.model_box = ttk.Combobox(line, textvariable=self.model, values=[DEFAULT_MODEL], width=38)
        self.model_box.pack(side="left")
        Tooltip(self.model_box, "'auto' uses the model the server has loaded. Test connection fills this list.")
        label(line, "Reasoning")
        self.reasoning = tk.StringVar(value=choice_setting(saved.get("reasoning"), REASONING_CHOICES, "auto"))
        reasoning_box = ttk.Combobox(line, textvariable=self.reasoning, state="readonly", width=8,
                                     values=REASONING_CHOICES)
        reasoning_box.pack(side="left")
        Tooltip(reasoning_box, "How hard reasoning models think, if the service supports it. auto uses low: "
                               "good summaries in the least time.")
        label(line, "Context (tokens)")
        self.context = tk.StringVar(value="auto")
        context_box = ttk.Combobox(line, textvariable=self.context, values=CONTEXT_CHOICES, width=8)
        context_box.pack(side="left")
        Tooltip(context_box, "How much text the model can read at once. Leave on 'auto' unless the "
                             "status bar says it was assumed; then set what your model is loaded with.")
        # translation (0.90: a choice, off unless checked)
        line = row("Translate")
        self.translate = tk.BooleanVar(value=saved.get("translate") is True)
        translate_box = ttk.Checkbutton(line, text="Translate videos in other languages into English",
                                        variable=self.translate, style="Card.TCheckbutton")
        translate_box.pack(side="left")
        Tooltip(translate_box, "Checked: the summary, answers and transcript are in English. The AI translates the "
                               "transcript when YouTube can't, which takes longer. Unchecked: everything stays "
                               "in the video's language.")
        # output folder
        line = row("Output folder")
        out_dir = saved.get("output_dir")
        if not isinstance(out_dir, str) or not out_dir.strip():
            out_dir = default_output_dir()
        self.output_dir = tk.StringVar(value=out_dir)
        self._folder_seen = out_dir.strip()
        self.save_pdf = tk.BooleanVar(value=saved.get("save_pdf") is True)
        pdf_box = ttk.Checkbutton(line, text="Also save PDF", variable=self.save_pdf, style="Card.TCheckbutton")
        pdf_box.pack(side="right", padx=(SPACE.md, 0))
        Tooltip(pdf_box, "Export Markdown also saves the note as a PDF next to it, with bookmarks "
                         "for its sections (the contents panel in a PDF viewer).")
        ttk.Button(line, text="Browse...", command=self.choose_output_dir).pack(side="right", padx=(SPACE.xs, 0))
        folder_entry = ttk.Entry(line, textvariable=self.output_dir)
        folder_entry.pack(side="left", fill="x", expand=True)
        folder_entry.bind("<FocusOut>", lambda _e: self.folder_changed())   # typed in
        folder_entry.bind("<Return>", lambda _e: self.folder_changed())
        # how the window looks
        line = row("Appearance")
        self.appearance = appearance if appearance is not None else tk.StringVar(value="system")
        for value, text in APPEARANCES:
            ttk.Radiobutton(line, text=text, value=value, variable=self.appearance, style="Card.TRadiobutton",
                            command=on_appearance).pack(side="left", padx=(0, SPACE.md))
        Tooltip(rows[-1], "Light or dark window. System follows your computer's setting.")
        label(line, "Text size")
        smaller = ttk.Button(line, text="−", width=2, command=lambda: on_zoom(-1))
        smaller.pack(side="left")
        self.text_size_label = tk.StringVar()
        ttk.Label(line, textvariable=self.text_size_label, width=6, anchor="center", style="Card.TLabel").pack(side="left")
        bigger = ttk.Button(line, text="+", width=2, command=lambda: on_zoom(1))
        bigger.pack(side="left")
        for button in (smaller, bigger):
            Tooltip(button, "Text size of the Summary, Transcript and Ask video tabs. "
                            f"Also {osc.MOD_LABEL}+plus, {osc.MOD_LABEL}+minus and {osc.MOD_LABEL}+0.")
        ttk.Checkbutton(line, text="Larger buttons and labels", variable=larger_ui, style="Card.TCheckbutton",
                        command=on_larger_ui).pack(side="left", padx=(SPACE.lg, 0))
        self.load_service(start, announce=False)

    # ----- what's set -----
    def preset(self):
        return SERVICES.get(self.service.get(), SERVICES["Custom"])

    def context_setting(self):
        value = self.context.get().strip().lower().replace(",", "")
        return int(value) if value.isdigit() and int(value) >= 1024 else None

    def endpoint(self):
        """The service as set now, for a job."""
        reasoning = self.reasoning.get()
        return Endpoint(service=self.service.get(), server=self.server.get().strip(),
                        api_key=self.api_key.get().strip(), model=self.model.get().strip() or DEFAULT_MODEL,
                        reasoning=AUTO_REASONING if reasoning == "auto" else reasoning,
                        context=self.context_setting(), preset=dict(self.preset()))

    def summary_text(self):
        """The service and model, for when Settings is folded away."""
        model = self.model.get().strip() or DEFAULT_MODEL
        if len(model) > 32:
            model = model[:31] + "…"
        context = self.context.get().strip() or "auto"
        extra = "" if context == "auto" else f"  ·  context {context}"
        return f"{self.service.get()}  ·  {model}{extra}"

    def saved(self):
        """What the settings file keeps of this panel (never the API keys)."""
        self.remember_service()
        return {"output_dir": self.output_dir.get().strip(), "service": self.service.get(),
                "services": self.services, "reasoning": self.reasoning.get(), "save_pdf": self.save_pdf.get(),
                "translate": self.translate.get()}

    def variables(self):
        """The values whose change should save the settings."""
        return (self.service, self.server, self.model, self.context, self.reasoning, self.output_dir,
                self.save_pdf, self.translate)

    # ----- services -----
    def remember_service(self):
        """Keep the server, model and context (and, for this session only, the key)
        typed for the current service."""
        name = self.current
        self.services[name] = {"server": self.server.get().strip(), "model": self.model.get().strip(),
                               "context": self.context.get().strip() or "auto"}
        self.session_keys[name] = self.api_key.get().strip()

    def on_service_selected(self):
        self.remember_service()
        self.load_service(self.service.get())

    def load_service(self, name, announce=True):
        preset = SERVICES[name]
        mine = self.services.get(name, {})
        if name != "Custom" or mine:
            self.server.set(mine.get("server") or preset["server"])
            self.model.set(mine.get("model") or preset["model"])
            self.context.set(mine.get("context") or "auto")
        # Each service keeps its own key. A key typed for one service is never carried over to
        # another: Custom could be any server, even a plain http:// one.
        key = self.session_keys.get(name) or os.environ.get(preset.get("key_env") or "", "")
        self.api_key.set(key or (DEFAULT_API_KEY if preset.get("local") else ""))
        suggested = [preset["model"]] if preset["model"] != DEFAULT_MODEL else []
        self.model_box.configure(values=suggested + [DEFAULT_MODEL])
        self.api_entry.configure(state="normal")
        self.current = name
        if announce:
            if preset.get("key_env") and not self.api_key.get():
                self.announce(f"Paste your {name} API key (free at {preset['key_site']}), "
                              f"or set the {preset['key_env']} environment variable.")
            else:
                self.announce(f"Using {name}.")

    def key_missing(self):
        """For cloud services, explain where to get a key if the API key box is empty."""
        preset = self.preset()
        if preset.get("key_env") and not self.api_key.get().strip():
            name = self.service.get()
            dialogs.showinfo(
                "API Key Needed",
                f"{name} needs an API key. You can get one free at {preset['key_site']}.\n\n"
                f"Paste it into the API key box. To avoid pasting it every time, set an "
                f"environment variable named {preset['key_env']} to your key, then restart "
                f"this program (or PyCharm).")
            return True
        return False

    def set_models(self, models):
        self.model_box.configure(values=list(models))

    def choose_output_dir(self):
        start = self.output_dir.get().strip() or default_output_dir()
        folder = filedialog.askdirectory(title="Choose where to save the notes",
                                         initialdir=start if Path(start).is_dir() else str(Path.home()))
        if folder:
            self.output_dir.set(folder)
            self.folder_changed()

    def folder_changed(self):
        """Tell the window about a new output folder (once per change)."""
        folder = self.output_dir.get().strip()
        if folder and folder != self._folder_seen:
            self._folder_seen = folder
            if self.on_folder:
                self.on_folder(folder)
