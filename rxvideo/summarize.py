"""Summaries, translations and answers to questions, sized to fit the model's context."""
import datetime
import logging
import math
import re
from collections import deque

from .ai_client import chat
from .captions import (
    fmt_ts,
    parse_timestamped,
    parse_ts,
    tidy_timestamps,
    timestamped,
    transcript_for_ai,
)
from .config import (
    ASSUMED_CONTEXT,
    CHARS_PER_TOKEN,
    LANGUAGE,
    MAX_CHUNK_CHARS,
    MIN_CHUNK_CHARS,
    TEMPERATURE,
    TRANSLATE_CHUNK_CHARS,
)
from .errors import Canceled, ContextOverflow, ContextTooSmall
from .export import safe_name, shorten_title
from . import shownotes
from .stylebook import style_spec

log = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You summarize online videos from their transcripts. Auto-generated captions "
    "may lack punctuation and contain mis-heard words; infer the intended meaning, "
    "but use only information that is in the transcript and do not add outside "
    "facts. Format the answer with simple Markdown: '## ' and '### ' headings, '- ' bullet "
    "points, '1. ' numbered items and **bold**. Write every timestamp in square brackets "
    "exactly as the transcript writes them: [m:ss], or [h:mm:ss] after the first hour "
    "(for example [4:05] or [1:02:30]). A timestamp goes before the text it belongs to, at "
    "the start of the heading or list item, never after it; give one time, not a range, "
    "and don't put it in parentheses or bold. Don't start with a title (the video title is "
    "already shown above the summary), an introduction such as 'Here is the summary', or "
    "end with closing remarks or offers.")


QA_SYSTEM_PROMPT = (
    "You answer questions about an online video using its transcript. Lines start "
    "with timestamps like [12:34]. Answer only from the transcript; if it doesn't "
    "cover the question, say so. When asked where to find something the video mentions, "
    "you may give a link from the video's description, exactly as written. Be concise. When you refer to a specific part of "
    "the video, include its timestamp in square brackets, e.g. [12:34]. Use simple "
    "Markdown.")


def written_language(video, translate):
    """The language to write a video's summary, note name and answers in: English, or without
    Translate (in Settings) the video's own (0.90)."""
    if translate or video.is_english:
        return LANGUAGE
    if not video.language or video.language == "an unknown language":
        return "the language the speaker uses in the transcript"
    return video.language


def clean_ai_name(text):
    """Turn the model's reply into a usable name, or '' if it isn't one."""
    line = next((ln for ln in (text or "").splitlines() if ln.strip()), "").strip()
    line = re.sub(r"^(suggested\s+)?(file\s*name|note\s*name|name|title)\s*:\s*", "", line, flags=re.I)
    line = re.sub(r"\.(md|txt)$", "", line.strip(" \"'`*#_.“”‘’"), flags=re.I)
    name = safe_name(line.replace("_", " "), limit=60)
    if not line or name == "Untitled video" or len(name.split()) > 10:
        return ""
    return name


def suggest_short_name(video, summary, endpoint, language=LANGUAGE, cancel=None):
    """Ask the AI for a 2-6 word name for the files; fall back to shortening the title."""
    prompt = (
        f"Video title: {video.title}\n\nSummary:\n{str(summary or '')[:2000]}\n\n"
        "Write a short, descriptive name for a note about this video. It will be used as a "
        "file and folder name. Use 2 to 6 words in Title Case. Leave out the channel name, "
        f"emojis, quotes and punctuation. Write it in {language or 'English'}. "
        "Reply with the name only."
    )
    try:
        name = clean_ai_name(chat(endpoint, [{"role": "user", "content": prompt}], cancel=cancel).text)
    except Canceled:
        raise
    except Exception:
        log.info("The AI couldn't suggest a note name; using the title", exc_info=True)
        name = ""
    return name or shorten_title(video.title)


def _is_title_line(line, title):
    """True for a heading the AI added as a title, e.g. '# Solar Panels Explained — Notes'."""
    s = line.strip()
    m = re.match(r"^#{1,6}\s+(.+)$", s) or re.match(r"^\*\*([^*]+)\*\*:?$", s)
    if not m:
        return False
    head = m.group(1).strip(" *#:")
    if re.search(r"\s[—–-]\s*(notes|summary|key points|key moments|detailed notes|"
                 r"short summary|list from title|list|takeaways|overview)$", head, re.I):
        return True
    title_words = set(re.findall(r"\w+", (title or "").lower()))
    head_words = set(re.findall(r"\w+", head.lower()))
    need = min(len(title_words), max(2, math.ceil(len(title_words) * 0.6)))
    extra = head_words - title_words - {"notes", "summary", "of", "the", "video", "a", "an"}
    # mostly the video's title, with at most one other word ('Solar panels: how they
    # work' is a section heading, not a copy of the title 'Solar Panels')
    return bool(title_words) and len(title_words & head_words) >= need and len(extra) <= 1


def drop_title_heading(answer, title):
    """The answer without a title line the AI put at its top (the window already shows the
    video title). Every flag of the Answer is kept."""
    lines = answer.text.split("\n")
    first = next((i for i, line in enumerate(lines) if line.strip()), None)
    if first is None or not _is_title_line(lines[first], title):
        return answer
    return answer.with_text("\n".join(lines[first + 1:]).lstrip("\n"))


def chunk_chars_for(context_tokens):
    """How many characters of transcript fit in one request, leaving room for the
    instructions and the answer."""
    context_tokens = context_tokens or ASSUMED_CONTEXT
    reserve = min(4096, max(1024, context_tokens // 4))   # room for the answer
    usable = context_tokens - reserve - 800                # and for the instructions
    return int(max(MIN_CHUNK_CHARS, min(MAX_CHUNK_CHARS, usable * CHARS_PER_TOKEN)))


# --------------------------------------------------------------------------
# Summarizing
# --------------------------------------------------------------------------
def split_text(text, limit):
    """Split text into roughly equal parts no longer than limit, at line breaks or
    sentence ends when possible."""
    if len(text) <= limit:
        return [text]
    size = math.ceil(len(text) / math.ceil(len(text) / limit))
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            for sep in ("\n", ". ", " "):
                cut = text.rfind(sep, start + size // 2, end)
                if cut != -1:
                    end = cut + 1
                    break
        piece = text[start:end].strip()
        if chunks and len(piece) < size // 4:  # don't send a tiny leftover on its own
            chunks[-1] += ("\n" if "\n" in piece or "\n" in chunks[-1] else " ") + piece
        elif piece:
            chunks.append(piece)
        start = end
    return chunks


SMALLER_PARTS = "The transcript didn't fit in the model's context; trying again in smaller parts"


MAX_MERGE_ROUNDS = 6   # long videos: rounds of merging notes before the final summary


NOTE_SPLITS = 2        # notes cut off at the output limit: split that part again, at most this often


def shorten_to(text, limit):
    """text cut to about limit characters, at a line break or word if possible, marked [...]."""
    if len(text) <= limit:
        return text
    limit = max(200, limit - 6)
    cut = text.rfind("\n", limit // 2, limit)
    if cut == -1:
        cut = text.rfind(" ", limit // 2, limit)
    return text[:cut if cut != -1 else limit].rstrip() + "\n[...]"


def merge_groups(notes, budget):
    """Neighboring notes in groups of at least two whose text fits in budget; when two
    don't fit, each is shortened to its share. Every round of merging therefore at
    least halves the number of notes, so it always finishes.
    Returns (groups, whether any note was shortened)."""
    join = lambda ns: "\n\n".join(ns)
    groups, current = [], []
    for n in notes:
        if len(current) >= 2 and len(join(current + [n])) > budget:
            groups.append(current)
            current = []
        current.append(n)
    if len(current) == 1 and groups:
        groups[-1].append(current[0])
    else:
        groups.append(current)
    fitted = [g if len(join(g)) <= budget else [shorten_to(n, budget // len(g) - 4) for n in g]
              for g in groups]
    return fitted, fitted != groups


class _Sizes:
    """How much text goes into one request while a video is summarized. When the server
    says a request didn't fit, shrink() makes the following requests smaller."""

    def __init__(self, chunk, budget, service):
        self.chunk = chunk     # transcript characters per part
        self.budget = budget   # characters of notes per merging or final request
        self.service = service

    def shrink(self, size):
        """A request with `size` characters of text didn't fit: make parts and merges
        smaller than that. Raises ContextTooSmall when they can't get any smaller."""
        chunk = max(MIN_CHUNK_CHARS, min(self.chunk, size) // 2)
        budget = max(MIN_CHUNK_CHARS, min(self.budget, size) // 2)
        if (chunk, budget) == (self.chunk, self.budget):
            raise ContextTooSmall(service=self.service)
        self.chunk, self.budget = chunk, budget


def _letter(i):
    return chr(ord("a") + i % 26)


class Summarizer:
    """Summarizes one video in one style. A transcript that fits in one request is summarized
    directly. A longer one is read in parts: notes on each part (read_part), then the notes
    are combined into one summary (combine), merging neighboring notes first while they're
    too long for one request. When the server says a request didn't fit, only that request
    is made smaller and sent again; notes already written are kept."""

    def __init__(self, video, spec, endpoint, *, progress=None, stream=None, temperature=TEMPERATURE,
                 context_tokens=None, chunk_chars=None, cancel=None, language=LANGUAGE):
        self.language = language
        self.video, self.spec, self.endpoint = video, spec, endpoint
        self.progress = progress or print
        self.stream, self.temperature = stream, temperature
        self.context_tokens, self.cancel = context_tokens, cancel
        budget = chunk_chars_for(context_tokens)
        self.sizes = _Sizes(min(chunk_chars or budget, budget), budget, endpoint.label)
        self.header = f"Video title: {video.title}\n" + (f"Channel: {video.channel}\n" if video.channel else "")
        # the description's own words, without its ads and links: names and context (shownotes.py)
        self.header += shownotes.prompt_text(shownotes.for_video(video))
        self.task = f"{spec.prompt} Write the summary in {language}."
        if language != LANGUAGE:
            self.task += " Write the headings in that language too"
            # the window knows a summary's own chapter list by this heading (shownotes.py)
            self.task += (", except '## Chapters': keep that one exactly as it is."
                          if "## Chapters" in spec.prompt else ".")
        if video.chapters:   # the creator's own chapters, with their start times
            listing = "\n".join(f"- [{fmt_ts(start)}] {title}" for start, title in video.chapters)
            self.header += f"The video's own chapters (from its creator):\n{listing}\n"
            self.task += (" The video's own chapters are listed above and marked with '## Chapter:' lines "
                          "in the transcript; use them to organize the summary where that helps.")
        self.keep_times = (" Keep the [m:ss] timestamps of the important moments and of where each "
                           "topic begins.")
        self.notes_cut = []   # what was cut short on the way, so the summary can say details may be missing
        self.total = 0

    def run(self):
        """The summary, as an Answer."""
        text = transcript_for_ai(self.video, with_timestamps=True)   # every style gets the times
        if len(text) <= self.sizes.chunk:
            summary = self._whole(text)
            if summary is not None:
                return summary
        parts = split_text(text, self.sizes.chunk)
        self.total = len(parts)
        notes = [n for i, part in enumerate(parts, 1) for n in self.read_part(part, str(i))]
        return self.combine(notes).replace(notes_cut=bool(self.notes_cut))

    def ask(self, prompt, label=None, show=True):
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}]
        common = {"temperature": self.temperature, "cancel": self.cancel, "context_tokens": self.context_tokens,
                  "on_wait": self.progress}
        if not self.stream or not show:
            return chat(self.endpoint, messages, **common)
        self.stream("reset", label)
        return chat(self.endpoint, messages, on_text=lambda piece: self.stream("text", piece),
                    on_thinking=lambda: self.stream("thinking", None), **common)

    def _whole(self, text):
        """The summary of a transcript that fits in one request, or None if the server says
        it doesn't (the parts get smaller, and the long-video way is used)."""
        self.progress(f"Writing the summary with {self.endpoint.model}")
        try:
            return self.ask(f"{self.header}\nTranscript:\n{text}\n\nTask: {self.task}")
        except ContextOverflow:
            if len(text) <= MIN_CHUNK_CHARS:   # a transcript this short can't be split
                raise ContextTooSmall(service=self.endpoint.label) from None
            self.sizes.shrink(len(text))
            self.progress(SMALLER_PARTS)
            return None

    def read_part(self, part, name, splits=0):
        """Notes on one part of the transcript, as a list of texts. A part that doesn't fit
        in the model's context is read in smaller pieces, and so is one whose notes were cut
        off at the model's output limit. Every piece of the transcript is read."""
        pieces = split_text(part, self.sizes.chunk)
        if len(pieces) > 1:  # the parts got smaller after a request didn't fit
            return [n for j, piece in enumerate(pieces) for n in self.read_part(piece, name + _letter(j), splits)]
        self.progress(f"Long video: reading part {name} of {self.total}")
        try:
            notes = self.ask(
                f"{self.header}\nThis is part {name} of the transcript (the video is split into "
                f"{self.total} parts).\n\nTranscript part:\n{part}\n\n"
                f"Task: Write detailed notes covering every important point, fact and "
                f"example in this part. Write in {self.language}.{self.keep_times}",
                label=f"Long video: notes on part {name} of {self.total}. The final summary will replace these.")
        except ContextOverflow:
            if len(part) <= MIN_CHUNK_CHARS:   # a part this short can't be split
                raise ContextTooSmall(service=self.endpoint.label) from None
            self.sizes.shrink(len(part))
            self.progress(SMALLER_PARTS)
            return self.read_part(part, name, splits)
        if notes.cut_off:
            pieces = split_text(part, len(part) // 2 + 1) if len(part) > MIN_CHUNK_CHARS else []
            if splits < NOTE_SPLITS and len(pieces) > 1:
                self.progress(f"The notes on part {name} were cut off; reading it in smaller pieces")
                # every piece: split_text can return three pieces here, not just two halves
                return [n for j, piece in enumerate(pieces)
                        for n in self.read_part(piece, name + _letter(j), splits + 1)]
            self.notes_cut.append(name)
        elif notes.incomplete:  # the notes stopped early: details may be missing
            self.notes_cut.append(name)
        return [notes.text]

    def combine(self, notes):
        """One summary (an Answer) from the notes."""
        rounds = 0
        while True:
            joined = "\n\n".join(f"Notes for part {i}:\n{n}" for i, n in enumerate(notes, 1))
            if len(joined) <= self.sizes.budget or len(notes) == 1 or rounds >= MAX_MERGE_ROUNDS:
                summary = self._final(notes, joined)
                if summary is not None:
                    return summary
                continue   # the same notes, merged in smaller groups first
            notes, finished = self._merge_round(notes)
            rounds += finished

    def _final(self, notes, joined):
        shortened = len(joined) > self.sizes.budget
        if shortened:  # still too long: each part gets an equal share
            share = self.sizes.budget // len(notes) - 20
            joined = "\n\n".join(f"Notes for part {i}:\n{shorten_to(n, share)}" for i, n in enumerate(notes, 1))
        self.progress("Combining the parts into one summary")
        try:
            summary = self.ask(f"{self.header}\nBelow are notes taken from consecutive parts of this video's "
                               f"transcript.\n\n{joined}\n\nTask: Summarize the whole video from these "
                               f"notes. {self.task}")
        except ContextOverflow:
            self.sizes.shrink(len(joined))
            self.progress(SMALLER_PARTS)
            return None
        if shortened:
            self.notes_cut.append("final")
        return summary

    def _merge_round(self, notes):
        """Merge neighboring notes once. Returns (the notes now, whether the round finished):
        if a merge doesn't fit, the notes merged so far are kept with the rest as they were."""
        groups, shortened = merge_groups(notes, self.sizes.budget)
        merged, done = [], 0
        for g, group in enumerate(groups, 1):
            self.progress(f"Merging notes ({g} of {len(groups)})")
            try:
                answer = self.ask(f"{self.header}\nMerge these notes from consecutive parts of the video into "
                                  f"one set of detailed notes, keeping every important point. Write in {self.language}.{self.keep_times}"
                                  "\n\n" + "\n\n".join(group), show=False)
            except ContextOverflow:
                self.sizes.shrink(len("\n\n".join(group)))
                self.progress(SMALLER_PARTS)
                if shortened and done:
                    self.notes_cut.append("merge")
                return merged + notes[done:], False
            if answer.cut_off or answer.incomplete:
                self.notes_cut.append("merge")
            merged.append(answer.text)
            done += len(group)
        if shortened:
            self.notes_cut.append("merge")
        return merged, True


def summarize(video, style, endpoint, *, progress=None, stream=None, temperature=TEMPERATURE,
              context_tokens=None, chunk_chars=None, cancel=None, language=LANGUAGE):
    """Summarize the video in the given style (a name or a StyleSpec), in language. Returns an Answer.
    progress(message) describes each step.
    stream(kind, value), if given, receives the answer as it is written:
        ("reset", label)  start of a new answer (label is a note for temporary text, or None)
        ("text", piece)   the next piece of text
        ("thinking", None) the model is reasoning before it writes"""
    summary = Summarizer(video, style_spec(style), endpoint, progress=progress, stream=stream,
                         temperature=temperature, context_tokens=context_tokens,
                         chunk_chars=chunk_chars, cancel=cancel, language=language).run()
    summary = drop_title_heading(summary, video.title)
    return summary.replace(text=tidy_timestamps(summary.text),
                           created=datetime.date.today().isoformat())


def translate_transcript(paras, language, endpoint, *, progress=print, on_part=None,
                         context_tokens=None, cancel=None, part_chars=None):
    """Translate timestamped paragraphs into English with the AI, part by part.
    on_part(paragraphs_so_far, parts_done, total_parts) is called after each part.
    If a part doesn't fit in the model's context (or its translation is cut off), the rest
    of the transcript is split into smaller parts; parts already translated are kept.
    Returns a list of (start_seconds, text)."""
    floor = MIN_CHUNK_CHARS // 2
    chunk = max(floor, min(part_chars or TRANSLATE_CHUNK_CHARS, int(chunk_chars_for(context_tokens) * 0.45)))
    todo = deque(split_text(timestamped(paras), chunk))
    done, finished, retries = [], 0, 0
    while todo:
        part = todo.popleft()
        progress(f"Translating the transcript into English (part {finished + 1} of {finished + 1 + len(todo)})")
        prompt = (
            f"Translate this part of a video transcript from {language} into "
            "natural, fluent English. Translate everything: don't summarize, shorten or "
            "add comments. Keep each line's [m:ss] timestamp at the start of the line. "
            "Auto-generated captions may lack punctuation and contain mis-heard words; "
            "add punctuation and fix obvious mistakes. Reply with the translation only."
            f"\n\n{part}")
        try:
            answer = chat(endpoint, [{"role": "user", "content": prompt}], on_wait=progress, cancel=cancel,
                          context_tokens=context_tokens)
            if answer.cut_off:  # the end of this part would be lost
                raise ContextOverflow("The translation of a part was cut off.", service=endpoint.label)
            if answer.incomplete:
                log.warning("The translation of part %s may be incomplete", finished + 1)
        except ContextOverflow:
            retries += 1
            if len(part) <= floor or retries > 40:
                raise
            chunk = max(floor, min(chunk, len(part)) // 2)
            todo = deque(split_text("\n".join([part, *todo]), chunk))
            progress(SMALLER_PARTS)
            continue
        # Text before the part's first timestamp (a line split between parts) belongs to
        # the paragraph before it, so it gets that paragraph's time, not 0:00.
        first = re.match(r"\[(\d{1,2}(?::\d{2}){1,2})\]", part)
        start = parse_ts(first.group(1)) if first else (done[-1][0] if done else 0)
        done += parse_timestamped(answer.text, start)
        finished += 1
        if on_part:
            on_part(list(done), finished, finished + len(todo))
    return done


# ----- questions about the video -----
_STOPWORDS = set("""the and for are but not you your with this that what which who whom whose
when where why how was were been being have has had does did doing about into from they them
their there then than also just can could would should will shall may might must its it's
video say said says talk talks talked mention mentions mentioned tell explain explains""".split())


def select_context(paragraphs, question, budget_chars):
    """The transcript, or if it doesn't fit, the paragraphs most related to the question
    (with their neighbors), in video order. Returns (text, is_partial)."""
    full = timestamped(paragraphs)
    if len(full) <= budget_chars:
        return full, False
    words = {w for w in re.findall(r"\w{3,}", question.lower()) if w not in _STOPWORDS}
    scores = [sum(text.lower().count(w) for w in words) for _, text in paragraphs]
    n = len(paragraphs)
    smooth = [2 * scores[i] + (scores[i - 1] if i else 0) + (scores[i + 1] if i + 1 < n else 0)
              for i in range(n)]
    if max(smooth, default=0) > 0:
        order = sorted(range(n), key=lambda i: (-smooth[i], i))
    else:  # nothing specific to look for: take an even spread of the whole video
        step = max(1, n // max(1, budget_chars // 700))
        order = list(range(0, n, step)) + [i for i in range(n) if i % step]
    chosen, used = set(), 0
    for i in order:
        size = len(paragraphs[i][1]) + 12
        if used + size <= budget_chars:
            chosen.add(i)
            used += size
    lines, prev = [], -2
    for i in sorted(chosen):
        if i != prev + 1:
            lines.append("[...]")
        t, text = paragraphs[i]
        lines.append(f"[{fmt_ts(t)}] {text}")
        prev = i
    return "\n".join(lines), True


def ask_question(video, question, history, endpoint, *, summary="", on_text=None, on_thinking=None,
                 context_tokens=None, cancel=None, on_wait=None, on_reset=None, language=LANGUAGE):
    """Answer a question about the video from its transcript. history: (question, Answer)
    pairs from earlier in the conversation; summary: the summary shown. Returns an Answer."""
    # in the language of the answers (the English translation, if there is one): questions are
    # matched against its words
    paragraphs = (video.paras_en if language == LANGUAGE else None) or video.paras or ((0, video.text_en or video.text),)
    earlier = list(history)[-6:]
    budget = chunk_chars_for(context_tokens)
    summary = str(summary or "")[:2500]
    notes = shownotes.for_video(video)
    about = shownotes.prompt_text(notes, 600, task="answer")
    if notes.links:   # so "where can I find the paper?" can be answered with the creator's own link
        about += "Links in the video's description:\n" + shownotes.links_text(notes) + "\n"
    for attempt in range(5):
        used = (sum(len(q) + min(len(a.text), 1500) for q, a in earlier) + len(summary)
                + len(about) + len(question) + 600)
        transcript, partial = select_context(paragraphs, question, max(MIN_CHUNK_CHARS, budget - used))
        intro = f"Video title: {video.title}\n" + (f"Channel: {video.channel}\n" if video.channel else "")
        intro += about
        if summary:
            intro += f"\nSummary of the video:\n{summary}\n"
        intro += ("\nTranscript (only the parts most related to the question; [...] marks "
                  "skipped parts):\n" if partial else "\nTranscript:\n") + transcript
        messages = [{"role": "system", "content": f"{QA_SYSTEM_PROMPT} Answer in {language}."},
                    {"role": "user", "content": intro},
                    {"role": "assistant", "content": "I've read the transcript. What would you like to know?"}]
        for q, a in earlier:
            messages += [{"role": "user", "content": q}, {"role": "assistant", "content": a.text[:1500]}]
        messages.append({"role": "user", "content": question})
        if on_reset:
            on_reset()  # clear a partial answer from an attempt that didn't fit
        try:
            answer = chat(endpoint, messages, on_text=on_text, on_thinking=on_thinking, cancel=cancel,
                          on_wait=on_wait, context_tokens=context_tokens)
            return answer.with_text(tidy_timestamps(answer.text))
        except ContextOverflow:
            if budget <= MIN_CHUNK_CHARS or attempt == 4:
                raise
            budget //= 2
            earlier = earlier[-2:]
