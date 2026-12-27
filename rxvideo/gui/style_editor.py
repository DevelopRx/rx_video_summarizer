"""The window for adding your own summary styles."""

import tkinter as tk
from tkinter import ttk

from ..stylebook import (
    BUILTIN_STYLES,
    BUILTIN_SUFFIX,
    STYLE_SUFFIX,
    free_suffix,
    suffix_for,
)
from . import conventions as osc
from . import theme
from .tokens import SPACE
from .widgets import ScrolledText, Tooltip, dialogs


class StyleEditor:
    """A window for adding your own summary styles. Built-in styles can be copied
    (to make your own version) but not changed."""

    def __init__(self, app):
        self.app = app
        self.current = None    # name of the custom style being edited (None: a new one)
        self.loaded = None     # the fields as last loaded or saved, to notice unsaved edits
        win = self.win = tk.Toplevel(app.root)
        win.title("Summary Styles")
        win.transient(app.root)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda _e: self.close())
        osc.bind_window_shortcut(win, "s", self.save_key)   # Ctrl+S: Save (0.73)
        theme.window_opened(win)
        frame = ttk.Frame(win, padding=SPACE.md)
        frame.pack(fill="both", expand=True)

        left = ttk.Frame(frame)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="Styles").pack(anchor="w")
        self.listbox = tk.Listbox(left, width=26, height=14, exportselection=False,
                                  font=app.fonts["text"])
        theme.style_text(self.listbox)
        self.listbox.pack(fill="y", expand=True, pady=(SPACE.xxs, 0))
        self.listbox.bind("<<ListboxSelect>>", lambda _e: self.on_select())
        buttons = ttk.Frame(left)
        buttons.pack(fill="x", pady=(SPACE.xs, 0))
        ttk.Button(buttons, text="New", command=self.new).pack(side="left")
        ttk.Button(buttons, text="Copy", command=self.duplicate).pack(side="left", padx=SPACE.xs)
        self.delete_btn = ttk.Button(buttons, text="Delete", command=self.delete)
        self.delete_btn.pack(side="left")

        right = ttk.Frame(frame)
        right.pack(side="left", fill="both", expand=True, padx=(SPACE.lg, 0))
        bottom = ttk.Frame(right)
        bottom.pack(side="bottom", fill="x", pady=(SPACE.sm, 0))
        row = ttk.Frame(bottom)
        row.pack(side="right")
        self.save_btn = ttk.Button(row, text="Save", command=self.save, style="Accent.TButton")
        close_btn = ttk.Button(row, text="Close", command=self.close)
        Tooltip(self.save_btn, f"Save the style ({osc.accel('S')}).")
        for i, button in enumerate(osc.dialog_button_order(self.save_btn, close_btn)):
            button.grid(row=0, column=i, padx=(SPACE.xs if i else 0, 0))
        self.note = tk.StringVar()
        ttk.Label(bottom, textvariable=self.note, style="Muted.TLabel").pack(side="left")
        grid = ttk.Frame(right)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        self.name = tk.StringVar()
        self.suffix = tk.StringVar()
        ttk.Label(grid, text="Name").grid(row=0, column=0, sticky="w", padx=(0, SPACE.sm))
        self.name_entry = ttk.Entry(grid, textvariable=self.name)
        self.name_entry.grid(row=0, column=1, sticky="ew")
        ttk.Label(grid, text="File ending").grid(row=1, column=0, sticky="w", padx=(0, SPACE.sm), pady=(SPACE.xs, 0))
        self.suffix_entry = ttk.Entry(grid, textvariable=self.suffix, width=20)
        self.suffix_entry.grid(row=1, column=1, sticky="w", pady=(SPACE.xs, 0))
        ttk.Label(grid, text='Added to the note name, e.g. "Solar Panels - action-items". '
                             "Leave empty to use the name.", style="Muted.TLabel").grid(
            row=2, column=1, sticky="w", pady=(SPACE.xxs, 0))
        ttk.Label(right, text="Instructions for the AI (what to write)").pack(anchor="w", pady=(SPACE.md, SPACE.xxs))
        self.prompt = ScrolledText(right, wrap="word", width=60, height=9, font=app.fonts["text"],
                                   padx=SPACE.xs, pady=SPACE.xs)
        self.prompt.pack(fill="both", expand=True)
        self.prompt._restyle = lambda _p: self.set_editable(str(self.name_entry.cget("state")) != "disabled")

        self.fill_list(app.style.get())
        win.update_idletasks()
        x = app.root.winfo_rootx() + 60
        y = app.root.winfo_rooty() + 60
        win.geometry(f"+{x}+{y}")
        win.grab_set()

    # ----- helpers -----
    def names(self):
        return list(BUILTIN_STYLES) + [st["name"] for st in self.app.custom_styles]

    def custom(self, name):
        return next((st for st in self.app.custom_styles if st["name"] == name), None)

    def fields(self):
        return (self.name.get().strip(), self.suffix.get().strip(), self.prompt.get("1.0", "end-1c").strip())

    def fill_list(self, select=None):
        self.listbox.delete(0, "end")
        for name in self.names():
            self.listbox.insert("end", name + ("   (built-in)" if name in BUILTIN_STYLES else ""))
        names = self.names()
        index = names.index(select) if select in names else 0
        self.listbox.selection_set(index)
        self.listbox.see(index)
        self.show(names[index])

    def set_editable(self, editable):
        state = "normal" if editable else "disabled"
        for widget in (self.name_entry, self.suffix_entry, self.save_btn):
            widget.configure(state=state)
        p = theme.palette
        theme.style_text(self.prompt)
        self.prompt.configure(state=state, background=p.surface if editable else p.surface_alt,
                              foreground=p.text if editable else p.text_muted)

    def put(self, name, suffix, prompt):
        self.prompt.configure(state="normal")
        self.name.set(name)
        self.suffix.set(suffix)
        self.prompt.delete("1.0", "end")
        self.prompt.insert("1.0", prompt)
        self.loaded = self.fields()

    def show(self, name):
        st = self.custom(name)
        if st:
            self.current = name
            self.put(name, st.get("suffix") or "", st.get("prompt", ""))
            self.set_editable(True)
            self.delete_btn.configure(state="normal")
            self.note.set("")
        else:
            self.current = None
            self.put(name, BUILTIN_SUFFIX.get(name, ""), BUILTIN_STYLES.get(name, ""))
            self.set_editable(False)
            self.delete_btn.configure(state="disabled")
            self.note.set("Built-in styles can't be changed. Click Copy to make your own version.")

    def unsaved_ok(self):
        """If there are unsaved edits, ask what to do. False means: stay here."""
        if str(self.save_btn.cget("state")) == "disabled" or self.fields() == self.loaded:
            return True
        answer = dialogs.confirm("Unsaved Changes", "Save the changes to this style?", "Save",
                                 parent=self.win, default="action", other=("Don't save", False))
        if answer is None:
            return False
        return self.save() if answer else True

    # ----- buttons -----
    def on_select(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        name = self.names()[sel[0]]
        if self.loaded and name == self.loaded[0]:
            return
        if not self.unsaved_ok():  # go back to the style being edited
            names = self.names()
            back = names.index(self.current) if self.current in names else None
            self.listbox.selection_clear(0, "end")
            if back is not None:
                self.listbox.selection_set(back)
            return
        self.show(name)
        self.listbox.selection_clear(0, "end")   # Save selected the style it saved
        self.listbox.selection_set(self.names().index(name))

    def start_new(self, name, suffix, prompt):
        if not self.unsaved_ok():
            return
        self.listbox.selection_clear(0, "end")
        self.current = None
        self.put(name, suffix, prompt)
        self.loaded = None  # a new style counts as unsaved
        self.set_editable(True)
        self.delete_btn.configure(state="disabled")
        self.note.set("New style: click Save to add it.")
        self.name_entry.focus_set()
        self.name_entry.select_range(0, "end")

    def new(self):
        self.start_new("My Style", "",
                       "Start with a one-sentence overview, then ...")

    def duplicate(self):
        name, _suffix, prompt = self.fields()
        self.start_new(f"{name} (my version)", "", prompt)

    def save(self):
        name, suffix, prompt = self.fields()
        problem = None
        if not name:
            problem = "Give the style a name."
        elif name in BUILTIN_STYLES:
            problem = f'"{name}" is a built-in style. Choose another name.'
        elif name != self.current and self.custom(name):
            problem = f'There is already a style called "{name}".'
        elif not prompt:
            problem = "Write the instructions for the AI."
        if problem:
            dialogs.showinfo("Can't Save the Style", problem, parent=self.win)
            return False
        # each style needs its own file ending, and never "transcript" (0.73)
        ending = free_suffix(suffix_for(suffix or name), (v for k, v in STYLE_SUFFIX.items() if k != self.current))
        entry = {"name": name, "prompt": prompt, "suffix": ending}
        styles = self.app.custom_styles
        old = self.custom(self.current) if self.current else None
        if old:
            styles[styles.index(old)] = entry
            if self.app.style.get() == self.current:
                self.app.style.set(name)
        else:
            styles.append(entry)
        self.current = name
        self.app.styles_changed()
        self.fill_list(name)
        self.note.set("Saved. Pick it in the Style list.")
        return True

    def save_key(self):
        """Ctrl+S: Save, when there is something that can be saved (not a built-in style)."""
        if str(self.save_btn.cget("state")) != "disabled":
            self.save()

    def delete(self):
        if not self.current:
            return
        if not dialogs.confirm("Delete Style", f'Delete the style "{self.current}"? This can\'t be undone.',
                               "Delete style", parent=self.win, danger=True):
            return
        styles = self.app.custom_styles
        styles.remove(self.custom(self.current))
        self.current = self.loaded = None
        self.app.styles_changed()
        self.fill_list()

    def close(self):
        if self.unsaved_ok():
            self.win.grab_release()
            self.win.destroy()
