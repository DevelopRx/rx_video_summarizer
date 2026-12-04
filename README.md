# Rx Video Summarizer

![image-20261203175138935](_images/image-20261203175138935.png)

**Rx Video Summarizer** is a desktop tool that summarizes a video from its link and saves the result as a structured Markdown note (optional pdf). It works with YouTube and Rumble. It's tested on Windows 11 and on Linux (Ubuntu 24.04, under WSL on Windows 11). It should also run on macOS, but hasn't been tested there yet.

It fetches the captions the site already provides, creator-authored when available and auto-generated otherwise, and summarizes that text with the AI you choose. No audio download, no speech-to-text step. You can use local models through Strata, Ollama and LM Studio; cloud services such as Gemini, Groq, and OpenRouter; Claude through Claude Code; or any OpenAI-compatible server.

Summary styles cover key points, short summary, detailed notes with chapters, key moments, the list a title promises ("11 Ways to Peel a Banana"), and your own custom instructions. Long transcripts are split to fit your model's context window, so nothing is silently dropped. Timestamps in the summary and answers open the video at that moment. Ask Video answers questions from the transcript, with timestamps. Export is one clean Markdown note, with the transcript, Q&A and YAML properties if you want them.

Full featured, with no account and no subscription, and no usage limits when you use a local model.

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Tested on Windows and Linux](https://img.shields.io/badge/tested-Windows%20%7C%20Linux-brightgreen)
![macOS: untested](https://img.shields.io/badge/macOS-untested-yellow)
![Version 0.51](https://img.shields.io/badge/version-0.51-green)
![License: MIT](https://img.shields.io/badge/license-MIT-blue)

---

## Features

- **YouTube and Rumble.** Paste a link from either site. The app uses the captions the site already has: creator captions when they exist, otherwise auto-generated ones. It handles AI-dubbed YouTube videos correctly, so you get the spoken language, not a dub track.
- **Clean links.** **Paste** drops the extras sites add to links (tracking, playlist and start-time parts), so your notes get plain video links.
- **A fresh start for each video.** Pasting a link to a different video clears the Summary, Transcript and Ask Video tabs.
- **Any AI you like.** Strata, LM Studio and Ollama on your PC; Gemini, Groq and OpenRouter in the cloud (all with free tiers); Claude through Claude Code with your Pro/Max plan; or any OpenAI-compatible server.
- **Live summaries.** The summary appears as it's written, and **Stop** (or Esc) ends it at any point.
- **Summary styles.** Key Points, Short Summary, Detailed Notes, Key Moments and List from Title, plus your own styles with your own instructions. The built-in styles all use the same layout and the same `m:ss` times (see [Summary styles](#summary-styles)).
- **Clickable timestamps.** Times like `12:34` in the summary, the transcript and the answers open the video at that moment, and become links in the exported note.
- **Ask Video.** Ask questions about the video and get answers from the transcript, with follow-up questions and timestamps.
- **Transcript tab.** The full transcript in timestamped paragraphs, with the creator's chapters as headings and Find (Ctrl+F).
- **Any language.** Videos in other languages are summarized in English, and the transcript is translated: by YouTube when it can, otherwise by the AI.
- **Long videos.** The app finds out how much text your model can read at once and splits long transcripts to fit, so nothing is silently cut off.
- **Recent videos.** The last 30 videos are kept between sessions: transcript, summaries and questions. **Recent** opens one again with no new download and no AI.
- **Markdown notes.** One click exports a note with:
  - the title, date, channel and link, then the thumbnail;
  - optionally YAML properties (front matter);
  - optionally the full transcript and your questions and answers.

  A short sound plays when the note is saved.
- **PDF too.** Tick **Also Save PDF**, and every export also saves the note as a PDF, with bookmarks for its sections: the contents panel at the side of a PDF viewer.
- **Copy** puts the same Markdown on the clipboard, with whatever is ticked.
- **Easy to read.** Zoom the text with Ctrl+plus and Ctrl+minus, make the buttons larger, and fold the settings away to give the summary more room. Hover over a control for a short explanation.
- **One window.** Starting the program while it's already open brings the open window to the front instead of opening a second one.
- **Setup check.** `--doctor` checks everything the app needs and says what to fix.

## Quick start

1. Install [Python](https://www.python.org/downloads/) 3.11 or newer (current yt-dlp needs it), including **tcl/tk**, which is ticked by default in the Windows installer.
2. In the program's folder, install the packages:
   ```
   python -m pip install -U -r requirements.txt
   ```
3. Install [Deno](https://docs.deno.com/runtime/getting_started/installation/), a free JavaScript runtime that YouTube now needs (see [Requirements](#requirements)):
   ```
   winget install DenoLand.Deno
   ```
   Then close and reopen PyCharm, or the window you start the app from, so it finds Deno.
4. Run the app:
   ```
   python rx_video_summarizer.py
   ```
   On Windows you can double-click `run_summarizer.bat` instead.
5. In **Settings**, pick a **Service** and click **Test Connection** (see [Setting up each service](#setting-up-each-service)).
6. Paste a YouTube or Rumble link and click **Summarize**.

If something doesn't work, check your setup:

```
python rx_video_summarizer.py --doctor
```

It checks the program's own files and service presets, the `app_data` folder, Python, Tkinter, yt-dlp, the JavaScript runtime, curl_cffi, Pillow, fpdf2 (by making a small test PDF with bookmarks) and Claude Code, marks each one OK, WARN or FAIL, and says what to fix. On Windows, `run_summarizer.bat --doctor` does the same.

### Requirements

| Package | Needed? | What it's for |
|---|---|---|
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) 2025.11.12 or newer | Required | Downloads the captions and video details. The app tells you if yours is too old. `[default]` adds the helper packages yt-dlp recommends for YouTube. |
| [Deno](https://deno.com) (or Node.js 22 or newer) | Needed for YouTube | YouTube makes yt-dlp solve a JavaScript check before it gives out captions. Without a JavaScript runtime, many videos come back with no captions. The app warns at startup if it can't find one. |
| [curl_cffi](https://github.com/lexiforest/curl_cffi) | Needed for Rumble | Rumble only lets in programs that connect like a web browser. The `curl-cffi` part of `requirements.txt` adds it. |
| [Pillow](https://python-pillow.org) | Thumbnail | Shows the thumbnail and saves it with the note |
| [fpdf2](https://py-pdf.github.io/fpdf2/) | Also Save PDF | Makes the PDF. Pure Python, so it installs the same way on every system. |
| Tkinter | Comes with Python | Draws the window |
| [PyInstaller](https://pyinstaller.org) | Only to build the `.exe` | `build_exe.bat` installs it for you |
| [Claude Code](https://code.claude.com/docs/en/quickstart) | Only for the Claude Code service | A separate program, not a Python package |

Everything else the app uses is part of Python's standard library.

## AI services

| Service | Runs on | Needs | Notes |
|---|---|---|---|
| **Strata** | your PC | a loaded model | `http://127.0.0.1:47831/v1` |
| **LM Studio** | your PC | a loaded model | `http://localhost:1234/v1`; load the model with a larger context than the 4,096 default for long videos |
| **Ollama** | your PC | a pulled model | `http://localhost:11434/v1` |
| **Gemini** | Google's cloud | free API key from [aistudio.google.com](https://aistudio.google.com) | or set `GEMINI_API_KEY` |
| **Groq** | Groq's cloud | free API key from [console.groq.com](https://console.groq.com) | or set `GROQ_API_KEY` |
| **OpenRouter** | OpenRouter's cloud | free API key from [openrouter.ai](https://openrouter.ai) | or set `OPENROUTER_API_KEY`; uses `openrouter/free`, OpenRouter's Free Models Router |
| **Claude Code** | Anthropic's cloud | [Claude Code](https://code.claude.com/docs/en/quickstart) and a Claude Pro/Max plan | no API key; see below |
| **Custom** | anywhere | an OpenAI-compatible server | type its address in **Server**; see [Custom servers](#custom-servers) |

Picking a **Service** fills in its **Server** address for you. With **Model** set to `auto`:
- **Local servers** (Strata, LM Studio and Ollama): the app uses the model the server has loaded, even though LM Studio and Ollama list every downloaded model.
- **Cloud services:** the app uses the service's recommended model, for example `openai/gpt-oss-120b` on Groq. On OpenRouter it's `openrouter/free`, which picks a free model that can write summaries for each request.

Either way, it skips embedding, speech, safety and tool-call-only models, which can't write summaries. **Test Connection** lists the models the server offers and says which one `auto` will use.

The presets (server addresses, default models, key variables) are in `rxvideo/assets/services.json`. You can edit that file to change a default model or add a service. If the file is missing or can't be read (a typo while editing it, say), the app still starts with its built-in presets, and the status line and `--doctor` say what's wrong with the file.

API keys you paste are kept only while the app is open; they are never written to disk. A key typed for one service is never sent to another. To avoid pasting a key every time, set the environment variable shown in the table.

Most of the testing was done with Strata and with a Claude Pro/Max plan through Claude Code.

### Setting up each service

#### Strata (local)

1. Start Strata and load a model.
2. In Rx Video Summarizer, pick **Strata** as the **Service**. The server address is filled in for you:
   ```
   http://127.0.0.1:47831/v1
   ```
3. Click **Test Connection**.

#### LM Studio (local)

Tested with `google/gemma-4-e4b` (6.3 GB).

1. In LM Studio, open **Model Server → Local Server** and click **Load Model**.
2. At the top left, next to **Reachable at:**, click the copy button to copy the server address.
3. In Rx Video Summarizer, pick **LM Studio** as the **Service**, paste the address into **Server**, and add `/v1` to the end (for example `http://localhost:1234/v1`).
4. Click **Test Connection**.

#### Ollama (local)

Tested with [su_robin/gemma-4-E4B-it-Q4_K_M](https://ollama.com/su_robin/gemma-4-E4B-it-Q4_K_M).

1. Install Ollama and download a model.
2. In Rx Video Summarizer, pick **Ollama** as the **Service**. The server address is filled in for you:
   ```
   http://localhost:11434/v1
   ```
3. Click **Test Connection**.

#### Gemini (Free)

1. Go to [aistudio.google.com](https://aistudio.google.com) and sign in with your Google account.
2. Click **Get API key** in the left sidebar (or go straight to [aistudio.google.com/apikey](https://aistudio.google.com/apikey)), then **Create API key**, and copy it.
3. In Rx Video Summarizer, pick **Gemini** as the **Service** and paste the key into **API Key**. The server address is filled in for you:
   ```
   https://generativelanguage.googleapis.com/v1beta/openai
   ```
4. Click **Test Connection**.

The default model is `gemini-3.8-flash`. Testing was also done with `models/gemini-3.6-flash`, picked from the **Model** list.

#### Groq (Free)

1. Sign up at [console.groq.com](https://console.groq.com) with your email address, and create an API key.
2. In Rx Video Summarizer, pick **Groq** as the **Service** and paste the key into **API Key**.
3. Click **Test Connection**. With **Model** set to `auto`, the app uses `openai/gpt-oss-120b`.

#### OpenRouter (Free)

1. Sign up at [openrouter.ai](https://openrouter.ai), then go to [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys), click **Create API key**, and copy it.
2. In Rx Video Summarizer, pick **OpenRouter** as the **Service** and paste the key into **API Key**. The server address is filled in for you:
   ```
   https://openrouter.ai/api/v1
   ```
3. Click **Test Connection**. With **Model** set to `auto` (or `openrouter/free`), the app uses OpenRouter's Free Models Router. For each request, it picks one of OpenRouter's free models that can write summaries.

A few things to know:
- **The model can change from one summary to the next**, so quality and style may vary a little. To use the same model every time, pick one ending in `:free` from the **Model** list. **Test Connection** lists only the free ones.
- **Free models have daily limits.** If you reach the limit, try again later. Buying OpenRouter credits raises it.
- **Some free models can't write summaries.** If you pick one of these, the app tells you so. Pick another model or go back to `auto`.

#### Claude Code (your Claude Pro/Max plan)

The **Claude Code** service runs Anthropic's Claude Code command-line tool in the background, so summaries use your Claude plan instead of an API key.

1. Install Claude Code. In PowerShell:
   ```
   irm https://claude.ai/install.ps1 | iex
   ```
2. In a new PowerShell window, run `claude`, sign in with your Claude account (the subscription option), then type `/exit`.
3. In Rx Video Summarizer, pick **Claude Code** as the **Service** and click **Test Connection**.

A few things to know:
- **The Claude desktop app isn't enough.** Its Code tab can't be used by other programs, so install the command-line tool as well. If typing `claude` in PowerShell opens the desktop app instead, run `$HOME\.local\bin\claude.exe` for step 2. The summarizer finds the tool there by itself.
- **It shares your plan's limits.** Summaries count toward the same usage limits as the Claude app.
- **It only writes text.** Claude Code runs hidden, in a new empty folder, with its tools switched off, so it never touches your files.
- **Your own Claude Code setup is left out.** It runs in safe mode (`--safe-mode`), so your CLAUDE.md, hooks, plugins and skills don't affect the summaries. A Claude Code too old to have safe mode isn't used without it: the app asks you to run `claude update` instead.
- **Model names** are plain names such as `sonnet`, `opus` or a full Claude model ID. Anything else in the **Model** box is refused with a message.
- **It bills your plan, not an API key.** If `ANTHROPIC_API_KEY` is set on your PC, the app hides it from Claude Code.

#### Custom servers

**Custom** works with any server that speaks the OpenAI chat API (the `/v1/chat/completions` and `/v1/models` addresses that most AI servers offer). Use it for a server that isn't in the list: another program on your PC, an AI server on another computer, or a cloud service.

1. Start the server and load a model.
2. In Rx Video Summarizer, pick **Custom** as the **Service** and type the server's address into **Server**, ending in `/v1`.
3. If the server needs an API key, paste it into **API Key**. For a server that doesn't use keys, leave the box as it is.
4. Click **Test Connection**. It lists the models the server offers. Leave **Model** on `auto`, or pick one from the list.

Some common addresses (check your server's own documentation if yours is set up differently):

| Server | Address |
|---|---|
| llama.cpp (`llama-server`) | `http://localhost:8080/v1` |
| vLLM | `http://localhost:8000/v1` |
| KoboldCpp | `http://localhost:5001/v1` |
| text-generation-webui | `http://localhost:5000/v1` |
| Jan | `http://localhost:1337/v1` |
| LM Studio or Ollama on another PC | `http://192.168.1.20:1234/v1` or `http://192.168.1.20:11434/v1` (that PC's address) |
| OpenAI | `https://api.openai.com/v1` (needs a paid API key) |
| Mistral | `https://api.mistral.ai/v1` (needs an API key) |

A few things to know:
- **The app remembers the address, model and context** for Custom, like every other service. It does not remember the key: paste it again after restarting the app. Unlike the built-in cloud services, Custom has no environment variable for its key.
- **`auto` picks the loaded model** when the server reports which one is loaded (LM Studio and Ollama do), otherwise the first chat model in the server's list. If that's not the one you want, pick it from the **Model** list.
- **Context:** the app asks the server how much text the model can read at once. llama.cpp, LM Studio, Ollama and vLLM report it; many others, and most cloud services, don't. Then the status line says the context was *assumed* (8,192 tokens), and long videos are split into more parts than needed. Set **Context** to what your model is loaded with, or to the model's limit for a cloud service.
- **A server on another computer** must be set to accept connections from the network, not only from its own PC: in LM Studio, turn on **Serve on Local Network**; for Ollama, set `OLLAMA_HOST=0.0.0.0` on that PC; for llama.cpp, start it with `--host 0.0.0.0`.
- **Use `https://` for anything outside your home network.** With `http://` the transcript, your questions and your API key travel unencrypted.
- **Local or cloud:** a Custom server on your PC or home network (`localhost`, `192.168.x.x`, a computer name such as `mypc` or `mypc.local`) is treated like LM Studio or Ollama: the app may send a tiny request to load the model, and asks the server's own model lists for the context. A server on the internet, such as `api.openai.com`, gets neither.

## Using the app

The window, from top to bottom:

1. **Video Link**, with **Recent**, **Paste** (bold when the clipboard holds a YouTube or Rumble link), **Summarize** and **Stop**.
2. **Style**, with **Regenerate** and **Edit Styles...**. On the right, **Show Settings** / **Hide Settings** folds the Settings section away. While it's hidden, the service and model are shown next to the button.
3. **Settings:**
   - **Service**, **Server**, **API Key** and **Test Connection**
   - **Model**, **Reasoning** and **Context**
   - **Output Folder** and **Also Save PDF**
   - **Text Size** and **Larger Buttons and Labels**
4. The **Summary**, **Transcript** and **Ask Video** tabs.
5. **Note Name**, then **Include:** (**Note Properties (YAML)**, **Transcript**, **Q&A**), then **Copy**, **Export Markdown** and **Open Folder**.
6. The status line.

| Control | What it does |
|---|---|
| **Recent** | Opens a video you summarized before, with its transcript, summaries and questions. No new download, no AI. **Clear Recent Videos...** at the bottom deletes the kept copies. |
| **Paste** | Pastes the link from the clipboard, without tracking, playlist or start-time extras. A link to a different video clears the three tabs. |
| **Summarize** | Downloads the captions and writes the summary in the chosen style. A video in **Recent** uses its kept transcript. |
| **Regenerate** | Writes the chosen style again from the same transcript, without downloading it again |
| **Style** | Styles this video already has a summary in are marked with a ✓ in the list. Picking one shows that summary again, with no AI |
| **Edit Styles...** | Adds your own styles: a name, instructions for the AI and a file-name ending |
| **Context** | How many tokens the model can read at once. Leave on `auto` unless the status line says the value was *assumed*. Then set it to what your model is loaded with. |
| **Reasoning** | How hard reasoning models think, if the service supports it. `auto` (the default) uses `low`: good summaries in the least time, and it keeps small local reasoning models from thinking in circles without ever answering. Choose `medium` or `high` to let the model think longer; a service that doesn't take the setting simply ignores it. |
| **Text Size** | Size of the text in the three tabs, 8 to 24 pt |
| **Larger Buttons and Labels** | Makes every control one size larger |
| **Note Name** | Suggested by the AI, editable; used for the folder and file names |
| **Ask Video** tab | Type a question and press Enter; follow-up questions remember the earlier ones; **Clear** starts over |
| **Find** (Transcript tab) | Highlights every match; shows "3 of 12" |
| **Copy** / **Export Markdown** | Copy the note to the clipboard, or save it; the Include checkboxes choose what's in it |
| **Also Save PDF** | **Export Markdown** also saves the note as a PDF next to it, with bookmarks (see [PDF copies](#pdf-copies)) |
| **Open Folder** | Opens the folder of the note you just exported |

Hover over most controls for a short explanation. The app remembers your settings, styles, text size and whether Settings is shown.

**Keyboard:**
- **Link box:** Enter summarizes, and Esc stops.
- **Transcript:** Ctrl+F jumps to Find; Enter and Shift+Enter move to the next and previous match.
- **Text Size:** Ctrl+plus, Ctrl+minus and Ctrl+0, or Ctrl+mouse wheel over the text.

Click any blue time, a chapter heading, or the thumbnail to open the video at that point. In error messages, click a blue link or command to copy it.

## Summary styles

The built-in styles all write their output the same way, so notes look alike whichever style made them:
- **Times** are always `m:ss` (`h:mm:ss` after the first hour, for example `1:02:30`), and always come **before** the text they belong to: at the start of a list item or heading. Each one is a link that opens the video at that moment.
- **List items** are written as a time, a short name in bold, a dash, and a description:
  `- 12:34 **Short name** — description`
- **No extras:** no title (the window already shows it), no "Here is the summary" opening and no closing remarks.

The app also tidies the AI's answer before showing it: times in parentheses or bold, ranges such as `3:10 - 4:20`, and leading zeros such as `00:04:05` all become the standard form.

| Style | What you get |
|---|---|
| **Key Points** | One sentence on what the video is about, then the 5-10 most important points, each with its time. |
| **Short Summary** | One or two paragraphs of plain prose, with no headings, lists or times. |
| **Detailed Notes** | Four sections, in this order: **Chapters** (each with its time, before the title: the creator's own chapters when the video has them, otherwise chapters the AI makes from the content); **Overview** (two to four sentences); **Main Topics** (a heading per topic, starting with its time, such as `### 2:10 How Panels Work`, with the full detail of that part of the video under it); and **Takeaways** (3-6 points, with times where they make sense). |
| **Key Moments** | The 6-12 most important moments, in the order they happen, each with its time. |
| **List from Title** | The list the title promises ("11 Ways to Peel a Banana"), in the video's order, each item with its time, name and a short description. Numbered when the video counts, ranks or steps through the items; bullets otherwise. If the video covers a different number than the title says, a line at the end says so. |

**Chapters:** when the video has the creator's chapters, every style except Detailed Notes (which has its own Chapters section) shows them at the top, before the summary, with the summary under a heading with the style's name.

Every style, including your own, gets the transcript with its times. Your own styles also follow the rules for times and the "no extras" rule, because those are part of the instructions every summary gets. To get the same list layout in your own style, copy a built-in one with **Edit Styles...** → **Copy** and change its instructions.

## Exported notes

Notes are saved in **Documents\Video Summaries** by default; you can change this with **Output Folder**. Each video gets its own folder, and each style its own file:

```
Video Summaries/
└── Solar Panels Explained/
    ├── Solar Panels Explained - keypts.md
    ├── Solar Panels Explained - moments.md
    ├── Solar Panels Explained - list.md
    ├── Solar Panels Explained - list.pdf      (with Also Save PDF ticked)
    └── _images/
        └── Solar Panels Explained.jpg
```

With **Note Properties (YAML)** ticked, a note (and anything you copy) starts with:

```yaml
---
title: "How Solar Panels Work"
channel: "Demo Channel"
url: "https://www.youtube.com/watch?v=abc123"
published: 2026-01-02
duration: "12:34"
style: "Key Points"
created: 2026-11-30
tags:
  - youtube
---
```

The tag is `youtube` or `rumble`, depending on where the video is from.

The note body is exactly what the Summary tab shows, including any edits you make there: the title, date and link, then the thumbnail, then the summary. The AI's headings keep their levels, and code blocks are copied as they are. Timestamps become links that open the video at that moment. With **Transcript** ticked, the full transcript follows, with chapter headings; with **Q&A** ticked, so do your questions and answers.

Captions and the AI's answers come from outside, so any HTML tag in them (such as `<img ...>` or `<script>`) is written as `&lt;img ...>`: Typora, Obsidian and other Markdown apps show it as text instead of running it. Code in backticks or code blocks is left as it is.

In the exported note, the thumbnail is shown at 33% the way [Typora](https://typora.io) does it, linked to the video:

```html
<a href="https://www.youtube.com/watch?v=abc123"><img src="_images/How%20Solar%20Panels%20Work.jpg" alt="How Solar Panels Work" style="zoom:33%;" /></a>
```

The image file itself is saved full size. **Copy** uses the full-size thumbnail from the web instead.

A short sound plays about a second after the note is saved.

### PDF copies

With **Also Save PDF** ticked (in Settings, next to **Output Folder**), **Export Markdown** also saves the note as a PDF with the same name, next to it. The PDF has:

- **Bookmarks** for every heading, nested the way the note is: the title, then Chapters, Overview, Main Topics with each topic under it, Takeaways, and Transcript with each chapter under it. PDF viewers show them as a contents panel at the side, and the PDF opens with that panel showing.
- **Clickable times** that open the video at that moment, like in the note.
- **The same content as the note:** the thumbnail, and the transcript and questions if they're ticked. The YAML properties are left out; they're only for Markdown apps.
- **Only the note's own thumbnail** from its `_images` folder. Any other picture a note's text points to (the summary comes from the AI, which reads the video's captions) is left out, so a PDF can never pick up another file from your computer.

The PDF uses the Open Sans font, which comes with the program. For other scripts, such as Chinese, Japanese, Korean or Hindi, it borrows a font your computer already has (Microsoft YaHei, Yu Gothic, Malgun Gothic, Nirmala UI on Windows; Arial Unicode or PingFang on macOS; Noto on Linux). Right-to-left scripts such as Arabic and Hebrew show their letters, but not joined up or in the right order. Pages are A4 (`PAGE_FORMAT` in `rxvideo/pdf_export.py`).

If the PDF can't be saved (for example, because it's open in another program), the note is still saved and a message says why.

## Recent videos

The app keeps the last 30 videos you summarized, so you can come back to them after closing it: the transcript (and its translation), the thumbnail, the note name, the latest summary in each style, and your questions and answers. Open one with **Recent**: it shows the style you used last, and the other styles kept for that video are marked with a ✓ in the **Style** list; pick one to see it. Edits you make in the Summary tab are not kept, so export or copy an edited summary before moving on.

They're stored in `app_data/recent_videos`, next to the settings file (see [Settings and the app_data folder](#settings-and-the-app_data-folder)). **Recent** → **Clear Recent Videos...** deletes them. Notes you exported are not affected. The video on screen stays on screen, but it's kept again only if you do something new with it (a new summary, a question, a translation).

## Building a Windows .exe

Double-click `build_exe.bat` in the program's folder. It needs `rx_video_summarizer.py` and the `rxvideo` folder next to it, plus `RxVideoSummarizer.ico` for the icon (without it, the .exe gets Python's icon). It installs or updates PyInstaller, yt-dlp (with curl-cffi, for Rumble) and Pillow, then builds `dist\Rx Video Summarizer.exe`, a single file that runs without Python. It also installs fpdf2, for **Also Save PDF**. The icon, the service presets, the sound and the PDF font are packed inside it. Put the .exe in a folder you can write to (not `C:\Program Files`), because it creates its `app_data` folder next to itself.

yt-dlp is built into the `.exe`. YouTube changes often, so if caption downloads start failing, run `build_exe.bat` again to get the newest yt-dlp. Deno is not built in: install it on the PC as in the [Quick start](#quick-start). The `.exe` also accepts `--doctor` when started from a command prompt.

If Windows still shows an old icon after a rebuild, unpin the app from the taskbar and pin it again, or run `ie4uinit.exe -show`. If that doesn't work, you can clear the cache completely in PowerShell:

```powershell
Stop-Process -Name explorer -Force
Remove-Item "$env:LOCALAPPDATA\IconCache.db" -Force -ErrorAction SilentlyContinue
Remove-Item "$env:LOCALAPPDATA\Microsoft\Windows\Explorer\iconcache*" -Force -ErrorAction SilentlyContinue
Start-Process explorer.exe
```

## Troubleshooting

Start with `python rx_video_summarizer.py --doctor`: it finds most setup problems on its own.

| Problem | Fix |
|---|---|
| "yt-dlp couldn't be loaded" or "too old" | Run the `pip install -U ...` command the message shows. It names the exact Python to use. |
| A warning at startup about a JavaScript runtime | Install Deno (`winget install DenoLand.Deno`), then close and reopen PyCharm (or the window you start the app from) and the app. |
| "No transcript" for a video that has captions | Usually no JavaScript runtime, or one installed while PyCharm or the app was already open. Install Deno and restart both. The message says when this is the likely cause. |
| "No transcript" | The video has no captions: common for music videos, very new uploads and live streams. Captions that are part of the picture can't be read. If YouTube's player has a **CC** button that turns the captions on and off, the video has real captions. |
| "YouTube sent them empty" | Update yt-dlp with the command in the message, then restart the app. |
| Rumble: "turned the download away (HTTP 403)" | Follow the message. Usually it means curl_cffi is missing from the Python the app runs with; the message shows the exact install command. For the `.exe`, rebuild it with the current `build_exe.bat`. |
| HTTP 429 from YouTube | YouTube is limiting your connection for a while. Wait a few minutes. |
| "...network protection (Cloudflare) turned the request away" | This isn't about your API key. Wait a few minutes and try again, and try without a VPN if you use one. |
| "...kept rejecting the request" | The message quotes the service's own reason. Usually it's the model: click **Test Connection** and pick a model from the list, or set **Model** to `auto`. |
| "Choose a loaded model ID" or a wrong model | Click **Test Connection** and pick a model from the list. |
| The status line keeps saying the model *is thinking*, and no summary appears | The model is thinking in circles. Click **Stop**, set **Reasoning** to `low` (or `auto`), and try again. If it still happens, try **Regenerate** or another model. |
| Summaries of long videos are slow or split into many parts | Load the model with a larger context in your AI server, and set **Context** to match. |
| The summary ends with "cut off" | The model reached its output limit. Try **Regenerate**, a shorter style, or a larger context. |
| The status line says the context was *assumed* | Your AI server didn't report it. Set **Context** in Settings to what your model is loaded with. |
| Claude Code: "isn't installed" or "not signed in" | Follow the steps in the message. Click the blue commands to copy them. |
| Claude Code: "The Claude desktop app is installed, but..." | Install the Claude Code command-line tool as well (see above). |
| "Rx Video Summarizer is already open" | A window is already open, but it didn't come to the front. Look for it on the taskbar. If it isn't there, it may still be closing: wait a few seconds and start the program again. |
| "PDF Not Saved" | The note was saved. If the message says fpdf2 isn't installed, run the command it shows. If the PDF is open in a PDF viewer, close it and export again. |
| "...is busy (HTTP 503). Trying again" | The service is overloaded for a moment. The app tries twice more on its own; if it still fails, wait a minute and click **Regenerate**. |
| The status line says `services.json` couldn't be read | The app is using its built-in service presets. Fix the file (it must be valid JSON) or put back the original from the program's download, then restart. |
| Something else went wrong | Look in the log file, `app_data/rx_video_summarizer.log`. It records errors with details the window doesn't show, including a problem that stops the program from starting. |
| The status line says it couldn't write to `app_data` | The program's folder is read-only (for example, it's in `C:\Program Files`). Move the program's folder somewhere you can write to, such as Documents. Until then, its files are kept in the folder the message names. |

## Privacy

The transcript, and your questions, are sent only to the AI service you pick. With Strata, LM Studio or Ollama, everything stays on your PC. Settings (never API keys), recent videos and a small log file are kept on your PC in the `app_data` folder next to the program; see below.

## Settings and the app_data folder

Rx Video Summarizer is portable: it keeps its own files in an `app_data` folder next to the program, and creates the folder the first time it runs. Copy or move the program's folder, and your settings and recent videos go with it. To start fresh, close the program and delete `app_data`.

```
app_data/
├── settings.json               Your settings and your own summary styles (never API keys)
├── recent_videos/              The last 30 videos: transcripts, summaries, questions, thumbnails
├── rx_video_summarizer.log     Errors and a few measurements, for troubleshooting
├── app.lock                    Held while the program is open (see below)
└── app.port                    How a second start finds the open window
```

For the `.exe`, `app_data` is created next to `Rx Video Summarizer.exe`.

- **Your own styles** are in `settings.json`, under `"custom_styles"`. Close the program before editing the file by hand, or your changes will be overwritten when it closes.
- **A folder you can't write to:** if the program is in a folder it can't write to, such as `C:\Program Files`, it keeps its files in your user folder instead (Windows: `%LOCALAPPDATA%\Rx Video Summarizer`; macOS: `~/Library/Application Support/Rx Video Summarizer`; Linux: `~/.config/rx-video-summarizer`) and says so in the status line. `--doctor` shows which folder is in use.
- **One window at a time.** Only one window can use an `app_data` folder at a time. Two windows would each keep their own copy of the settings, and whichever saved last would undo the other's changes, such as a custom style you just added. Starting the program again while it's open brings the open window to the front instead, even if it was minimized. If that doesn't work, a message says the program is already open. `app.lock` and `app.port` make this work. The lock is let go when the program ends, even after a crash, so it never stops the program from starting.
- **Several copies** of the program each have their own `app_data`, and their own settings and recent videos. They can all be open at the same time.

## Program files

```
Rx Video Summarizer/
├── rx_video_summarizer.py      Start the program here
├── run_summarizer.bat          Starts it on Windows (double-click)
├── build_exe.bat               Builds the Windows .exe
├── requirements.txt            The Python packages it needs
├── RxVideoSummarizer.ico       App icon (the .exe and the window on Windows)
├── README.md
├── LICENSE
├── CHANGELOG.md                What changed in each version
├── _images/                    Pictures for this page
├── app_data/                   Your settings, recent videos and log (created on first run)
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
    ├── download.py
    ├── ai_client.py
    ├── claude_code.py
    ├── summarize.py
    ├── stylebook.py
    ├── history.py
    ├── export.py
    ├── pdf_export.py
    ├── single_instance.py
    ├── assets/
    │   ├── services.json       The AI service presets
    │   ├── icon_16.png         Window icon (Linux and macOS)
    │   ├── icon_32.png
    │   ├── icon_48.png
    │   ├── ding.wav            The "note saved" sound
    │   ├── OpenSans-*.ttf      The PDF font: regular, bold, italic, bold italic
    │   └── OFL.txt             The font's license (SIL Open Font License)
    └── gui/                    The window
        ├── __init__.py
        ├── app.py
        ├── settings_panel.py
        ├── tabs.py
        ├── jobs.py
        ├── reading.py
        ├── markdown_view.py
        ├── style_editor.py
        └── widgets.py
```

Keep the `rxvideo` folder next to `rx_video_summarizer.py`. Without `assets`, the app still runs, but with Tk's own icon, no sound, the built-in service presets, and PDFs in a built-in font that only covers Western European letters.

### What each part does

**Starting the program**

| File | What it does |
|---|---|
| `rx_video_summarizer.py` | The launcher. It only starts `rxvideo`, so its name never changes between versions. |
| `rxvideo/__init__.py` | The program's name and version number (shown in the window title). |
| `rxvideo/__main__.py` | Starts the program: sets up the log file, runs `--doctor` if asked, otherwise opens the window (or brings an open one to the front) and checks for a JavaScript runtime in the background. Also lets you start it with `python -m rxvideo`. |

**Core: data, settings and messages**

| File | What it does |
|---|---|
| `config.py` | Settings you might want to change (default model, temperature, timeouts, chunk sizes, context choices), where the `app_data` folder is (and the fallback when it can't be written to), the log file, and loading the service presets from `assets/services.json`. |
| `models.py` | The data passed around the program: a `Video` (title, channel, transcript, translation, chapters...), an AI `Answer`, an `Endpoint` (service, server, key, model), and the requests for a summary or a question. |
| `errors.py` | Every kind of problem the program can run into, such as "no transcript", "key rejected" or "Claude Code isn't installed", each with the facts about what happened. |
| `messages.py` | Every error message you see, in one place, with its help text and the commands to copy. To change what a message says, change it here. |
| `compat.py` | Everything that depends on other programs' versions: the minimum Python and yt-dlp, yt-dlp's options, the JavaScript runtime and curl_cffi checks, Claude Code's command-line options, and how LM Studio and Ollama report their loaded models. It also holds the `--doctor` check. When an update to one of those programs breaks something, this is the first file to look at. |

**Getting the video**

| File | What it does |
|---|---|
| `links.py` | Recognizes YouTube and Rumble links, cleans off the tracking, playlist and start-time parts, and builds the timed links used for clickable times. |
| `captions.py` | Reads caption files (WebVTT and YouTube's JSON format), joins them into timestamped paragraphs, places the chapters, handles languages and times, and tidies the times in the AI's answers into the standard `m:ss` form. |
| `download.py` | Downloads the video's details and captions with yt-dlp: reads the page, picks the best caption track (creator captions first, avoiding AI dubs), falls back through other tracks and YouTube's translation, retries Rumble as different browsers, and fetches the thumbnail. |

**Talking to the AI**

| File | What it does |
|---|---|
| `ai_client.py` | Talks to OpenAI-compatible servers (Strata, LM Studio, Ollama, Gemini, Groq, OpenRouter, Custom): sends requests, streams the answer as it's written, hides "thinking" text, picks the model for `auto`, finds the model's context length, and waits and retries when a service says it's busy. |
| `claude_code.py` | Uses your Claude Pro/Max plan through the Claude Code command-line tool: finds it, checks you're signed in, runs it hidden in an empty folder with its tools off, reads its answer as it streams, and stops it cleanly. |
| `summarize.py` | Writes the summaries, translations and answers, with the formatting rules every summary follows. It splits long transcripts into parts that fit the model, summarizes each part and combines them, shrinks the parts if the model turns out to read less than expected, translates transcripts in other languages, picks the parts of the transcript that answer a question, and suggests the note name. |
| `stylebook.py` | The summary styles: the five built-in ones (Key Points, Short Summary, Detailed Notes, Key Moments, List from Title), the shared list-item layout they use, and your own. To change what a built-in style asks the AI for, change its instructions here. |

**Saving**

| File | What it does |
|---|---|
| `history.py` | Saves your settings and the Recent videos in the `app_data` folder, and keeps the last 30. |
| `export.py` | Writes the Markdown notes: folder and file names, YAML properties, the thumbnail, and the "note saved" sound. |
| `single_instance.py` | Keeps to one window per `app_data` folder: holds a lock while the program is open, and brings the open window to the front when the program is started again. |
| `pdf_export.py` | Saves the note as a PDF (**Also Save PDF**): turns its Markdown into simple HTML, lays it out with fpdf2 and the Open Sans font, adds a bookmark for every heading, and borrows a font from your computer for scripts Open Sans doesn't cover. |

**The window** (`rxvideo/gui/`)

| File | What it does |
|---|---|
| `app.py` | The main window. It lays out the parts, keeps track of the current video, starts jobs, and updates the window as their results come in. It also handles Recent, Copy, Export Markdown, the keyboard shortcuts and clearing the tabs for a new link. |
| `settings_panel.py` | The Settings section: service, server, API key, model, reasoning, context, output folder and text size. It remembers each service's own server, model and context. |
| `tabs.py` | The Summary, Transcript and Ask Video tabs: showing the summary as it's written, the transcript with Find, and the questions and answers. |
| `jobs.py` | Runs the slow work in the background (downloading, summarizing, translating, answering, testing the connection) so the window never freezes, and makes sure a stopped job's late results are ignored. |
| `reading.py` | What the three reading boxes share: their look, clickable times, the hand cursor and a comfortable line length. |
| `markdown_view.py` | Shows Markdown (headings, bold, bullets, code blocks and clickable times) in a text box, and turns the box back into Markdown for Copy and Export, including your edits. |
| `style_editor.py` | The **Edit Styles...** window for adding and changing your own summary styles. |
| `widgets.py` | Small window parts: tooltips, message boxes with clickable links and commands, the window icon, and the clipboard. |

## License

Rx Video Summarizer is released under the [MIT License](LICENSE): you may use, copy, change and share it, including commercially, as long as the copyright notice and license text stay with it.

## Acknowledgements

Built on [yt-dlp](https://github.com/yt-dlp/yt-dlp), [curl_cffi](https://github.com/lexiforest/curl_cffi), [Deno](https://deno.com), [Pillow](https://python-pillow.org) and [fpdf2](https://github.com/py-pdf/fpdf2) (LGPL-3.0 license); the window uses Python's Tkinter. PDFs use the [Open Sans](https://github.com/googlefonts/opensans) font (SIL Open Font License 1.1, in `rxvideo/assets/OFL.txt`). YouTube is a trademark of Google LLC and Rumble of Rumble Inc.; this project isn't affiliated with either.
