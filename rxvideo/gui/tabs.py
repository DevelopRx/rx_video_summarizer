"""The three tabs: Summary, Transcript and Ask video. Each owns its widgets and knows how to
show things; the window (app.py) decides what to show and when."""
import io
import re
import tkinter as tk
import webbrowser
from tkinter import ttk

from .. import shownotes
from ..captions import fmt_ts, time_link
from ..export import links_for_times, summary_date, video_meta
from ..mdtext import CodeFences, escape_html_md, escape_plain
from ..links import url_at
from ..models import Answer
from .markdown_view import MarkdownWriter, markdown_from_box
from .reading import clickable_times, hand_cursor, reading_box
from .summary_editor import SummaryEditor
from .tokens import SPACE
from .widgets import FIND_LIMIT, TagTooltip, Tooltip

try:  # optional: Tkinter can't show JPEG thumbnails without Pillow
    from PIL import Image, ImageTk
except ImportError:
    Image = ImageTk = None


def empty_state(parent, title, text, action=None):
    """What a view shows while there's nothing in it: a heading, one sentence on what goes
    here, and the action that fills it, if there is one: action = (label, command)."""
    frame = ttk.Frame(parent, style="Card.TFrame")
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(0, weight=2)
    frame.rowconfigure(4, weight=3)
    ttk.Label(frame, text=title, style="EmptyTitle.TLabel").grid(row=1, column=0, pady=(0, SPACE.xs))
    note = ttk.Label(frame, text=text, style="Empty.TLabel", justify="center", wraplength=460)
    note.grid(row=2, column=0, padx=SPACE.xl)
    if action:
        ttk.Button(frame, text=action[0], command=action[1], style="Emphasis.TButton").grid(
            row=3, column=0, pady=(SPACE.md, 0))
    return frame


class _NotesWriter(MarkdownWriter):
    """Writes edited show notes: the summary's Markdown, with clickable web addresses."""

    def __init__(self, box, max_seconds, on_link):
        self.box, self.max_seconds, self.on_link = box, max_seconds, on_link

    def line(self, line, extra=()):
        self.fences = CodeFences()   # no code blocks here: the note shows ``` as text
        if self.fences.feed(line):
            self.links(line, extra, lambda text, tags: self.box.insert("end", text, tags))
        else:
            super().line(line, extra)

    def times(self, text, tags):
        self.links(text, tags, super().times)

    def links(self, text, tags, write):
        """text with its web addresses clickable; write(text, tags) writes the rest."""
        for part, is_link in shownotes.link_parts(text):
            if is_link:
                self.on_link(part, tags)
            else:
                write(part, tags)


class _Stack:
    """A reading box with an empty state in the same place: one of them is shown."""

    def _stack(self, parent, box, empty):
        box.grid(row=0, column=0, sticky="nsew")
        empty.grid(row=0, column=0, sticky="nsew")
        parent.rowconfigure(0, weight=1)
        parent.columnconfigure(0, weight=1)
        self._empty = empty

    def show_empty(self, empty):
        (self._empty if empty else self.box.frame).tkraise()


def _style_header(box, fonts, on_open_video):
    """The look of the top lines (_write_header); clicking the link opens the video."""
    box.tag_configure("title", font=fonts["title"], spacing3=SPACE.xxs)
    box.tag_configure("link", underline=True, spacing3=SPACE.sm)
    box.tag_bind("link", "<Button-1>", lambda _e: on_open_video())
    hand_cursor(box, "link")


def _write_header(box, video, created=""):
    """The top lines of the Summary and Transcript tabs: the title, the video's details, the day
    the summary was written (created, if known) and the link."""
    box.insert("end", video.title + "\n", "title")
    meta = video_meta(video)
    if meta:
        box.insert("end", meta + "\n", "meta")
    if summary_date(created):
        box.insert("end", summary_date(created) + "\n", ("meta", "day"))
    box.insert("end", video.url + "\n", "link")


class SummaryTab(_Stack):
    """The video's title, date, link and thumbnail, then the summary, shown as it's written."""

    def __init__(self, notebook, fonts, video_length, on_time, on_open_video, on_paste=None,
                 on_done=None, on_cancel=None, on_day=None):
        self.on_open_video = on_open_video
        self.chapters_shown = False   # the summary shown has the chapters, so the show notes don't
        self.on_day = on_day   # called with the day shown at the top, for the Transcript tab
        self.frame = ttk.Frame(notebook)
        def colors(b, p):
            b.tag_configure("link", foreground=p.accent_text)
            b.tag_configure("weblink", foreground=p.accent_text)

        box = self.box = reading_box(self.frame, fonts, 8, on_time, extra_tags=colors)
        self._stack(self.frame, box, empty_state(
            self.frame, "No summary yet", "Paste a YouTube or Rumble link above and click Summarize. "
            "The summary appears here as it's written.", ("Paste link", on_paste) if on_paste else None))
        self.show_empty(True)
        self.editor = SummaryEditor(self.frame, fonts, on_done, on_cancel)   # shown while editing
        self.editing = False
        _style_header(box, fonts, on_open_video)
        box.tag_configure("thumb", spacing1=SPACE.xxs, spacing3=SPACE.md)
        box.tag_bind("thumb", "<Button-1>", lambda _e: self.on_open_video())
        hand_cursor(box, "thumb")
        self.thumb_tip = TagTooltip(box, "thumb", "Click to open the video.")
        box.tag_configure("weblink", underline=True)
        box.tag_bind("weblink", "<Button-1>", self._open_web_link)
        hand_cursor(box, "weblink")
        self.web_links = {}   # tag name -> address of the show notes' links shown
        self.thumb_photo = None
        self.writer = MarkdownWriter(box, video_length)
        self.head_buf = None   # start of a streamed summary, held back to drop an AI-written title
        self.drop_title = None   # drop_title_heading(text, title) for the streamed start

    def clear(self):
        self.box.delete("1.0", "end")
        self.head_buf = None
        self.chapters_shown = False
        self.web_links = {}
        self.show_empty(True)

    def has_text(self):
        return bool(self.box.get("1.0", "end-1c").strip())

    # ----- editing (0.80) -----
    def edit(self, text, notes=None):
        """Show the editor with the summary's Markdown in it, over the reading box, and the show
        notes under it if they're included (notes: their text)."""
        self.editing = True
        self.editor.frame.grid(row=0, column=0, sticky="nsew")
        self.editor.frame.tkraise()
        self.editor.load(text, notes)

    def stop_editing(self):
        self.editing = False
        self.editor.frame.grid_remove()

    def note(self, text):
        """A gray note at the end."""
        self.show_empty(False)
        self.box.insert("end", text, "muted")
        self.box.see("end")

    def _header(self, video, created=""):
        """The top lines (_write_header) and the thumbnail."""
        self.show_empty(False)
        _write_header(self.box, video, created)
        self._thumbnail(video)
        if self.on_day:
            self.on_day(created)

    def _thumbnail(self, video):
        """The video's thumbnail on a line of its own (click it to open the video)."""
        box, data = self.box, video.thumb_bytes
        if data and Image is not None:
            try:
                img = Image.open(io.BytesIO(data))
                img.thumbnail((560, 315))
                self.thumb_photo = ImageTk.PhotoImage(img)  # keep a reference or Tk drops it
                start = box.index("end-1c")
                box.image_create("end", image=self.thumb_photo)
                box.insert("end", "\n")
                box.tag_add("thumb", start, "end-1c")
                return
            except Exception:
                pass
        if data and Image is None:
            box.insert("end", "Install Pillow to see the thumbnail here:  pip install pillow\n",
                       ("muted", "thumb_placeholder"))

    def begin(self, video):
        """Show the title and thumbnail, then get ready to show the summary as it's written."""
        self.clear()
        self._header(video)
        self.writer.begin()

    def reset_live(self, label, drop_title):
        """A new answer starts streaming (label: a gray note above it, or None)."""
        self.writer.reset(label)
        self.head_buf, self.drop_title = "", drop_title

    def feed(self, piece):
        """Show streamed summary text, leaving out a title line the AI adds at the top."""
        if self.head_buf is not None:
            self.head_buf += piece
            start = self.head_buf.lstrip()
            if "\n" not in start and len(start) < 300:
                return  # the first line isn't finished yet
            piece, self.head_buf = self.drop_title(self.head_buf), None
        self.writer.feed(piece)

    @staticmethod
    def full_text(video, summary, style=None):
        """The summary's Markdown as the tab shows it: the creator's chapters first (unless the
        summary lists its own, as Detailed Notes does), then the summary under the style's
        name. A summary you edited is shown as you left it, chapters or not."""
        text = summary.text
        if not summary.edited and video.chapters and not shownotes.CHAPTERS_HEADING.search(text):
            chapters = "\n".join(f"- [{fmt_ts(t)}] {title}" for t, title in video.chapters)
            heading = f"## {style}\n\n" if style else ""
            text = f"## Chapters\n{chapters}\n\n{heading}{text}"
        return text

    def show(self, video, summary, style=None):
        """Title and date, the thumbnail, the chapters and the summary (full_text), and notes."""
        self.clear()
        self._header(video, summary.created)
        text = self.full_text(video, summary, style)
        self.chapters_shown = shownotes.has_chapter_list(text, video.chapters)
        self.writer.write(text)
        if summary.cut_off:
            self.note("\n[The summary was cut off at the model's output limit. Try "
                      "Regenerate, a shorter style, or a larger context.]\n")
        if summary.incomplete:
            self.note("\n[The connection to the AI ended before it said the summary was "
                      "finished, so it may be incomplete. Try Regenerate.]\n")
        if summary.notes_cut:
            self.note("\n[Some notes on this long video were cut short to fit the model, so "
                      "details may be missing. A larger context helps: load the model with "
                      "more and set the Context box to match.]\n")
        self._show_notes(video)
        self.box.see("1.0")

    def _show_notes(self, video):
        """The show notes under the summary, their links clickable: the video's description (without
        its chapter list if the summary has it, 0.88), or what you made of it. They're tagged
        "shownotes": Copy and Export write them from the video instead (when Show notes is
        checked), so they're left out of the tab's Markdown."""
        lines = shownotes.description_lines(shownotes.shown_text(video, self.chapters_shown))
        if not lines:
            return
        box, tag = self.box, ("shownotes",)
        box.insert("end", "\n")
        box.insert("end", "Show notes\n", ("h", "hl2") + tag)
        writer = _NotesWriter(box, self.writer.max_seconds, self._web_link)
        for line in lines:
            if video.show_notes is not None:   # your headings, bullets, bold, italic and times count
                writer.line(line, tag)
            else:
                writer.links(line, tag, lambda text, tags: box.insert("end", text, tags))
            box.insert("end", "\n", tag)

    def _web_link(self, url, tags):
        name = f"web_{len(self.web_links)}"
        self.web_links[name] = url
        self.box.insert("end", url, ("weblink", name) + tags)

    def _open_web_link(self, _event):
        for name in self.box.tag_names("current"):
            url = self.web_links.get(name, "")
            if url.lower().startswith(("https://", "http://")):
                webbrowser.open(url)
                return

    def markdown(self, url, image_md, header=True):
        """The tab as Markdown. header=False: only the summary."""
        return markdown_from_box(self.box, url, image_md, header)


class TranscriptTab(_Stack):
    """The title, details and link (0.86), then the transcript in timestamped paragraphs, with
    the creator's chapters and Find."""

    def __init__(self, notebook, fonts, video_length, on_time, find_key="Ctrl+F", on_open_video=lambda: None):
        self.fonts, self.video_length = fonts, video_length
        frame = self.frame = ttk.Frame(notebook)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        stack = ttk.Frame(frame)
        stack.grid(row=0, column=0, sticky="nsew")
        find_row = ttk.Frame(frame)
        find_row.grid(row=1, column=0, sticky="ew", pady=(SPACE.xs, 0))

        def colors(b, p):
            b.tag_configure("found", background=p.find, foreground=p.text)
            b.tag_configure("found_cur", background=p.find_current, foreground=p.text)
            b.tag_configure("chapter", foreground=p.accent_text)
            b.tag_configure("link", foreground=p.accent_text)

        box = self.box = reading_box(stack, fonts, 6, on_time, extra_tags=colors)
        self._stack(stack, box, empty_state(
            stack, "No transcript yet", "The transcript appears here in timestamped paragraphs, with the "
            "video's chapters, once a video is summarized or opened from Recent."))
        self.show_empty(True)
        ttk.Label(find_row, text="Find").pack(side="left")
        self.find_text = tk.StringVar()
        self.find_entry = ttk.Entry(find_row, textvariable=self.find_text, width=30)
        self.find_entry.pack(side="left", padx=(SPACE.xs, SPACE.xs))
        Tooltip(self.find_entry, f"Search the transcript ({find_key}). Enter: next match. "
                                 "Shift+Enter: previous match.")
        self.find_entry.bind("<Return>", lambda _e: self.find_next(1))
        self.find_entry.bind("<Shift-Return>", lambda _e: self.find_next(-1))
        ttk.Button(find_row, text="Previous", command=lambda: self.find_next(-1)).pack(side="left")
        ttk.Button(find_row, text="Next", command=lambda: self.find_next(1)).pack(side="left", padx=(SPACE.xs, 0))
        self.find_count = tk.StringVar()
        ttk.Label(find_row, textvariable=self.find_count, style="Muted.TLabel").pack(side="left", padx=(SPACE.sm, 0))
        self.found, self.found_i = [], -1
        self.find_text.trace_add("write", lambda *_: self.find_all())
        box.tag_configure("para", spacing3=SPACE.xs)
        box.tag_configure("chapter", spacing1=SPACE.sm, spacing3=SPACE.xxs)
        clickable_times(box, "chapter", on_time)
        _style_header(box, fonts, on_open_video)
        self.day = ""       # when the summary on the Summary tab was written
        self.state = None   # (header, paragraphs) shown, for the export
        self.key = None     # the video shown
        self.set_indent()

    def set_indent(self):
        """Times in a column: text starts at the same place after every time, and wrapped
        lines line up under the text, not under the time."""
        font = self.fonts["text"]
        indent = font.measure("00:00:00" if self.video_length() >= 3600 else "00:00") + font.measure("   ")
        self.box.configure(tabs=(indent,))
        self.box.tag_configure("para", lmargin2=indent)

    def clear(self):
        self.box.delete("1.0", "end")
        self.state = self.key = None
        self.day = ""
        self.show_empty(True)
        if self.find_text.get().strip():
            self.find_all(scroll=False)

    def set_day(self, created):
        """The Summary tab shows a summary written on this day ("": none yet): say so here too,
        leaving the rest, and where you are in it, as it is."""
        self.day, box = created, self.box
        if self.key is None:
            return
        old = box.tag_ranges("day")
        if old:
            box.delete(old[0], old[1])
        if summary_date(created):
            box.insert(box.tag_ranges("link")[0], summary_date(created) + "\n", ("meta", "day"))
        if self.find_text.get().strip():
            self.find_all(scroll=False)

    def show(self, video, translating=False, partial=None):
        """The top lines, then timestamped paragraphs (click a time to open the video there). Translated
        transcripts start with 'Translated from: <language>'."""
        language = video.language or "another language"
        original = video.paras or ((0, video.text),)
        translated = video.paras_en or (((0, video.text_en),) if video.text_en else None)
        footer = ""
        if video.is_english:
            header, paras = "", original
        elif partial:
            so_far, i, n = partial
            header, paras = f"Translated from: {language}", so_far
            footer = f"[Translating... {i} of {n} parts done]"
        elif translated:
            header, paras = f"Translated from: {language}", translated
        elif translating:
            header = (f"Transcript in {language}. It is being translated into English and will "
                      f"appear here when ready.")
            paras = original
        else:
            header, paras = f"Transcript in {language} (not translated)", original
        place = self._place() if self.key == video.key else None
        self.state, self.key = (header, paras), video.key
        self.show_empty(False)
        box = self.box
        box.delete("1.0", "end")
        _write_header(box, video, self.day)
        if header:
            box.insert("end", header + "\n\n", "meta")
        limit = video.duration
        self.set_indent()
        chapters = list(video.chapters)
        for t, text in paras:
            while chapters and chapters[0][0] <= t + 1:  # chapter headings (click to open there)
                start, title = chapters.pop(0)
                box.insert("end", title + "\n", ("h", "chapter", f"ts_{start}"))
            if len(paras) > 1 or t:
                secs = int(t)
                if not limit or secs <= limit + 5:  # the time, then a tab to the text column
                    box.insert("end", fmt_ts(secs), ("ts", f"ts_{secs}", "para"))
                    box.insert("end", "\t", "para")
            box.insert("end", text + "\n", "para")
        if footer:
            box.insert("end", "\n" + footer, "muted")
        if self.find_text.get().strip():
            self.find_all(scroll=False)  # keep search matches highlighted
        if place:
            self._go_back(*place)

    def _place(self):
        """What's at the top of the box: (the time of its paragraph or None, how many characters
        further on, the index). A translation in parts writes the box again and again (0.89)."""
        top = self.box.index("@0,0")
        found = self.box.tag_prevrange("ts", f"{top} lineend")
        if not found:
            return None, 0, top
        tag = next((t for t in self.box.tag_names(found[0]) if t.startswith("ts_")), None)
        lines = int(top.split(".")[0]) - int(found[0].split(".")[0])
        return tag, int(top.split(".")[1]) if not lines else 0, top

    def _go_back(self, tag, chars, top):
        """The paragraph that was at the top, there again; if it isn't there (yet), the same line."""
        box = self.box
        starts = [str(i) for i in box.tag_ranges(tag)[::2]] if tag else []
        start = next((i for i in starts if "ts" in box.tag_names(i)), None)
        if start:
            line = start.split(".")[0]
            top = f"{line}.{min(chars, int(box.index(f'{line}.end').split('.')[1]))}"
        box.yview(top)

    def markdown(self, video):
        """The transcript shown, as Markdown with timestamps linked to the video."""
        if not self.state or not video:
            return ""
        header, paras = self.state
        lines = [escape_plain(header), ""] if header else []
        chapters = list(video.chapters)
        for t, text in paras:
            while chapters and chapters[0][0] <= t + 1:
                _start, title = chapters.pop(0)
                lines += [f"### {escape_plain(title)}", ""]
            stamp = f"{time_link(fmt_ts(t), url_at(video.url, t))}  " if (len(paras) > 1 or t) and video.url else ""
            # captions can hold HTML and Markdown images: show them as text, never run or load them
            lines += [f"{stamp}{escape_plain(text)}", ""]
        return "\n".join(lines).strip()

    # ----- Find -----
    def open_find(self):
        self.find_entry.focus_set()
        self.find_entry.select_range(0, "end")

    def find_all(self, scroll=True):
        """Highlight every match of the Find box (not case-sensitive)."""
        box = self.box
        box.tag_remove("found", "1.0", "end")
        box.tag_remove("found_cur", "1.0", "end")
        self.found = []
        needle = self.find_text.get()
        if not needle.strip():
            self.find_count.set("")
            self.found_i = -1
            return
        count, index = tk.IntVar(), "1.0"
        while len(self.found) < FIND_LIMIT:
            pos = box.search(needle, index, stopindex="end", nocase=True, count=count)
            if not pos or not count.get():
                break
            end = f"{pos}+{count.get()}c"
            self.found.append((pos, end))
            box.tag_add("found", pos, end)
            index = end
        if not self.found:
            self.find_count.set("No matches")
            self.found_i = -1
        elif scroll:  # go to the first match from the top of what's on screen
            top = box.index("@0,0")
            first = next((i for i, (pos, _) in enumerate(self.found) if box.compare(pos, ">=", top)), 0)
            self.found_i = first - 1
            self.find_next(1)
        else:
            self.found_i = min(max(self.found_i, 0), len(self.found) - 1)
            self._show_match(scroll=False)

    def find_next(self, step):
        if not self.found:
            return
        self.found_i = (self.found_i + step) % len(self.found)
        self._show_match()

    def _show_match(self, scroll=True):
        box = self.box
        box.tag_remove("found_cur", "1.0", "end")
        pos, end = self.found[self.found_i]
        box.tag_add("found_cur", pos, end)
        if scroll:
            box.see(pos)
        more = "+" if len(self.found) >= FIND_LIMIT else ""
        self.find_count.set(f"{self.found_i + 1} of {len(self.found)}{more}")


HINT = ("Ask anything about the video, for example \"What does she say about costs?\" or \"Which tools "
        "are recommended?\". Answers come from the transcript; click a time to open the video at that point.\n")


_QUESTION = re.compile(r"^\*\*Q:\s*(.*?)\s*\*\*\s*$")   # a question's line in the editor and in notes
NO_QUESTION = "My notes"   # the question given to text you put above the first question


class AskTab:
    """Questions about the video and their answers, with the question box. Edit Q&A (0.87) turns
    the tab into an editor for them, as Edit summary does for the summary."""

    def __init__(self, notebook, fonts, video_length, on_time, on_ask, on_clear, on_edit=None,
                 on_done=None, on_cancel=None):
        frame = self.frame = ttk.Frame(notebook)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        row = ttk.Frame(frame)
        self.box = reading_box(frame, fonts, 6, on_time)
        self.box.grid(row=0, column=0, sticky="nsew")
        self.editor = SummaryEditor(frame, fonts, on_done, on_cancel)   # shown while editing
        self.editing = False
        row.grid(row=1, column=0, sticky="ew", pady=(SPACE.xs, 0))
        ttk.Label(row, text="Your question").pack(side="left")
        clear_btn = ttk.Button(row, text="Clear questions", command=on_clear)
        clear_btn.pack(side="right", padx=(SPACE.xs, 0))
        Tooltip(clear_btn, "Forget the questions and answers about this video.")
        self.edit_btn = ttk.Button(row, text="Edit Q&A", command=on_edit, state="disabled")
        self.edit_btn.pack(side="right", padx=(SPACE.xs, 0))
        Tooltip(self.edit_btn, "Change the questions and answers yourself, or take some out. Export "
                               "Markdown then saves them as you left them, if Q&A is checked.")
        self.ask_btn = ttk.Button(row, text="Ask", command=on_ask, state="disabled", style="Emphasis.TButton")
        self.ask_btn.pack(side="right", padx=(SPACE.xs, 0))
        self.question = tk.StringVar()
        self.entry = ttk.Entry(row, textvariable=self.question)
        self.entry.pack(side="left", fill="x", expand=True, padx=(SPACE.xs, 0))
        self.entry.bind("<Return>", lambda _e: on_ask())
        Tooltip(self.entry, "Ask anything about the video and press Enter. Follow-up questions remember "
                            "the earlier ones.")
        self.writer = MarkdownWriter(self.box, video_length)

    # ----- editing (0.87) -----
    def edit(self, history):
        """Show the editor with the questions and answers in it, over the reading box."""
        self.editing = True
        self.editor.frame.grid(row=0, column=0, sticky="nsew")
        self.editor.frame.tkraise()
        self.editor.load(self.edit_text(history))

    def stop_editing(self):
        self.editing = False
        self.editor.frame.grid_remove()

    @staticmethod
    def edit_text(history):
        """The questions and answers as the editor's text: each question on a line of its own,
        **Q: like this**, as in the note, with its answer under it."""
        return "\n\n".join(f"**Q: {' '.join(question.split())}**\n\n{answer.text.strip()}".rstrip()
                           for question, answer in history)

    @staticmethod
    def edited_history(text, history):
        """The questions and answers back from the editor's text. An answer keeps what the server
        said about it (cut off, incomplete), found by its question, or by its text if you changed
        the question."""
        found = []   # [question, lines of the answer]
        for line in text.split("\n"):
            m = _QUESTION.match(line)
            if m:
                found.append([m.group(1) or NO_QUESTION, []])
            elif found:
                found[-1][1].append(line)
            elif line.strip():   # above the first question
                found.append([NO_QUESTION, [line]])
        left, result = list(history), []
        for question, lines in found:
            words = "\n".join(lines).strip()
            before = next((qa for qa in left if " ".join(qa[0].split()) == question), None) or \
                next((qa for qa in left if words and qa[1].text.strip() == words), None)
            if before:
                left.remove(before)
            result.append((question, before[1].with_text(words) if before else Answer(words)))
        return result

    def show(self, history):
        """The questions asked about the video (or how to start), ready for the next answer."""
        box = self.box
        box.delete("1.0", "end")
        if not history:
            box.insert("end", HINT, "muted")
        for question, answer in history:
            self.write_question(question)
            self.writer.write(answer.text)
            if answer.cut_off:
                box.insert("end", "[Cut off at the model's output limit.]\n", "muted")
            elif answer.incomplete:
                box.insert("end", "[The answer may be incomplete: the connection ended early.]\n", "muted")
        self.writer.begin()

    def write_question(self, question):
        box = self.box
        if box.get("1.0", "end-1c").startswith("Ask anything"):
            box.delete("1.0", "end")
        box.insert("end", ("\n" if box.get("1.0", "end-1c").strip() else "") + f"You: {question}\n", "you")

    def start_answer(self, question):
        self.write_question(question)
        self.writer.begin()
        self.box.see("end")

    def note(self, text):
        self.box.insert("end", text, "muted")
        self.writer.begin()

    def take_question(self):
        question = self.question.get().strip()
        self.question.set("")
        return question

    def set_ready(self, ready):
        self.ask_btn.configure(state="normal" if ready else "disabled")

    @staticmethod
    def markdown(history, url, video_length):
        if not history:
            return ""
        parts = []
        for question, answer in history:
            parts += [f"**Q: {escape_plain(question)}**", "",
                      links_for_times(escape_html_md(answer.text), url, video_length), ""]
        return "\n".join(parts).strip()
