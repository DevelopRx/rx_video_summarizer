"""The menu bar: every command of the window, with its shortcut shown the way the system shows
it (Ctrl+S, or Cmd+S on macOS). Menu items are in title case, and those that open a dialog
end with "...". On macOS, About, Settings and Quit are in the app's own menu instead."""
import tkinter as tk

from . import conventions as osc
from .settings_panel import APPEARANCES


class MenuBar:
    def __init__(self, app):
        self.app = app
        root = app.root
        bar = self.bar = tk.Menu(root, tearoff=0)
        osc.install_mac_app_menu(root, bar, on_about=app.show_about, on_settings=app.open_settings,
                                 on_quit=app.on_close)
        self.file = self._menu("File")
        self.file.add_command(label="Export Markdown", accelerator=osc.accel("S"), command=app.export_markdown)
        self.file.add_command(label="Copy Note as Markdown", accelerator=osc.accel("C", shift=True),
                              command=app.copy_summary)
        self.file.add_command(label="Open Output Folder", command=app.open_output_dir)
        self.file.add_separator()
        self.file.add_command(label="Rebuild Library from Folder...", command=app.rebuild_library)
        if osc.IS_WIN:
            self.file.add_separator()
            self.file.add_command(label=osc.SETTINGS_LABEL, accelerator=osc.accel("comma"),
                                  command=app.open_settings)
        if not osc.IS_MAC:
            self.file.add_separator()
            self.file.add_command(label=osc.QUIT_LABEL, accelerator="Alt+F4" if osc.IS_WIN else osc.accel("Q"),
                                  command=app.on_close)

        edit = self.edit = self._menu("Edit")
        for label, event, key in (("Cut", "<<Cut>>", "X"), ("Copy", "<<Copy>>", "C"),
                                  ("Paste", "<<Paste>>", "V"), ("Select All", "<<SelectAll>>", "A")):
            edit.add_command(label=label, accelerator=osc.accel(key),
                             command=lambda e=event: self._to_focus(e))
        edit.add_separator()
        edit.add_command(label="Paste Video Link", accelerator=osc.accel("V", shift=True),
                         command=app.paste_link_box)
        edit.add_command(label="Find in Transcript", accelerator=osc.accel("F"), command=app.open_find)
        edit.add_separator()
        edit.add_command(label="Edit Summary", accelerator=osc.accel("E"), command=app.edit_summary)
        edit.add_command(label="Edit Questions and Answers", command=app.edit_questions)
        edit.add_command(label="Restore Original Show Notes...", command=app.restore_show_notes)
        edit.add_command(label="Edit Styles...", command=app.edit_styles)
        if osc.IS_LINUX:
            edit.add_separator()
            edit.add_command(label=osc.SETTINGS_LABEL, accelerator=osc.accel("comma"), command=app.open_settings)

        view = self._menu("View")
        for i, name in enumerate(("Summary", "Transcript", "Ask Video")):
            view.add_command(label=name, accelerator=osc.accel(str(i + 1)), command=lambda n=i: app.select_tab(n))
        view.add_separator()
        appearance = tk.Menu(view, tearoff=0)
        for value, label in APPEARANCES:
            appearance.add_radiobutton(label=label, value=value, variable=app.appearance,
                                       command=app.set_appearance)
        view.add_cascade(label="Appearance", menu=appearance)
        view.add_checkbutton(label="Show Settings", variable=app.settings_open,
                             command=lambda: app.show_settings(app.settings_open.get()))
        view.add_separator()
        view.add_command(label="Larger Text", accelerator=osc.accel("plus"), command=lambda: app.zoom_text(1))
        view.add_command(label="Smaller Text", accelerator=osc.accel("minus"), command=lambda: app.zoom_text(-1))
        view.add_command(label="Normal Text Size", accelerator=osc.accel("0"), command=lambda: app.zoom_text(0))
        view.add_checkbutton(label="Larger Buttons and Labels", variable=app.larger_ui, command=app.apply_ui_size)

        video = self.video = self._menu("Video")
        video.add_command(label="Summarize", accelerator=osc.accel("Return"), command=app.start)
        video.add_command(label="Regenerate", accelerator=osc.accel("R"), command=app.regenerate)
        video.add_command(label="Stop", accelerator="Esc", command=app.stop)
        video.add_command(label="Clear", command=app.clear_window)
        video.add_separator()
        recent = tk.Menu(video, tearoff=0, font="AppMenu", postcommand=lambda: app.fill_recent_menu(recent))
        video.add_cascade(label="Recent Videos", menu=recent)
        video.add_command(label="Library...", accelerator=osc.accel("K"), command=app.search_library)
        video.add_command(label="Remove from Library...", command=app.remove_from_library)
        video.add_separator()
        video.add_command(label="Ask a Question", accelerator=osc.accel("3"), command=lambda: app.select_tab(2))
        video.add_command(label="Clear Questions", command=app.clear_questions)

        helpm = self._menu("Help")
        helpm.add_command(label="Read Me", accelerator="F1", command=app.open_readme)
        helpm.add_command(label="Check Setup...", command=app.check_setup)
        helpm.add_command(label="Open Log File", command=app.open_log)
        if not osc.IS_MAC:
            helpm.add_separator()
            helpm.add_command(label="About Rx Video Summarizer", command=app.show_about)
        root.configure(menu=bar)
        self.update_state()

    def _menu(self, label):
        menu = tk.Menu(self.bar, tearoff=0)
        self.bar.add_cascade(label=label, menu=menu)
        return menu

    def _to_focus(self, event):
        """Cut, Copy, Paste and Select All act on the box that has the keyboard."""
        widget = self.app.root.focus_get()
        if widget is not None:
            widget.event_generate(event)

    def update_state(self):
        """Gray out what can't be done while a job runs, and Stop while none does."""
        busy = self.app.busy
        for label, enabled in (("Summarize", not busy), ("Regenerate", not busy), ("Stop", busy),
                               ("Clear", not busy), ("Recent Videos", not busy)):
            self.video.entryconfigure(label, state="normal" if enabled else "disabled")
        self.edit.entryconfigure("Edit Summary", state=str(self.app.edit_btn.cget("state")))
        self.edit.entryconfigure("Edit Questions and Answers", state=str(self.app.ask_tab.edit_btn.cget("state")))
