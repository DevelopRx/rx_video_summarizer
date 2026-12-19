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
from ..mdtext import escape_html_md, escape_plain
from ..links import url_at
from .markdown_view import MarkdownWriter, markdown_from_box
from .reading import clickable_times, hand_cursor, reading_box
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


class SummaryTab(_Stack):
    """The video's title, date, link and thumbnail, then the summary, shown as it's written."""

    def __init__(self, notebook, fonts, video_length, on_time, on_open_video, on_paste=None):
        self.on_open_video = on_open_video
        self.frame = ttk.Frame(notebook)
        def colors(b, p):
            b.tag_configure("link", foreground=p.accent_text)
            b.tag_configure("weblink", foreground=p.accent_text)

        box = self.box = reading_box(self.frame, fonts, 8, on_time, extra_tags=colors)
        self._stack(self.frame, box, empty_state(
            self.frame, "No summary yet", "Paste a YouTube or Rumble link above and click Summarize. "
            "The summary appears here as it's written.", ("Paste link", on_paste) if on_paste else None))
        self.show_empty(True)
        box.tag_configure("title", font=fonts["title"], spacing3=SPACE.xxs)
        box.tag_configure("link", underline=True, spacing3=SPACE.sm)
        box.tag_configure("thumb", spacing1=SPACE.xxs, spacing3=SPACE.md)
        for tag in ("link", "thumb"):
            box.tag_bind(tag, "<Button-1>", lambda _e: self.on_open_video())
            hand_cursor(box, tag)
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
        self.web_links = {}
        self.show_empty(True)

    def has_text(self):
        return bool(self.box.get("1.0", "end-1c").strip())

    def note(self, text):
        """A gray note at the end."""
        self.show_empty(False)
        self.box.insert("end", text, "muted")
        self.box.see("end")

    def _header(self, video, created=""):
        """The title, the video's details, the day the summary was written (created, if
        known), the link and the thumbnail."""
        self.show_empty(False)
        box = self.box
        box.insert("end", video.title + "\n", "title")
        meta = video_meta(video)
        if meta:
            box.insert("end", meta + "\n", "meta")
        if summary_date(created):
            box.insert("end", summary_date(created) + "\n", "meta")
        box.insert("end", video.url + "\n", "link")
        self._thumbnail(video)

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

    def show(self, video, summary, style=None):
        """Title and date, the thumbnail, the creator's chapters (unless the summary lists its
        own, as Detailed Notes does), then the summary under the style's name, and notes."""
        self.clear()
        self._header(video, summary.created)
        text = summary.text
        if video.chapters and not re.search(r"(?im)^#{1,6}\s*\**\s*chapters\b", text):
            chapters = "\n".join(f"- [{fmt_ts(t)}] {title}" for t, title in video.chapters)
            heading = f"## {style}\n\n" if style else ""
            text = f"## Chapters\n{chapters}\n\n{heading}{text}"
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
        """The video's whole description, under the summary, its links clickable. It's tagged
        "shownotes": Copy and Export write it from the video instead (when Show notes is
        checked), so this part of the box is left out of the tab's Markdown."""
        lines = shownotes.description_lines(getattr(video, "description", ""))
        if not lines:
            return
        box, tag = self.box, ("shownotes",)
        box.insert("end", "\n")
        box.insert("end", "Show notes\n", ("h", "hl2") + tag)
        for line in lines:
            for text, is_link in shownotes.link_parts(line):
                if is_link:
                    name = f"web_{len(self.web_links)}"
                    self.web_links[name] = text
                    box.insert("end", text, ("weblink", name) + tag)
                else:
                    box.insert("end", text, tag)
            box.insert("end", "\n", tag)

    def _open_web_link(self, _event):
        for name in self.box.tag_names("current"):
            url = self.web_links.get(name, "")
            if url.lower().startswith(("https://", "http://")):
                webbrowser.open(url)
                return

    def markdown(self, url, image_md):
        """The tab as Markdown."""
        return markdown_from_box(self.box, url, image_md)


class TranscriptTab(_Stack):
    """The transcript in timestamped paragraphs, with the creator's chapters and Find."""

    def __init__(self, notebook, fonts, video_length, on_time, find_key="Ctrl+F"):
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
        self.show_empty(True)
        if self.find_text.get().strip():
            self.find_all(scroll=False)

    def show(self, video, translating=False, partial=None):
        """Timestamped paragraphs (click a time to open the video there). Translated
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
        self.state, self.key = (header, paras), video.key
        self.show_empty(False)
        box = self.box
        box.delete("1.0", "end")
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


class AskTab:
    """Questions about the video and their answers, with the question box."""

    def __init__(self, notebook, fonts, video_length, on_time, on_ask, on_clear):
        frame = self.frame = ttk.Frame(notebook)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        row = ttk.Frame(frame)
        self.box = reading_box(frame, fonts, 6, on_time)
        self.box.grid(row=0, column=0, sticky="nsew")
        row.grid(row=1, column=0, sticky="ew", pady=(SPACE.xs, 0))
        ttk.Label(row, text="Your question").pack(side="left")
        clear_btn = ttk.Button(row, text="Clear questions", command=on_clear)
        clear_btn.pack(side="right", padx=(SPACE.xs, 0))
        Tooltip(clear_btn, "Forget the questions and answers about this video.")
        self.ask_btn = ttk.Button(row, text="Ask", command=on_ask, state="disabled", style="Emphasis.TButton")
        self.ask_btn.pack(side="right", padx=(SPACE.xs, 0))
        self.question = tk.StringVar()
        self.entry = ttk.Entry(row, textvariable=self.question)
        self.entry.pack(side="left", fill="x", expand=True, padx=(SPACE.xs, 0))
        self.entry.bind("<Return>", lambda _e: on_ask())
        Tooltip(self.entry, "Ask anything about the video and press Enter. Follow-up questions remember "
                            "the earlier ones.")
        self.writer = MarkdownWriter(self.box, video_length)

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
