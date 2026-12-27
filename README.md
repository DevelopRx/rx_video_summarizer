# Rx Video Summarizer

| Light                                                                                              | Dark                                                                                                   |
| -------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| ![The Summary tab in light mode: chapters and key points with clickable times](_images/window-light.png) | ![The Summary tab in dark mode: the video's title, details and thumbnail](_images/window-dark.png) |

*The pictures on this page show version 0.90 on Windows 11, with made-up demo videos.*

**Rx Video Summarizer** is a desktop tool that summarizes a video from its link and saves the result as a structured Markdown note. It works with YouTube and Rumble. It's tested on Windows 11 and on Linux (Ubuntu 24.04, under WSL on Windows 11). It should also run on macOS, but hasn't been tested there yet.

It fetches the captions the site already provides, creator-authored when available and auto-generated otherwise, and summarizes that text with the AI you choose. No audio download, no speech-to-text step. You can use local models through Strata, Ollama and LM Studio; cloud services such as Gemini, Groq, and OpenRouter; or any OpenAI-compatible server.

Styles cover key points, short summaries, detailed notes, key moments, the list a title promises ("11 Ways to Peel a Banana"), and your own instructions. Long transcripts are split to fit your model's context, so nothing is silently dropped. Timestamps open the video at that moment, Ask video answers questions from the transcript, and export is one clean Markdown note with YAML properties, plus the show notes and Q&A if you want them. The transcript is saved in its own file next to it.

Full featured, with no account and no subscription, and no usage limits when you use a local model.

![Python 3.11+](_images/badge-python.svg)
![Tested on Windows and Linux](_images/badge-tested.svg)
![macOS: untested](_images/badge-macos.svg)
![Version 0.90](_images/badge-version.svg)
![License: MIT](_images/badge-license.svg)

---

## Features

- **YouTube and Rumble.** Paste a link from either site (other sites are refused with a message). The app uses the captions the site already has — creator captions when they exist, otherwise auto-generated — and handles AI-dubbed YouTube videos, so you get the spoken language, not a dub track.
- **Clean links.** **Paste** drops the tracking, playlist and start-time extras sites add, and a link to a different video clears the tabs for a fresh start. **Clear** empties the link box and the tabs.
- **Any AI you like.** Strata, LM Studio and Ollama on your PC; Gemini, Groq and OpenRouter in the cloud (all with free tiers); or any OpenAI-compatible server.
- **Live summaries.** The summary appears as it's written; **Stop** (Esc) ends it at any point, and **Regenerate** rewrites it from the same transcript.
- **Edit the summary.** **Edit summary** turns the Summary tab into a simple editor for the summary and the show notes: bold, italic, headings, bullets, undo. See [Editing a summary](#editing-a-summary).
- **Summary styles.** Five built-in styles plus your own, all sharing one layout (see [Summary styles](#summary-styles)).
- **Clickable timestamps.** Times like `12:34` in the summary, the transcript and the answers open the video at that moment, and become links in the exported note.
- **Ask video.** Questions answered from the transcript, with follow-ups that remember the earlier ones. **Edit Q&A** lets you change them.
- **Transcript tab.** The title, date, views, channel, day it was summarized and link, then the full transcript in timestamped paragraphs, the creator's chapters as headings, and Find (Ctrl+F).
- **Show notes.** The video's whole description under the summary, its links clickable, and in the note if you like: delete what you don't want there. The app also reads it for chapters and for a few lines that help the AI get names right, leaving the ads out of what the AI sees. The view count is shown with the date, and the day the summary was written under it. See [Show notes](#show-notes).
- **Any language.** A video is summarized in its own language, or in English if you check **Translate** in Settings. Then the transcript is translated too, by YouTube when it can, otherwise by the AI.
- **Long videos.** The app finds out how much text your model can read at once and splits long transcripts to fit, so nothing is silently cut off.
- **Your library.** Every video you export is kept in a library on your PC — transcript, summaries as you exported them, questions — and reopens from **Recent Videos** or the **Library** window (the **Library** button or Ctrl+K: [search](#searching-the-library), filter, sort) with no new download and no AI. It can always be rebuilt from your notes folder. See [Your library](#your-library).
- **Markdown notes and PDFs.** One click exports the note with its YAML properties, plus the show notes and your Q&A if you want them, and saves the full transcript in its own file. **Also save PDF** adds a PDF with bookmarks, and **Copy** puts the note on the clipboard. A short sound plays when a note is saved.
- **Easy to read.** Light, Dark or System appearance, Ctrl+plus/minus text zoom, larger buttons, and a short explanation when you hover over a control.
- **Menus and shortcuts.** Every command is in the menu bar (see [Menus](#menus)).
- **One window.** Starting the program while it's already open brings the open window to the front.
- **Setup check.** `--doctor` checks everything the app needs and says what to fix.

## Quick start

### On Windows, with the portable zip

Python and the packages are included. Download `Rx Video Summarizer 0.90 portable.zip` from the [Releases page](https://github.com/DevelopRx/rx_video_summarizer/releases) (GitHub shows dots instead of the spaces in its name).

1. Right-click the zip, choose **Properties**, check **Unblock** and click **OK**. If there's no **Unblock** box, skip this step.
2. Unzip it to a normal folder, such as Documents, and run `Rx Video Summarizer.exe` in the `Rx Video Summarizer` folder.
3. If a blue window says "Windows protected your PC", click **More info**, then **Run anyway** (see [Windows protected your PC](#windows-protected-your-pc)).
4. Go on from step 5 below.

### From the source code

1. Install [Python](https://www.python.org/downloads/) 3.11 or newer (current yt-dlp needs it), including **tcl/tk**, which is checked by default in the Windows installer.
2. In the program's folder, install the packages:
   ```
   python -m pip install -U -r requirements.txt
   ```
3. On macOS or Linux, also install [Deno](https://docs.deno.com/runtime/getting_started/installation/), a free JavaScript runtime that YouTube needs for some videos (see [Requirements](#requirements)). On Windows the app comes with one.
4. Run the app:
   ```
   python rx_video_summarizer.py
   ```
   On Windows you can double-click `run_summarizer.bat` instead.
5. In **Settings**, pick a **Service** and click **Test connection** (see [Setting up each service](#setting-up-each-service)).
6. Paste a YouTube or Rumble link and click **Summarize**.

If something doesn't work, check your setup:

```
python rx_video_summarizer.py --doctor
```

It checks the program's files and service presets, the `app_data` folder, Python, Tkinter, yt-dlp, the JavaScript runtime, curl_cffi, Pillow, and fpdf2 (by making a small test PDF with bookmarks), marks each one OK, WARN or FAIL, and says what to fix. On Windows, `run_summarizer.bat --doctor` does the same.

### Requirements

| Package                                                      | Needed?                          | What it's for                                                |
| ------------------------------------------------------------ | -------------------------------- | ------------------------------------------------------------ |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) 2025.11.12 or newer | Required                         | Downloads the captions and video details. The app tells you if yours is too old. `[default]` adds the helper packages yt-dlp recommends for YouTube. |
| A JavaScript runtime                                         | For some YouTube videos          | YouTube can make yt-dlp solve a JavaScript check before it gives out captions. Most videos don't need it, so the app tries without it first, and tries again with it only when no captions come back. On Windows the app comes with [QuickJS](https://github.com/quickjs-ng/quickjs) for this, which takes about 16 seconds; if the PC has [Deno](https://deno.com) or Node.js 22 or newer, yt-dlp uses that instead (about 3 seconds). On macOS and Linux, install Deno. |
| [curl_cffi](https://github.com/lexiforest/curl_cffi)         | Needed for Rumble                | Rumble only lets in programs that connect like a web browser. The `curl-cffi` part of `requirements.txt` adds it. |
| [Pillow](https://python-pillow.org)                          | Thumbnail                        | Shows the thumbnail and saves it with the note               |
| [fpdf2](https://py-pdf.github.io/fpdf2/)                     | Also save PDF                    | Makes the PDF. Pure Python, so it installs the same way on every system. |
| Tkinter                                                      | Comes with Python                | Draws the window                                             |
| [PyInstaller](https://pyinstaller.org)                       | Only to build the `.exe`         | `build_exe.bat` installs it for you                          |

Everything else the app uses is part of Python's standard library.

## AI services

| Service         | Runs on            | Needs                                                        | Notes                                                        |
| --------------- | ------------------ | ------------------------------------------------------------ | ------------------------------------------------------------ |
| **Strata**      | your PC            | a loaded model                                               | `http://127.0.0.1:47831/v1`                                  |
| **LM Studio**   | your PC            | a loaded model                                               | `http://localhost:1234/v1`; load the model with a larger context than the 4,096 default for long videos |
| **Ollama**      | your PC            | a pulled model                                               | `http://localhost:11434/v1`                                  |
| **Gemini**      | Google's cloud     | free API key from [aistudio.google.com](https://aistudio.google.com) | or set `GEMINI_API_KEY`                                      |
| **Groq**        | Groq's cloud       | free API key from [console.groq.com](https://console.groq.com) | or set `GROQ_API_KEY`                                        |
| **OpenRouter**  | OpenRouter's cloud | free API key from [openrouter.ai](https://openrouter.ai)     | or set `OPENROUTER_API_KEY`; uses `openrouter/free`, OpenRouter's Free Models Router |
| **Custom**      | anywhere           | an OpenAI-compatible server                                  | type its address in **Server**; see [Custom servers](#custom-servers) (Claude works here too, with a paid API key) |

Picking a **Service** fills in its **Server** address for you. With **Model** on `auto`, the app uses the model the server has loaded — Strata, LM Studio and Ollama, and Custom servers that report one — or, for cloud services, the service's recommended model: `openai/gpt-oss-120b` on Groq, `openrouter/free` on OpenRouter, which picks a free model that can write summaries for each request. Either way it skips embedding, speech, safety and tool-call-only models, which can't write summaries. **Test connection** lists the models the server offers and says which one `auto` will use.

The presets (server addresses, default models, key variables) are in `rxvideo/assets/services.json`, which you can edit to change a default or add a service. If the file can't be read, the app starts with its built-in presets and says what's wrong.

API keys you paste are kept only while the app is open, never sent to another service, and never written to disk. To avoid pasting a key every time, set the environment variable shown in the table.

Most of the testing was done with Strata.

### Setting up each service

**Strata and Ollama (local).** Start Strata and load a model, or install Ollama and pull a model. Pick the service — the server address is filled in for you — and click **Test connection**. (Tested with [su_robin/gemma-4-E4B-it-Q4_K_M](https://ollama.com/su_robin/gemma-4-E4B-it-Q4_K_M) on Ollama.)

**LM Studio (local).** Open **Model Server → Local Server**, click **Load Model**, then copy the address next to **Reachable at:**. Pick **LM Studio**, paste the address into **Server** with `/v1` added (for example `http://localhost:1234/v1`), and click **Test connection**. Tested with `google/gemma-4-e4b`; for long videos, load the model with more than the 4,096-token default context.

**Gemini (free).** Get an API key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey), pick **Gemini**, paste the key into **API key**, and click **Test connection**. The default model is `gemini-3.8-flash`.

**Groq (free).** Create a key at [console.groq.com](https://console.groq.com), pick **Groq**, paste the key, and click **Test connection**. With `auto` the app uses `openai/gpt-oss-120b`.

**OpenRouter (free).** Create a key at [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys), pick **OpenRouter**, paste the key, and click **Test connection**. With `auto` (or `openrouter/free`), each request uses one of OpenRouter's free models that can write summaries. A few things to know:

- **The model can change from one summary to the next**, so quality may vary. For the same model every time, pick one ending in `:free` from the **Model** list; **Test connection** lists only the free ones.
- **Free models have daily limits.** If you reach one, try again later, or buy credits to raise it.
- **Some free models can't write summaries.** If you pick one, the app tells you; pick another or go back to `auto`.

### Custom servers

**Custom** works with any server that speaks the OpenAI chat API (`/v1/chat/completions` and `/v1/models`): another program on your PC, a server on another computer, or a cloud service. Start the server and load a model, pick **Custom**, type the address into **Server** ending in `/v1`, paste an API key if the server needs one, and click **Test connection**.

**Claude (needs a paid API key).** Claude works as a Custom server through Anthropic's OpenAI-compatible API. Create an API key in the [Claude Console](https://platform.claude.com/keys/api-keys) — it needs prepaid API credits; a Claude Pro/Max plan doesn't cover it. Pick **Custom**, type `https://api.anthropic.com/v1` into **Server**, paste the key into **API key**, and type a Claude model name into **Model**, for example `claude-sonnet-5-5`, `claude-haiku-5-5` (cheapest) or `claude-opus-5-5`. If **Test connection** doesn't list the models, type the name yourself; leave **Model** on a name you chose, because `auto` would take whichever model Anthropic lists first. Leave **Context** on `auto`: the app reads each model's context length from Anthropic's model list, so long videos go in one request. Newer Claude models refuse the app's temperature setting; the app notices and sends the request again without it. (Anthropic's terms don't let other programs use a Claude Pro/Max plan, which is why the app no longer offers Claude Code.)

| Server                            | Address                                                      |
| --------------------------------- | ------------------------------------------------------------ |
| llama.cpp (`llama-server`)        | `http://localhost:8080/v1`                                   |
| vLLM                              | `http://localhost:8000/v1`                                   |
| KoboldCpp                         | `http://localhost:5001/v1`                                   |
| text-generation-webui             | `http://localhost:5000/v1`                                   |
| Jan                               | `http://localhost:1337/v1`                                   |
| LM Studio or Ollama on another PC | `http://192.168.1.20:1234/v1` or `http://192.168.1.20:11434/v1` (that PC's address) |
| OpenAI                            | `https://api.openai.com/v1` (needs a paid API key)           |
| Mistral                           | `https://api.mistral.ai/v1` (needs an API key)               |

A few things to know:

- **The app remembers the address, model and context** for Custom, but not the key: paste it again after restarting. Custom has no environment variable for its key.
- **`auto`** picks the loaded model when the server reports one (LM Studio and Ollama do), otherwise the first chat model in its list. Pick another from the **Model** list if that's not what you want.
- **Context:** many servers don't report how much text the model reads at once (llama.cpp, LM Studio, Ollama and vLLM do). Then the status line says the context was *assumed* (8,192 tokens) and long videos are split into more parts than needed. Set **Context** to what your model is loaded with, or to the model's limit for a cloud service.
- **A server on another computer** must accept network connections: in LM Studio, turn on **Serve on Local Network**; for Ollama, set `OLLAMA_HOST=0.0.0.0` on that PC; for llama.cpp, start it with `--host 0.0.0.0`.
- **Use `https://` for anything outside your home network** — with `http://` the transcript, your questions and your API key travel unencrypted.
- **Local or cloud:** a Custom server on your PC or home network (`localhost`, `192.168.x.x`, a computer name such as `mypc`) is treated like LM Studio or Ollama: the app may send a tiny request to load the model and asks the server for its context. A server on the internet gets neither.

## Using the app

The app works in three steps: set up once, summarize, then save. Everything is remembered, so step 1 happens only the first time.

### 1. Set up once

Open Settings with **Show settings** (or Ctrl+,), then:

![The Settings card, open above the Summary tab](_images/settings.png)

- Choose your **service** (local or cloud), server, and API key, and press **Test connection** to confirm it works.
- Choose the **Model** and the **Output folder** for your notes. Check **Also save PDF** if you want each note saved as a PDF too.
- Check **Translate videos in other languages into English** if you want their summaries, note names, answers and transcripts in English (0.90: off unless you check it, and then all of it is in the video's language). For the transcript, YouTube's translation is used when there is one; otherwise the AI translates it after the summary, which takes longer. For a video you already have, check it and click **Regenerate** (the AI translates) or **Summarize** (YouTube's translation first). Translations you already have are kept when it's off.
- Set **Appearance**, **Text size**, and, if needed, **Larger buttons and labels**.

Two advanced settings, best left alone:

| Setting       | When to change it                                            |
| ------------- | ------------------------------------------------------------ |
| **Reasoning** | `auto` (default, `low`) is good for most summaries and keeps small local reasoning models from thinking in circles without ever answering. Choose `medium` or `high` only if you want a reasoning model to think longer; a service that doesn't take the setting ignores it. |
| **Context**   | How many tokens the model can read at once. Leave on `auto` unless the status line says the value was *assumed*; then set it to what your model is loaded with. |

Then press **Hide settings**. The service and model stay visible next to the Summarize button, and your settings, styles, appearance, text size and the window's size and place are remembered for next time.

### 2. Summarize a video

1. Paste a YouTube or Rumble link into **Video link** (the **Paste** button, or Ctrl+Shift+V) and press **Summarize** (Ctrl+Enter). Press **Stop** or Esc to cancel. The app downloads the captions and writes the summary in the chosen style; the bar in the status bar shows how far it has got. Summarize always downloads the transcript again, also for a video you already have; **Regenerate** uses the transcript that's here. If the download fails or you stop it, the transcript and summary you had come back.
2. Read the result on the **Summary** tab. Click any underlined time, chapter heading, or the thumbnail to open the video at that point. Use **Find** (Ctrl+F) on the Transcript tab to search the text. The Summary, Transcript and Ask video tabs are for reading: you can select and copy text, but not change it. Right-click a link and choose **Copy Link** to copy its address. To change the summary, click **Edit summary** (see [Editing a summary](#editing-a-summary)).
3. Ask questions on the **Ask video** tab (Ctrl+3). Press Enter to ask; follow-ups remember the earlier questions. **Edit Q&A** changes them (see [Editing the questions and answers](#editing-the-questions-and-answers)), and **Clear questions** starts over (it asks first if some aren't exported).

   ![The Ask video tab: a question, its answer with a clickable time, and a follow-up](_images/ask-video.png)

Getting the summary you want:

- **Style** — pick any style; **Regenerate** (Ctrl+R) writes the summary from the transcript already here, with no download (unless there is none, as for some old notes). To get another style without a download, pick it and click **Regenerate**. Styles with a ✓ already have a summary for this video — picking one shows it instantly, with no AI.
- **Edit styles...** (the last line of the **Style** list, or the Edit menu) — add your own styles: a name, instructions for the AI, and a file-name ending (any but `transcript`, which is the transcript file's: a style called Transcript gets `transcript-2`). **Ctrl+S** saves the style.
- **Recent** — reopens a video you exported before, with its transcript, summaries, and questions. No download, no AI.
- **Library** (Ctrl+K) — finds any video you exported: search, filter and sort them all.
- **Clear** — empties the link box and the three tabs. It asks first if that would lose a summary or changes you haven't exported. Your notes and your library stay as they are.

### Editing a summary

Click **Edit summary** (Ctrl+E), next to **Regenerate**. The Summary tab becomes an editor for the summary's Markdown: `## ` starts a heading, `**two stars**` make bold, `*one star*` makes italic, `- ` starts a bullet, and `[12:34]` is a time that becomes clickable again when you're done. The marks stay visible while you edit.

![Edit summary: the summary and the show notes in the editor, with its toolbar](_images/edit-summary.png)

| Button | What it does |
|--------|--------------|
| **B** Bold (Ctrl+B) | The selected words, or the word at the cursor, bold; again: plain |
| ***I*** Italic (Ctrl+I) | The same, in italic. Words can be both |
| **H** Heading | The line becomes a heading; again: plain |
| **Bulleted list** (dots and lines) | The selected lines become bullets; again: plain. In a bullet, Enter starts the next one, Enter in an empty one ends the list, and Tab / Shift+Tab move it in and out |
| **Undo** (Ctrl+Z) and **Redo** (Ctrl+Y) arrows | One step back or forward |
| **Done** (Ctrl+Enter) | Keeps your changes and goes back to reading |
| **Cancel** | Drops them (it asks first) |

- **Export Markdown saves your edits** in the note and your library. Until then they're kept only while the program is open. Copy and Export also work while you're editing: they include what you've typed.
- **Your edits aren't replaced without asking.** If you edited a summary and haven't exported it, the program asks before **Summarize** or **Regenerate** writes a new one over it, and before you go on to another video.
- **The show notes** are in the editor too, under `## Show notes`, if **Show notes** is checked next to Include. Take out the ads, add your own headings, or delete them all. You can rename the heading too: what's under it stays the show notes. They belong to the video, so all its styles use your version the next time each is exported, and a new download keeps it. The transcript file always keeps the creator's whole description, and your version at its end, so a rebuild finds it even if you export with **Show notes** unchecked. **Edit > Restore Original Show Notes...** brings the description back.
- The title, date, link and thumbnail aren't in the editor. The creator's chapters are: change or delete them if you like.
- There's no underline: Markdown, the format of the notes, doesn't have one.

### Editing the questions and answers

Click **Edit Q&A** on the Ask video tab (or press Ctrl+E there). It works like the summary's editor, with the same buttons. Each question is a line of its own, `**Q: like this**`, with its answer under it. Change either, delete the ones you don't want, or add your own. Text above the first question is kept under the question *My notes*.

**Export Markdown** saves them in the note and your library if **Q&A** is checked. Follow-up questions use the answers as you left them.

### 3. Save the note

The **Note name** is suggested by the AI and used for the folder and file names — edit it before exporting if you like. Once a video has a note, though, its notes stay together: the program finds them by the video's link (its ID), not by the name, because the AI may suggest a different name next time. A new summary in a style the video already has replaces that note, keeping its name (it asks first); a new style goes in the same folder, with the same name and its own ending. So a video always has one note per style. Export also looks through the output folder for a note of the video that the library doesn't know about (written by another copy of the program, say), and asks: **Replace note** (keeping its name) or **Keep both** (the new note gets a numbered name, such as `Solar (2) - keypts`, if the names match). (This holds within your output folder; notes from an earlier output folder are left alone.) The **Include** checkboxes choose what goes in the note besides the summary: **Show notes** and **Q&A**. (Every note starts with its properties, and the transcript has a file of its own, so neither has a checkbox since 0.70.) Then:

- **Copy** puts the note on the clipboard (Ctrl+Shift+C).
- **Export Markdown** (Ctrl+S) saves the note and the video's transcript file to your output folder, adds the video to your library — and saves a PDF next to the note if you checked **Also save PDF** (see [PDF copies](#pdf-copies)).

Only exported videos are kept. If you close the program with a summary, or questions and answers, you haven't exported, it asks first.
- **Open folder** takes you straight to the exported files.

Hover over most controls for a short explanation. In error messages, click a link or command to copy it.

### Menus

Everything in this guide is also available from the menu bar: **File**, **Edit**, **View**, **Video** and **Help**. On macOS, use Cmd instead of Ctrl; **About**, **Settings** (Cmd+,) and **Quit** (Cmd+Q) are in the app menu. The **File** menu has **Rebuild Library from Folder...**; the **Video** menu has **Recent Videos**, **Library...** (Ctrl+K) and **Remove from Library...**. The **Help** menu also has **Read Me** (F1, opens this file), **Check Setup...** (the `--doctor` checks in a window) and **Open Log File**.

Other keys worth knowing:

- **Enter** in the link box summarizes; **Esc** stops. **Ctrl+L** jumps to the link box.
- **Ctrl+E** edits the summary (on the Ask video tab: the questions and answers), **Ctrl+R** regenerates it.
- **Ctrl+1/2/3** switch to the Summary, Transcript and Ask video tabs; **Ctrl+plus/minus** and **Ctrl+mouse wheel** change text size.
- **Enter** / **Shift+Enter** in the Find box move between matches.
- **Right-click** (or Ctrl-click on macOS) in any text box for Cut, Copy, Paste, Select All.
- In dialogs, **Enter** chooses the focused button (at first the safe one, where something could be lost) and **Esc** cancels. Buttons say what they do (**Replace note**, **Delete 3 videos**), action first on Windows, last on macOS and Linux.

## Summary styles

The built-in styles all write their output the same way, so notes look alike whichever style made them:

- **Times** are always `m:ss` (`h:mm:ss` after the first hour, for example `1:02:30`), always **before** the text they belong to, and each is a link that opens the video at that moment.
- **List items** look like this: `- 12:34 **Short name** — description`.
- **No extras:** no title, no "Here is the summary" opening, no closing remarks.

The app tidies the AI's answer before showing it: ranges such as `3:10 - 4:20` and leading zeros such as `00:04:05` become the standard form, and so do times in parentheses or bold at the start of a list item or heading. A `(10:30)` in an ordinary sentence is left as it is: there it's usually a time of day, not a moment in the video.

| Style               | What you get                                                 |
| ------------------- | ------------------------------------------------------------ |
| **Key Points**      | One sentence on what the video is about, then the 5-10 most important points, each with its time. |
| **Short Summary**   | One or two paragraphs of plain prose, with no headings, lists or times. |
| **Detailed Notes**  | Four sections: **Chapters** (with times; the creator's own when the video has them, otherwise AI-made); **Overview** (two to four sentences); **Main Topics** (a heading per topic, starting with its time, such as `### 2:10 How Panels Work`, with that part's detail under it); **Takeaways** (3-6 points, with times where they make sense). |
| **Key Moments**     | The 6-12 most important moments, in the order they happen, each with its time. |
| **List from Title** | The list the title promises, in the video's order, each item with its time, name and a short description. Numbered when the video counts, ranks or steps through the items; bullets otherwise. If the video covers a different number than the title says, a line at the end says so. |

**Chapters:** when the video has the creator's chapters, every style except Detailed Notes shows them at the top, before the summary. The show notes under the summary then leave out their own list of the same chapters (0.88), but only if the summary has all of them (0.89). When the site gives none (Rumble never does), the app looks for them in the description (see [Show notes](#show-notes)).

## Show notes

A video's description (its "show notes") often has chapters, links to the papers, tools and articles it mentions, and a line or two on what it covers, mixed in with ads.

**In the note, it's all or nothing.** The Summary tab shows the whole description under **Show notes**, below the summary, its links clickable. With **Show notes** checked (next to Q&A), Copy, Export Markdown and the PDF add all of it as a `## Show Notes` section after the summary, line for line; untick it to leave it out. One thing is left out: a list of the chapters, with its heading, when the summary has all of them at the top (0.88). The transcript file keeps the whole description, and show notes you edited stay as you left them. Nothing else is filtered: no set of rules tells every ad from every source, and a line you don't want is quicker to delete (with [Edit summary](#editing-a-summary)) than a missing one is to find. (0.60 kept only the links it judged useful; 0.61 keeps everything.)

**For the summary, it's sorted.** The app reads the description with fixed rules, not the AI, so it takes no time and gives the same result every time:

| Part of the description | What the app does with it |
| ----------------------- | ------------------------- |
| **Chapters** (`0:00 Intro`, `(5:40) Results`, `Results - 12:34`) | Used as the video's chapters when the site gives none: three or more, in order, within the video's length. They head the summary and the transcript like the creator's own, and aren't repeated in the show notes. |
| **Links** to sources, papers, tools and other sites | Given to **Ask video**, each named from the text on its line (or the line above), up to 20, without the shop, social and affiliate links. |
| **The creator's own words** (what the video covers, who's in it) | Given to the AI with the transcript, up to 1,000 characters, so it spells names right and knows the context. The summary still comes only from the transcript. |
| **The view count** | Shown with the date under the title, and as `views:` in the note properties. It's the count when the video was downloaded. |
| **Ads and promotions** | Left out: sponsor reads, promo and discount codes, affiliate and Amazon links, merch and shops, Patreon and other tip jars, social media, link shorteners and link-in-bio pages, "subscribe" and "follow me" lines, contact emails, hashtags, music credits and copyright notices. A heading such as `FOLLOW ME:` or `SPONSORS` drops the lines under it; `SOURCES:` or `REFERENCES` keeps them. This only decides what the AI sees: the show notes in the note keep every line. |

The links are never sent to the AI when it writes a summary, so it can't make one up or change one. In **Ask video** it does see them, so you can ask "where can I find the study she mentions?" and get the creator's own link.

Videos exported by 0.59 or earlier have no description in their notes, so in the library they have no show notes or view count. To get them, use **Remove from Library...** and summarize the video again.

The rules are in `rxvideo/shownotes.py`: `_PROMO` lists the words that mark a promotion and `_PROMO_HOSTS` the sites whose links are left out of what the AI sees. Add to them if a channel's ads get through.

Every style, including your own, gets the transcript with its times and follows the rules above, because they're part of the instructions every summary gets. To get the same list layout in your own style, copy a built-in one with **Edit styles...** → **Copy** and change its instructions.

## Exported notes

Notes are saved in **Documents\Video Summaries** by default; change this with **Output folder**. Each video gets its own folder, and each style its own file:

```
Video Summaries/
└── Solar Panels Explained/
    ├── Solar Panels Explained - keypts.md
    ├── Solar Panels Explained - moments.md
    ├── Solar Panels Explained - list.md
    ├── Solar Panels Explained - list.pdf      (with Also save PDF checked)
    ├── Solar Panels Explained - transcript.md (one per video)
    └── _images/
        └── Solar Panels Explained.jpg
```

Every note (and anything you copy) starts with its properties:

```yaml
---
title: "How Solar Panels Work"
id: "abc123def45"
channel: "Demo Channel"
url: "https://www.youtube.com/watch?v=abc123def45"
published: 2026-01-02
duration: "12:34"
views: 48213
style: "Key Points"
summarized: 2026-11-28
transcript: "[[How Solar Panels Work - transcript]]"
site: "YouTube"
created: 2026-11-30
tags:
  - youtube
---
```

`id` is the video's ID: it ties a video's notes and transcript together, even if you rename them. The tag is `youtube` or `rumble`, depending on where the video is from. `summarized` is the day the summary was written (also shown under the title, as *Summarized November 28, 2026*); `created` is the day the note was copied or exported. `transcript` links to the transcript file (Obsidian shows it as a link).

The note body is exactly what the Summary tab shows: the title, date, view count, the day it was summarized and the link, then the thumbnail, then the summary, with timestamps as links. With **Show notes** checked, the video's whole description follows; with **Q&A** checked, your questions and answers. The last line links to the transcript file. If the summary has a heading of its own such as `## Questions`, the note also gets the comment `<!-- end of summary -->` after it, which Markdown apps don't show: it tells a rebuild where the summary ends.

**The transcript file**, `<video name> - transcript.md`, is written with the first note of a video and again only if it changes (an English translation added, or a summary from another day, say). It has its own properties (`id`, `url`, `channel`, `language`, `captions`: creator or auto-generated, `translated_by`, `show_notes`: original or edited), then the same top lines as the note (title, date, views, channel, the day it was summarized and the link, without the image), the video's whole description, the chapters, and the transcript in timestamped paragraphs with the chapters as headings. Show notes you edited are its last section. For a translated video, the English translation comes first and the original after it. It holds everything about the video that the library needs besides the summaries, so a rebuild never depends on what was checked when a note was exported. The transcript is the creator's words: keep it for your own use.

Captions and the AI's answers come from outside, so the note never lets them run or load anything:

- **HTML tags** are written as `&lt;img ...>`-style text, so Markdown apps show them instead of running them.
- **In code**, where `&lt;` would show as written, an invisible character goes right after the `<` instead. The code looks the same but can't start a tag; if you copy code out of a note, delete it there if it matters.
- **Pictures** the text points to become plain links (`\![...](...)`), so opening the note doesn't load anything from the web. The video's own thumbnail is shown as usual.
- **Links** only open web pages (`http` and `https`). A link to a file, another computer or a script (`file:`, `\\server\share`, `javascript:`) is written as text (`[...\](...)`), so a click can't open it, however its text is written. The PDF follows the same rule.

The exported thumbnail is shown at 33% the way [Typora](https://typora.io) does it, linked to the video; the image file itself is saved full size. **Copy** uses the full-size thumbnail from the web instead. A short sound plays about a second after the note is saved.

### PDF copies

With **Also save PDF** checked (in Settings, next to **Output folder**), **Export Markdown** also saves the note as a PDF with the same name, next to it. The PDF has **bookmarks** for every heading, nested the way the note is, and the viewer opens with the contents panel showing. Times are clickable like in the note, and the thumbnail, show notes and Q&A are included if checked — but never any other picture: only the note's own thumbnail is allowed, decided from its name alone, so a PDF can never pick up another file from your computer. The YAML properties and the transcript are left out: the properties are for Markdown apps, and the transcript has its own file. Links to web pages open; links to anything else show as text only.

The PDF uses the Open Sans font, which comes with the program. For other scripts — Chinese, Japanese, Korean, Hindi — it borrows a font your computer has (Microsoft YaHei, Yu Gothic, Malgun Gothic, Nirmala UI on Windows; Arial Unicode or PingFang on macOS; Noto on Linux). Right-to-left scripts such as Arabic and Hebrew show their letters, but not joined up or in the right order. Pages are A4 (`PAGE_FORMAT` in `rxvideo/pdf_export.py`).

If the PDF can't be saved (for example, because it's open in another program), the note is still saved and a message says why.

## Your library

Every video you export is kept in a library on your PC (`app_data/library.db`, one SQLite file): its details, thumbnail, transcript and translation, description, each style's summary **as you exported it**, and the questions and answers if Q&A was checked. It matches your notes, and it can always be built again from them.

- **Recent Videos** (the **Recent** button, or the Video menu) lists the 5 videos you opened or exported last; the Library window has all of them. Pick one to see it: the style you exported last, with the other kept styles marked with a ✓ in the Style list. No download, no AI.
- **The Library window** (the **Library** button, Ctrl+K, **Library...** in the Video menu or at the bottom of Recent) lists every video in it, with its channel, site, published date, length, styles, and the days it was summarized and exported. See [The Library window](#the-library-window).
- **Already in your library?** Pasting the link of a video you exported says so in the status line. **Summarize** then asks first, naming the styles you have and when you exported them: **Open from library** (no download, no AI), **Summarize again** (with a new download), or **Cancel**. It goes by the video's link, not the note's name, so a video with a different AI-suggested name is still found. It doesn't ask for the video already on screen: picking another style for it and clicking Summarize is what you meant.
- **Remove from Library...** (Video menu, or in the Library window) takes a video out of the library. Your notes aren't touched.
- **Only exported videos are kept.** A video you summarize but don't export is gone when you close the program, so it asks first if there is one, or if there are questions and answers that aren't in a note. A new summary of an exported video replaces the kept one only when you export it.

### The Library window

![The Library window, searching for "solar panels"](_images/library.png)

- **Search** finds words anywhere in your videos, exact phrases in quotes too, best matches first. See [Searching the library](#searching-the-library).
- **Filters:** channel, site (YouTube or Rumble), style, length, and the dates it was **published** and **summarized** (from and to: `2026`, `2026-03` or `2026-03-15`). **Clear filters** shows everything again. The count says how many of your videos are showing.
- **Sort** by clicking a column heading; click again to reverse. Dates and lengths start with the newest and longest. Without a sort, search results come best match first, and the whole list most recently opened first.
- **Column widths:** drag the right edge of a column heading, or **double-click** it to fit the column to its longest text, as in a spreadsheet. Right-click a heading for **Fit Column to Contents** and **Fit All Columns**. If the columns are wider than the window, scroll sideways with the bar under the list.
- **Open** (Enter or a double-click on a row) shows the video in the main window, with no download and no AI. **Open Note** opens the note in your Markdown program, **Open Folder** its folder, **Watch Video** the video in your browser. Right-click a row for the same.
- **Moved or deleted notes** are marked ⚠, and the line under the list says which note isn't where it was exported. **Missing notes only** lists just those. **Rescan Folder** finds notes that were moved or renamed (by the video's link, not the name); **Remove from Library...** takes a video out.
- **Rescan Folder** reads the output folder again and **adds** what the library doesn't have: new videos, new styles, and notes it lost track of. Unlike Rebuild, it never takes anything out, so videos from another folder stay. Nothing in the folder is changed.
- **A new output folder:** when you change **Output folder** in Settings to a folder with notes your library doesn't have, the program offers to add them the same way.

### Searching the library

Press Ctrl+K and type in the **Search** box; the list updates as you type. It searches each video's title, channel, summaries, your questions and their answers, transcript (and its English translation) and description.

| Type | To find |
|------|---------|
| `solar` | Words that start with *solar*: *solar*, *solarium* |
| `solar winter` | Videos with **both** words, in any order |
| `sol pan` | The starts of words are enough: *solar panels* |
| `"solar panel"` | Exactly those words, next to each other and in that order: not *solar panels* or *panel for solar* |
| `"art"` | That whole word only: not *article* |
| `"solar panel" winter` | The exact phrase and the other word |

**The box next to the search** says where the words must be when you type more than one. A phrase in quotes counts as one word.

| Choice | Finds videos where |
|--------|--------------------|
| **Words close together** (the default) | The words are within about a sentence of each other (at most 10 other words in between), or in the title or channel. Some in the title or channel and the rest close together in the text also counts. |
| **Words in title or channel** | Every word is in the title or channel. The shortest list: use it when you remember the title. |
| **Words anywhere** | Every word is somewhere in the video's text, however far apart. The longest list, as long transcripts contain most common words. |

- **Capitals, accents and punctuation don't matter:** `cafe` finds *Café*, and `"lean rea"` finds *Lean-REA*.
- **Words written as one are one word:** `"Lean REA"` doesn't find *LeanREA*; search for `LeanREA`.
- **There are no search commands:** `OR`, `NOT`, `-` and `*` do nothing special. `OR` is searched for as a word.
- **Best matches come first:** a word in the title counts most, then the channel, then the summaries and answers. Click a column heading to sort another way.
- **Why a video matched:** select it, and the line under the list shows the text around the words, marked «like this». (For a video whose note is missing, the line says that instead.)
- **Search and filters work together:** a video must match both. **Clear filters** keeps your search.
- **Too many results?** Put words that belong together in quotes, or choose **Words in title or channel**. **Too few?** Choose **Words anywhere**, or type only the start of a word.
- **From the keyboard:** Down goes from the search box to the list, and Enter opens the selected video.

### Rebuilding the library

**Rebuild Library from Folder...** (File menu) reads every note in a folder and replaces the library with what they hold. A note you edited after exporting counts as edited. Only a note with a YouTube or Rumble video link is a video's note: other Markdown files in the folder (a shopping list, a reading list with web links) are left out and listed as not read. Nothing in the folder is changed. It reads notes from every version: the properties (from 0.70; often missing before), the header lines, the summary, the show notes, the questions, a transcript embedded in the note (up to 0.61) or the transcript file (from 0.70), and the thumbnail. Afterwards it says how many videos it found, which had no transcript (Regenerate downloads one), which notes were for the same video and style (the newest is used), and which files it couldn't read. If a folder was copied and a video has two transcript files, the newest is used.

**The first time 0.70 runs**, it builds the library this way from your output folder, in the background. It also uses the Recent videos kept by 0.61 and earlier in `app_data/recent_videos`, for the videos that have a note: they hold the transcript in both languages and the whole description. Videos there that you never exported are not brought in, so export any you want to keep **before** updating. After that, `recent_videos` isn't used; delete it when you're happy with the library.

## Building a Windows .exe

Double-click `build_exe.bat` in the program's folder. It needs `rx_video_summarizer.py`, `build_helper.py` and the `rxvideo` folder next to it, plus `RxVideoSummarizer.ico` for the icon. It installs or updates PyInstaller, yt-dlp (with curl-cffi, for Rumble), Pillow and fpdf2, then builds `Rx Video Summarizer.exe`, a single file that runs without Python, with the icon, service presets, sound and PDF font packed inside.

If you use the program in `dist` yourself, its `app_data` folder (your library, settings and styles) is there too. The script asks whether to delete it: press Enter to keep it, or type `Y` to start fresh. It never goes into the zip.

In `dist` you get:

|                                       | What it is                                                   |
| ------------------------------------- | ------------------------------------------------------------ |
| `Rx Video Summarizer\`                | The program's folder: the `.exe`, the `LICENSE` (this program's, then those of everything inside the `.exe`), this `README.md` (**Help > Read Me**, F1) and its `_images` |
| `Rx Video Summarizer 0.90 portable.zip` | That folder and `READ ME FIRST.txt`, zipped, to hand out |

**Using it:** unzip the zip anywhere you can write to, such as `D:\Apps` or a USB drive (not `C:\Program Files`), and run the `.exe` in the `Rx Video Summarizer` folder. The program creates its `app_data` folder next to itself (settings, styles, library, log), so everything lives in that one folder: to move it, move the folder; to remove it, delete the folder. Exported notes aren't affected. Don't run it from inside the zip without unzipping: Windows would run it from a temporary folder and its settings would be lost. To update, close the program and unzip the new version over the old folder; `app_data` is kept. (An `_internal` folder left by 0.84 isn't used anymore and can be deleted.)

#### Windows protected your PC

Windows SmartScreen may show this blue window about an "unrecognized app" the first time you run a new build. It appears because the program is new to Windows and isn't signed with a paid code-signing certificate, not because a virus was found. If you got the zip from someone you trust:

- **At the warning:** click **More info**, then **Run anyway**.
- **To avoid it:** before unzipping, right-click the zip, choose **Properties**, check **Unblock** and click **OK**.
- **If there's no Run anyway button:** the PC may be managed by a workplace or school, or have Smart App Control turned on. Leave those protections on. On a managed PC, ask whoever looks after it.

The portable zip has these steps in `READ ME FIRST.txt`, next to the program's folder.

yt-dlp is built into the `.exe`. YouTube changes often, so if caption downloads start failing, run `build_exe.bat` again to get the newest yt-dlp. The JavaScript runtime that some YouTube videos need (QuickJS) is inside the `.exe` too, so there's nothing else to install. **Help > Check Setup...** runs the same checks as `--doctor`; from a command prompt in the program's folder, `"Rx Video Summarizer.exe" --doctor` prints them there.

If Windows shows an old icon after a rebuild, unpin the app and pin it again, or run `ie4uinit.exe -show`. If that doesn't work, clear the icon cache in PowerShell:

```powershell
Stop-Process -Name explorer -Force
Remove-Item "$env:LOCALAPPDATA\IconCache.db" -Force -ErrorAction SilentlyContinue
Remove-Item "$env:LOCALAPPDATA\Microsoft\Windows\Explorer\iconcache*" -Force -ErrorAction SilentlyContinue
Start-Process explorer.exe
```

## Troubleshooting

Start with **Help > Check Setup...** (or `--doctor`): it finds most setup problems on its own.

| Problem                                                      | Fix                                                          |
| ------------------------------------------------------------ | ------------------------------------------------------------ |
| "yt-dlp couldn't be loaded" or "too old"                     | Run the `pip install -U ...` command the message shows. It names the exact Python to use. |
| A warning at startup about a JavaScript runtime              | On Windows: the app's own `qjs.exe` is missing or was blocked, usually by a virus scanner. Get the program again, or install Deno (`winget install DenoLand.Deno`) and restart the app. On macOS and Linux: install Deno, then restart the app and the window you start it from. |
| "No transcript" for a video that has captions                | Usually yt-dlp needs an update, because YouTube changed something: update it, or get a newer build of the program. The message says when a missing JavaScript runtime is the likely cause. |
| "No transcript"                                              | The video has no captions: common for music videos, very new uploads and live streams. Captions that are part of the picture can't be read. If YouTube's player has a **CC** button, the video has real captions. |
| "YouTube sent them empty"                                    | Update yt-dlp with the command in the message, then restart the app. |
| Rumble: "turned the download away (HTTP 403)"                | Follow the message. Usually curl_cffi is missing from the Python the app runs with; the message shows the exact install command. For the `.exe`, rebuild with the current `build_exe.bat`. |
| HTTP 429 from YouTube                                        | YouTube is limiting your connection for a while. Wait a few minutes. |
| "...network protection (Cloudflare) turned the request away" | This isn't about your API key. Wait a few minutes and try again, and try without a VPN if you use one. |
| "...kept rejecting the request"                              | The message quotes the service's own reason. Usually it's the model: click **Test connection** and pick a model from the list, or set **Model** to `auto`. |
| "Choose a loaded model ID" or a wrong model                  | Click **Test connection** and pick a model from the list.    |
| The status line keeps saying the model *is thinking*, and no summary appears | The model is thinking in circles. Click **Stop**, set **Reasoning** to `low` (or `auto`), and try again. If it still happens, try **Regenerate** or another model. |
| Summaries of long videos are slow or split into many parts   | Load the model with a larger context in your AI server, and set **Context** to match. |
| The Transcript tab says "not translated"                     | Check **Translate** in Settings, then click **Regenerate**. |
| A summary or an answer isn't in English                     | The video isn't either. Check **Translate** in Settings, then click **Regenerate** or ask again. |
| **Ask video** misses parts of a long video in another language | Ask in the video's language: the parts are found by the words of your question. Or check **Translate** and click **Regenerate**, then ask in English. |
| The summary ends with "cut off"                              | The model reached its output limit. Try **Regenerate**, a shorter style, or a larger context. |
| The status line says the context was *assumed*               | Your AI server didn't report it. Set **Context** in Settings to what your model is loaded with. |
| "That isn't a link to a YouTube or Rumble video"             | The program only reads YouTube and Rumble videos. Copy the video's link from the address bar or its Share button. Channel and playlist pages aren't single videos. |
| "Rx Video Summarizer is already open"                        | Look for the window on the taskbar. If it isn't there, it may still be closing: wait a few seconds and start the program again. |
| "Transcript Not Saved"                                       | The note was saved and is in your library, but its transcript file couldn't be written, usually because it's open in another program. Close it there and export again. |
| "PDF Not Saved"                                              | The note was saved. If the message says fpdf2 isn't installed, run the command it shows. If the PDF is open in a viewer, close it and export again. |
| "...closed the connection before it answered"               | A server on your PC usually does that when it runs out of memory or crashes: check its window or log, then try again with a smaller model or a smaller **Context**. For a cloud service, try again in a moment. |
| "...is busy (HTTP 503). Trying again"                        | The service is overloaded for a moment. The app tries twice more on its own; if it still fails, wait a minute and click **Regenerate**. |
| The status line says `services.json` couldn't be read        | The app is using its built-in service presets. Fix the file (it must be valid JSON) or put back the original, then restart. |
| The status line says it couldn't write to `app_data`         | The program's folder is read-only (for example, `C:\Program Files`). Move it somewhere you can write to, such as Documents. Until then, its files are kept in the folder the message names. |
| Something else went wrong                                    | Look in the log file, `app_data/rx_video_summarizer.log`. It records errors with details the window doesn't show. |

## Privacy

The transcript, the cleaned-up words of the video's description, and your questions are sent only to the AI service you pick. With Strata, LM Studio or Ollama, everything stays on your PC. Settings (never API keys), your library and a small log file are kept on your PC in the `app_data` folder next to the program; see below.

## Settings and the app_data folder

Rx Video Summarizer is portable: it keeps its own files in an `app_data` folder next to the program, created on first run. Copy or move the program's folder, and your settings and library go with it. To start fresh, close the program and delete `app_data`.

```
app_data/
├── settings.json               Your settings and your own summary styles (never API keys)
├── library.db                  Your library: every exported video (see Your library)
├── recent_videos/              Kept by 0.61 and earlier; read once by 0.70, then unused
├── rx_video_summarizer.log     Errors and a few measurements, for troubleshooting
├── app.lock                    Held while the program is open (see below)
└── app.port                    How a second start finds the open window
```

- **Keep `app_data` out of OneDrive and Dropbox** if you can: a sync program can damage the library while the program has it open. Your notes folder can be anywhere. If the library is ever damaged, **Rebuild Library from Folder...** makes it again from your notes.
- **Your own styles** are in `settings.json` under `"custom_styles"`. Close the program before editing the file by hand, or your changes will be overwritten when it closes.
- **A folder you can't write to:** if the program is somewhere it can't write, such as `C:\Program Files`, it keeps its files in your user folder instead (Windows: `%LOCALAPPDATA%\Rx Video Summarizer`; macOS: `~/Library/Application Support/Rx Video Summarizer`; Linux: `~/.config/rx-video-summarizer`) and says so. `--doctor` shows which folder is in use.
- **One window per `app_data` folder.** Two windows would each keep their own copy of the settings, and whichever saved last would undo the other's changes. Starting the program again while it's open brings the open window to the front instead, even if it was minimized; `app.lock` and `app.port` make this work, and the lock is let go even after a crash. Several copies of the program, each with its own `app_data`, can all be open at the same time.

## Program files

```
Rx Video Summarizer/
├── rx_video_summarizer.py      Start the program here
├── run_summarizer.bat          Starts it on Windows (double-click)
├── build_exe.bat               Builds the Windows .exe and its portable zip
├── build_helper.py             Used by build_exe.bat: version details and LICENSE
├── requirements.txt            The Python packages it needs
├── RxVideoSummarizer.ico       App icon (the .exe and the window on Windows)
├── README.md
├── LICENSE
├── READ ME FIRST.txt           What to do about Windows' SmartScreen warning; goes into the portable zip
├── CHANGELOG.md                What changed in each version
├── _images/                    The screenshots and badges on this page
├── app_data/                   Your settings, library and log (created on first run)
└── rxvideo/                    The program itself
    ├── __init__.py
    ├── __main__.py
    ├── config.py
    ├── models.py
    ├── errors.py
    ├── messages.py
    ├── compat.py
    ├── links.py
    ├── captions.py
    ├── shownotes.py
    ├── download.py
    ├── ai_client.py
    ├── summarize.py
    ├── stylebook.py
    ├── history.py
    ├── library.py
    ├── library_import.py
    ├── export.py
    ├── mdtext.py
    ├── pdf_export.py
    ├── single_instance.py
    ├── assets/
    │   ├── services.json       The AI service presets
    │   ├── icon_16.png         Window icon (Linux and macOS)
    │   ├── icon_32.png
    │   ├── icon_48.png
    │   ├── ding.wav            The "note saved" sound
    │   ├── OpenSans-*.ttf      The PDF font: regular, bold, italic, bold italic
    │   ├── OFL.txt             The font's license (SIL Open Font License)
    │   ├── qjs.exe             QuickJS, for YouTube's JavaScript check (Windows)
    │   └── LICENSE-quickjs.txt
    └── gui/                    The window
        ├── __init__.py
        ├── app.py
        ├── tokens.py
        ├── theme.py
        ├── conventions.py
        ├── menus.py
        ├── library_window.py
        ├── settings_panel.py
        ├── tabs.py
        ├── jobs.py
        ├── reading.py
        ├── markdown_view.py
        ├── style_editor.py
        ├── summary_editor.py
        ├── icons.py
        └── widgets.py
```

Keep the `rxvideo` folder next to `rx_video_summarizer.py`. Without `assets`, the app still runs, but with Tk's own icon, no sound, the built-in service presets, and PDFs in a built-in font that only covers Western European letters.

### What each part does

**Starting the program**

| File                     | What it does                                                 |
| ------------------------ | ------------------------------------------------------------ |
| `rx_video_summarizer.py` | The launcher. It only starts `rxvideo`, so its name never changes between versions. |
| `rxvideo/__init__.py`    | The program's name and version number.                       |
| `rxvideo/__main__.py`    | Starts the program: sets up the log, runs `--doctor` if asked, otherwise opens the window and checks for a JavaScript runtime in the background. |

**Core: data, settings and messages**

| File          | What it does                                                 |
| ------------- | ------------------------------------------------------------ |
| `config.py`   | Settings you might want to change (default model, timeouts, chunk sizes), where `app_data` is, and loading the service presets. |
| `models.py`   | The data passed around: a `Video`, an AI `Answer`, an `Endpoint` (service, server, key, model), and the summary and question requests. |
| `errors.py`   | Every kind of problem the program can run into, with the facts about what happened. |
| `messages.py` | Every error message you see, in one place, with its help text and copyable commands. Change what a message says here. |
| `compat.py`   | Everything that depends on other programs' versions: Python and yt-dlp minimums, the JavaScript runtime and curl_cffi checks, and how LM Studio and Ollama report their loaded models. It also holds the `--doctor` check. Look here first when an update breaks something. |

**Getting the video**

| File          | What it does                                                 |
| ------------- | ------------------------------------------------------------ |
| `links.py`    | Recognizes and cleans YouTube and Rumble links, and builds the timed links used for clickable times. |
| `captions.py` | Joins caption files into timestamped paragraphs, places the chapters, handles languages, and tidies times in the AI's answers into the standard form. |
| `shownotes.py` | The video's description: written whole as the note's show notes, and sorted without AI for the summary (chapters, useful links and the creator's own words in; ads, promotions and social links out). |
| `download.py` | Downloads the video's details (title, date, views, description) and captions with yt-dlp: picks the best caption track (creator first, avoiding AI dubs), falls back through YouTube's translation, retries Rumble as different browsers, and fetches the thumbnail. |

**Talking to the AI**

| File             | What it does                                                 |
| ---------------- | ------------------------------------------------------------ |
| `ai_client.py`   | Talks to OpenAI-compatible servers: streams answers, hides "thinking" text, picks the model for `auto`, finds the context length, and retries when a service is busy. |
| `summarize.py`   | Writes summaries, translations and answers; splits and combines long transcripts; picks the parts that answer a question; suggests the note name. |
| `stylebook.py`   | The five built-in styles, the shared list-item layout, and your own. Change what a built-in style asks the AI for here. |

**Saving**

| File                 | What it does                                                 |
| -------------------- | ------------------------------------------------------------ |
| `history.py`         | Saves your settings in `app_data`. |
| `library.py`         | The library (`app_data/library.db`): exported videos, their summaries and questions, Recent, and search. |
| `library_import.py`  | Rebuilds the library from a notes folder: reads notes of every version and the transcript files. |
| `export.py`          | Writes the Markdown notes and transcript files: names, YAML properties, the thumbnail, the "note saved" sound. |
| `mdtext.py`          | Makes outside text safe in a note: HTML tags as text, code defused with an invisible character, pictures turned into links. |
| `single_instance.py` | Holds the `app_data` lock and brings the open window to the front when the program is started again. |
| `pdf_export.py`      | Saves the note as a PDF with fpdf2 and Open Sans: a bookmark for every heading, borrowed fonts for other scripts. |

**The window** (`rxvideo/gui/`)

| File                | What it does                                                 |
| ------------------- | ------------------------------------------------------------ |
| `app.py`            | The main window: layout, current video, jobs, Recent, Copy, Export, the library, shortcuts, light and dark mode. |
| `library_window.py` | The Library window: search, filters, sorting, missing notes, Rescan. |
| `settings_panel.py` | The Settings card. Remembers each service's own server, model and context. |
| `tabs.py`           | The Summary, Transcript and Ask video tabs, including Find and what the tabs say while empty. |
| `jobs.py`           | Runs the slow work in the background so the window never freezes, and ignores a stopped job's late results. |
| `reading.py`        | What the three reading boxes share: look, clickable times, cursor, line length. |
| `tokens.py`         | The design tokens: spacing, sizes, type ramp, every color, light and dark. Change a color here and the whole window follows. |
| `theme.py`          | Applies the tokens: fonts, ttk styles and classic Tk colors; switches between light and dark while open. |
| `conventions.py`    | What differs by system: Ctrl or Cmd, menu shortcuts, dialog button order, dark mode detection, the dark title bar. |
| `menus.py`          | The menu bar, with every command and its shortcut.           |
| `markdown_view.py`  | Shows Markdown and turns the box back into Markdown for Copy and Export. |
| `style_editor.py`   | The **Edit styles...** window.                               |
| `summary_editor.py` | Edit summary and Edit Q&A: the editor in the tabs, its toolbar and list keys. |
| `icons.py`          | Draws the editor's toolbar icons, for light and dark mode.   |
| `widgets.py`        | Small parts: tooltips, message boxes with clickable links, confirmation dialogs, scroll bars, the clipboard. |

## License

Rx Video Summarizer is released under the [MIT License](LICENSE): you may use, copy, change and share it, including commercially, as long as the copyright notice and license text stay with it.

## Acknowledgments

Built on [yt-dlp](https://github.com/yt-dlp/yt-dlp), [curl_cffi](https://github.com/lexiforest/curl_cffi), [QuickJS-ng](https://github.com/quickjs-ng/quickjs) (MIT license, in `rxvideo/assets/LICENSE-quickjs.txt`), [Pillow](https://python-pillow.org) and [fpdf2](https://py-pdf.github.io/fpdf2/) (LGPL-3.0 license); the window uses Python's Tkinter. PDFs use the [Open Sans](https://github.com/googlefonts/opensans) font (SIL Open Font License 1.1, in `rxvideo/assets/OFL.txt`). YouTube is a trademark of Google LLC and Rumble of Rumble Inc.; this project isn't affiliated with either.