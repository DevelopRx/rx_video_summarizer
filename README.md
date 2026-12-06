# Rx Video Summarizer

| Light                                                 | Dark                                                |
| ----------------------------------------------------- | --------------------------------------------------- |
| ![The window in light mode](_images/window-light.png) | ![The window in dark mode](_images/window-dark.png) |

**Rx Video Summarizer** is a desktop tool that summarizes a video from its link and saves the result as a structured Markdown note. It works with YouTube and Rumble. It's tested on Windows 11 and on Linux (Ubuntu 24.04, under WSL on Windows 11). It should also run on macOS, but hasn't been tested there yet.

It fetches the captions the site already provides, creator-authored when available and auto-generated otherwise, and summarizes that text with the AI you choose. No audio download, no speech-to-text step. You can use local models through Strata, Ollama and LM Studio; cloud services such as Gemini, Groq, and OpenRouter; Claude through Claude Code; or any OpenAI-compatible server.

Styles cover key points, short summaries, detailed notes, key moments, the list a title promises ("11 Ways to Peel a Banana"), and your own instructions. Long transcripts are split to fit your model's context, so nothing is silently dropped. Timestamps open the video at that moment, Ask video answers questions from the transcript, and export is one clean Markdown note — with the transcript, Q&A and YAML properties if you want them.

Full featured, with no account and no subscription, and no usage limits when you use a local model.

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Tested on Windows and Linux](https://img.shields.io/badge/tested-Windows%20%7C%20Linux-brightgreen)
![macOS: untested](https://img.shields.io/badge/macOS-untested-yellow)
![Version 0.55](https://img.shields.io/badge/version-0.55-green)
![License: MIT](https://img.shields.io/badge/license-MIT-blue)

---

## Features

- **YouTube and Rumble.** Paste a link from either site (other sites are refused with a message). The app uses the captions the site already has — creator captions when they exist, otherwise auto-generated — and handles AI-dubbed YouTube videos, so you get the spoken language, not a dub track.
- **Clean links.** **Paste** drops the tracking, playlist and start-time extras sites add, and a link to a different video clears the tabs for a fresh start.
- **Any AI you like.** Strata, LM Studio and Ollama on your PC; Gemini, Groq and OpenRouter in the cloud (all with free tiers); Claude through Claude Code with your Pro/Max plan; or any OpenAI-compatible server.
- **Live summaries.** The summary appears as it's written; **Stop** (Esc) ends it at any point, and **Regenerate** rewrites it from the same transcript.
- **Summary styles.** Five built-in styles plus your own, all sharing one layout (see [Summary styles](#summary-styles)).
- **Clickable timestamps.** Times like `12:34` in the summary, the transcript and the answers open the video at that moment, and become links in the exported note.
- **Ask video.** Questions answered from the transcript, with follow-ups that remember the earlier ones.
- **Transcript tab.** The full transcript in timestamped paragraphs, the creator's chapters as headings, and Find (Ctrl+F).
- **Any language.** Non-English videos are summarized in English; the transcript is translated by YouTube when it can, otherwise by the AI.
- **Long videos.** The app finds out how much text your model can read at once and splits long transcripts to fit, so nothing is silently cut off.
- **Recent videos.** The last 30 videos are kept between sessions — transcript, summaries, questions — and reopen with no new download and no AI.
- **Markdown notes and PDFs.** One click exports the note, optionally with YAML properties, the full transcript and your Q&A. **Also save PDF** adds a PDF with bookmarks, and **Copy** puts the same content on the clipboard. A short sound plays when a note is saved.
- **Easy to read.** Light, Dark or System appearance, Ctrl+plus/minus text zoom, larger buttons, and a short explanation when you hover over a control.
- **Menus and shortcuts.** Every command is in the menu bar (see [Menus](#menus)).
- **One window.** Starting the program while it's already open brings the open window to the front.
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
5. In **Settings**, pick a **Service** and click **Test connection** (see [Setting up each service](#setting-up-each-service)).
6. Paste a YouTube or Rumble link and click **Summarize**.

If something doesn't work, check your setup:

```
python rx_video_summarizer.py --doctor
```

It checks the program's files and service presets, the `app_data` folder, Python, Tkinter, yt-dlp, the JavaScript runtime, curl_cffi, Pillow, fpdf2 (by making a small test PDF with bookmarks) and Claude Code, marks each one OK, WARN or FAIL, and says what to fix. On Windows, `run_summarizer.bat --doctor` does the same.

### Requirements

| Package                                                      | Needed?                          | What it's for                                                |
| ------------------------------------------------------------ | -------------------------------- | ------------------------------------------------------------ |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) 2025.11.12 or newer | Required                         | Downloads the captions and video details. The app tells you if yours is too old. `[default]` adds the helper packages yt-dlp recommends for YouTube. |
| [Deno](https://deno.com) (or Node.js 22 or newer)            | Needed for YouTube               | YouTube makes yt-dlp solve a JavaScript check before it gives out captions. Without a JavaScript runtime, many videos come back with no captions. The app warns at startup if it can't find one. |
| [curl_cffi](https://github.com/lexiforest/curl_cffi)         | Needed for Rumble                | Rumble only lets in programs that connect like a web browser. The `curl-cffi` part of `requirements.txt` adds it. |
| [Pillow](https://python-pillow.org)                          | Thumbnail                        | Shows the thumbnail and saves it with the note               |
| [fpdf2](https://py-pdf.github.io/fpdf2/)                     | Also save PDF                    | Makes the PDF. Pure Python, so it installs the same way on every system. |
| Tkinter                                                      | Comes with Python                | Draws the window                                             |
| [PyInstaller](https://pyinstaller.org)                       | Only to build the `.exe`         | `build_exe.bat` installs it for you                          |
| [Claude Code](https://code.claude.com/docs/en/quickstart)    | Only for the Claude Code service | A separate program, not a Python package                     |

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
| **Claude Code** | Anthropic's cloud  | [Claude Code](https://code.claude.com/docs/en/quickstart) and a Claude Pro/Max plan | no API key; see below                                        |
| **Custom**      | anywhere           | an OpenAI-compatible server                                  | type its address in **Server**; see [Custom servers](#custom-servers) |

Picking a **Service** fills in its **Server** address for you. With **Model** on `auto`, the app uses the model the server has loaded — Strata, LM Studio and Ollama, and Custom servers that report one — or, for cloud services, the service's recommended model: `openai/gpt-oss-120b` on Groq, `openrouter/free` on OpenRouter, which picks a free model that can write summaries for each request. Either way it skips embedding, speech, safety and tool-call-only models, which can't write summaries. **Test connection** lists the models the server offers and says which one `auto` will use.

The presets (server addresses, default models, key variables) are in `rxvideo/assets/services.json`, which you can edit to change a default or add a service. If the file can't be read, the app starts with its built-in presets and says what's wrong.

API keys you paste are kept only while the app is open, never sent to another service, and never written to disk. To avoid pasting a key every time, set the environment variable shown in the table.

Most of the testing was done with Strata and with a Claude Pro/Max plan through Claude Code.

### Setting up each service

**Strata and Ollama (local).** Start Strata and load a model, or install Ollama and pull a model. Pick the service — the server address is filled in for you — and click **Test connection**. (Tested with [su_robin/gemma-4-E4B-it-Q4_K_M](https://ollama.com/su_robin/gemma-4-E4B-it-Q4_K_M) on Ollama.)

**LM Studio (local).** Open **Model Server → Local Server**, click **Load Model**, then copy the address next to **Reachable at:**. Pick **LM Studio**, paste the address into **Server** with `/v1` added (for example `http://localhost:1234/v1`), and click **Test connection**. Tested with `google/gemma-4-e4b`; for long videos, load the model with more than the 4,096-token default context.

**Gemini (free).** Get an API key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey), pick **Gemini**, paste the key into **API key**, and click **Test connection**. The default model is `gemini-3.8-flash`.

**Groq (free).** Create a key at [console.groq.com](https://console.groq.com), pick **Groq**, paste the key, and click **Test connection**. With `auto` the app uses `openai/gpt-oss-120b`.

**OpenRouter (free).** Create a key at [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys), pick **OpenRouter**, paste the key, and click **Test connection**. With `auto` (or `openrouter/free`), each request uses one of OpenRouter's free models that can write summaries. A few things to know:

- **The model can change from one summary to the next**, so quality may vary. For the same model every time, pick one ending in `:free` from the **Model** list; **Test connection** lists only the free ones.
- **Free models have daily limits.** If you reach one, try again later, or buy credits to raise it.
- **Some free models can't write summaries.** If you pick one, the app tells you; pick another or go back to `auto`.

**Claude Code (your Claude Pro/Max plan).** This service runs Anthropic's Claude Code command-line tool in the background, so summaries use your Claude plan instead of an API key.

1. Install Claude Code (version 2.1.169 or newer, the first with safe mode). In PowerShell:
   ```
   irm https://claude.ai/install.ps1 | iex
   ```
2. In a new PowerShell window, run `claude`, sign in with your Claude account (the subscription option), then type `/exit`.
3. Pick **Claude Code** as the **Service** and click **Test connection**.

A few things to know:

- **The Claude desktop app isn't enough.** Its Code tab can't be used by other programs, so install the command-line tool as well. If typing `claude` opens the desktop app, run `$HOME\.local\bin\claude.exe` for step 2; the summarizer finds the tool there by itself.
- **It shares your plan's limits**, counts and all.
- **It's walled off.** It runs hidden, in a new empty folder, with its tools switched off, so it never touches your files. Safe mode (`--safe-mode`) also leaves out your own CLAUDE.md, hooks, plugins and skills; an older Claude Code without it is refused — the app asks you to run `claude update`.
- **Model names** are plain names such as `sonnet`, `opus` or a full Claude model ID; anything else is refused with a message.
- **It bills your plan, not an API key.** Settings that would point Claude Code at an API key or another provider (`ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY`) are hidden from it; your own environment isn't changed.

**Custom servers.** **Custom** works with any server that speaks the OpenAI chat API (`/v1/chat/completions` and `/v1/models`): another program on your PC, a server on another computer, or a cloud service. Start the server and load a model, pick **Custom**, type the address into **Server** ending in `/v1`, paste an API key if the server needs one, and click **Test connection**.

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

- Choose your **service** (local or cloud), server, and API key, and press **Test connection** to confirm it works.
- Choose the **Model** and the **Output folder** for your notes. Tick **Also save PDF** if you want each note saved as a PDF too.
- Set **Appearance**, **Text size**, and, if needed, **Larger buttons and labels**.

Two advanced settings, best left alone:

| Setting       | When to change it                                            |
| ------------- | ------------------------------------------------------------ |
| **Reasoning** | `auto` (default, `low`) is good for most summaries and keeps small local reasoning models from thinking in circles without ever answering. Choose `medium` or `high` only if you want a reasoning model to think longer; a service that doesn't take the setting ignores it. |
| **Context**   | How many tokens the model can read at once. Leave on `auto` unless the status line says the value was *assumed*; then set it to what your model is loaded with. |

Then press **Hide settings**. The service and model stay visible next to the Summarize button, and your settings, styles, appearance, text size and the window's size and place are remembered for next time.

### 2. Summarize a video

1. Paste a YouTube or Rumble link into **Video link** (the **Paste** button, or Ctrl+Shift+V) and press **Summarize** (Ctrl+Enter). Press **Stop** or Esc to cancel. The app downloads the captions and writes the summary in the chosen style; the bar in the status bar shows how far it has got. A video in **Recent** uses its kept transcript instead of downloading again.
2. Read the result on the **Summary** tab. Click any underlined time, chapter heading, or the thumbnail to open the video at that point. Use **Find** (Ctrl+F) on the Transcript tab to search the text.
3. Ask questions on the **Ask video** tab (Ctrl+3). Press Enter to ask; follow-ups remember the earlier questions. **Clear questions** starts over.

Getting the summary you want:

- **Style** — pick any style; **Regenerate** (Ctrl+R) rewrites the summary from the same transcript. Styles with a ✓ already have a summary for this video — picking one shows it instantly, with no AI.
- **Edit styles...** — add your own styles: a name, instructions for the AI, and a file-name ending.
- **Recent** — reopens a video you summarized before, with its transcript, summaries, and questions. No download, no AI. **Clear Recent Videos...** deletes the kept copies.

### 3. Save the note

The **Note name** is suggested by the AI and used for the folder and file names — edit it before exporting if you like. The **Include** checkboxes choose what goes in the file: **Note properties (YAML)**, **Transcript**, and **Q&A**. Then:

- **Copy** puts the note on the clipboard (Ctrl+Shift+C).
- **Export Markdown** (Ctrl+S) saves the file to your output folder — and a PDF next to it if you ticked **Also save PDF** (see [PDF copies](#pdf-copies)).
- **Open folder** takes you straight to the exported files.

Hover over most controls for a short explanation. In error messages, click a link or command to copy it.

### Menus

Everything in this guide is also available from the menu bar: **File**, **Edit**, **View**, **Video** and **Help**. On macOS, use Cmd instead of Ctrl; **About**, **Settings** (Cmd+,) and **Quit** (Cmd+Q) are in the app menu. The **Help** menu also has **Read Me** (F1, opens this file), **Check Setup...** (the `--doctor` checks in a window) and **Open Log File**.

Other keys worth knowing:

- **Enter** in the link box summarizes; **Esc** stops. **Ctrl+L** jumps to the link box.
- **Ctrl+1/2/3** switch to the Summary, Transcript and Ask video tabs; **Ctrl+plus/minus** and **Ctrl+mouse wheel** change text size.
- **Enter** / **Shift+Enter** in the Find box move between matches.
- **Right-click** (or Ctrl-click on macOS) in any text box for Cut, Copy, Paste, Select All.
- In dialogs, **Enter** chooses the focused (safe) button and **Esc** cancels. Buttons say what they do (**Replace note**, **Delete 3 videos**), action first on Windows, last on macOS and Linux.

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

**Chapters:** when the video has the creator's chapters, every style except Detailed Notes shows them at the top, before the summary.

Every style, including your own, gets the transcript with its times and follows the rules above, because they're part of the instructions every summary gets. To get the same list layout in your own style, copy a built-in one with **Edit styles...** → **Copy** and change its instructions.

## Exported notes

Notes are saved in **Documents\Video Summaries** by default; change this with **Output folder**. Each video gets its own folder, and each style its own file:

```
Video Summaries/
└── Solar Panels Explained/
    ├── Solar Panels Explained - keypts.md
    ├── Solar Panels Explained - moments.md
    ├── Solar Panels Explained - list.md
    ├── Solar Panels Explained - list.pdf      (with Also save PDF ticked)
    └── _images/
        └── Solar Panels Explained.jpg
```

With **Note properties (YAML)** ticked, a note (and anything you copy) starts with:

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

The note body is exactly what the Summary tab shows, including any edits you make there: the title, date and link, then the thumbnail, then the summary, with timestamps as links. With **Transcript** ticked, the full transcript follows with chapter headings; with **Q&A** ticked, so do your questions and answers.

Captions and the AI's answers come from outside, so the note never lets them run or load anything:

- **HTML tags** are written as `&lt;img ...>`-style text, so Markdown apps show them instead of running them.
- **In code**, where `&lt;` would show as written, an invisible character goes right after the `<` instead. The code looks the same but can't start a tag; if you copy code out of a note, delete it there if it matters.
- **Pictures** the text points to become plain links (`\![...](...)`), so opening the note doesn't load anything from the web. The video's own thumbnail is shown as usual.

The exported thumbnail is shown at 33% the way [Typora](https://typora.io) does it, linked to the video; the image file itself is saved full size. **Copy** uses the full-size thumbnail from the web instead. A short sound plays about a second after the note is saved.

### PDF copies

With **Also save PDF** ticked (in Settings, next to **Output folder**), **Export Markdown** also saves the note as a PDF with the same name, next to it. The PDF has **bookmarks** for every heading, nested the way the note is, and the viewer opens with the contents panel showing. Times are clickable like in the note, and the thumbnail, transcript and Q&A are included if ticked — but never any other picture: only the note's own thumbnail is allowed, decided from its name alone, so a PDF can never pick up another file from your computer. The YAML properties are left out; they're only for Markdown apps. Links to web pages open; links to anything else show as text only.

The PDF uses the Open Sans font, which comes with the program. For other scripts — Chinese, Japanese, Korean, Hindi — it borrows a font your computer has (Microsoft YaHei, Yu Gothic, Malgun Gothic, Nirmala UI on Windows; Arial Unicode or PingFang on macOS; Noto on Linux). Right-to-left scripts such as Arabic and Hebrew show their letters, but not joined up or in the right order. Pages are A4 (`PAGE_FORMAT` in `rxvideo/pdf_export.py`).

If the PDF can't be saved (for example, because it's open in another program), the note is still saved and a message says why.

## Recent videos

The app keeps the last 30 videos you summarized — transcript (and its translation), thumbnail, note name, the latest summary in each style, and your questions — so you can come back to them after closing it. **Recent** shows the style you used last, with the other kept styles marked with a ✓; pick one to see it, with no download and no AI. Edits you make in the Summary tab aren't kept, so export or copy an edited summary before moving on.

They're stored in `app_data/recent_videos`; **Clear Recent Videos...** deletes them. Exported notes are not affected. The video on screen stays on screen, but it's kept again only if you do something new with it.

## Building a Windows .exe

Double-click `build_exe.bat` in the program's folder. It needs `rx_video_summarizer.py` and the `rxvideo` folder next to it, plus `RxVideoSummarizer.ico` for the icon. It installs or updates PyInstaller, yt-dlp (with curl-cffi, for Rumble), Pillow and fpdf2, then builds `Rx Video Summarizer.exe`, a single file that runs without Python, with the icon, service presets, sound and PDF font packed inside.

In `dist` you get:

|                                       | What it is                                                   |
| ------------------------------------- | ------------------------------------------------------------ |
| `Rx Video Summarizer\`                | The program's folder: the `.exe`, the `LICENSE`, this `README.md` (**Help > Read Me**, F1) and its `_images` |
| `RxVideoSummarizer 0.55 portable.zip` | That folder, zipped, to hand out                             |

**Using it:** unzip the zip anywhere you can write to, such as `D:\Apps` or a USB drive (not `C:\Program Files`), and run the `.exe` in the `Rx Video Summarizer` folder. The program creates its `app_data` folder next to itself (settings, styles, recent videos, log), so everything lives in that one folder: to move it, move the folder; to remove it, delete the folder. Exported notes aren't affected. Don't run it from inside the zip without unzipping: Windows would run it from a temporary folder and its settings would be lost. To update, unzip the new version over the old folder; `app_data` is kept.

Windows may show "Windows protected your PC" the first time, because the program isn't signed with a code-signing certificate. Click **More info**, then **Run anyway**.

yt-dlp is built into the `.exe`. YouTube changes often, so if caption downloads start failing, run `build_exe.bat` again to get the newest yt-dlp. Deno is not built in: install it on the PC as in the [Quick start](#quick-start). **Help > Check Setup...** runs the same checks as `--doctor`; from a command prompt in the program's folder, `"Rx Video Summarizer.exe" --doctor` prints them there.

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
| A warning at startup about a JavaScript runtime              | Install Deno (`winget install DenoLand.Deno`), then close and reopen PyCharm (or the window you start the app from) and the app. |
| "No transcript" for a video that has captions                | Usually no JavaScript runtime, or one installed while PyCharm or the app was already open. Install Deno and restart both. The message says when this is the likely cause. |
| "No transcript"                                              | The video has no captions: common for music videos, very new uploads and live streams. Captions that are part of the picture can't be read. If YouTube's player has a **CC** button, the video has real captions. |
| "YouTube sent them empty"                                    | Update yt-dlp with the command in the message, then restart the app. |
| Rumble: "turned the download away (HTTP 403)"                | Follow the message. Usually curl_cffi is missing from the Python the app runs with; the message shows the exact install command. For the `.exe`, rebuild with the current `build_exe.bat`. |
| HTTP 429 from YouTube                                        | YouTube is limiting your connection for a while. Wait a few minutes. |
| "...network protection (Cloudflare) turned the request away" | This isn't about your API key. Wait a few minutes and try again, and try without a VPN if you use one. |
| "...kept rejecting the request"                              | The message quotes the service's own reason. Usually it's the model: click **Test connection** and pick a model from the list, or set **Model** to `auto`. |
| "Choose a loaded model ID" or a wrong model                  | Click **Test connection** and pick a model from the list.    |
| The status line keeps saying the model *is thinking*, and no summary appears | The model is thinking in circles. Click **Stop**, set **Reasoning** to `low` (or `auto`), and try again. If it still happens, try **Regenerate** or another model. |
| Summaries of long videos are slow or split into many parts   | Load the model with a larger context in your AI server, and set **Context** to match. |
| The summary ends with "cut off"                              | The model reached its output limit. Try **Regenerate**, a shorter style, or a larger context. |
| The status line says the context was *assumed*               | Your AI server didn't report it. Set **Context** in Settings to what your model is loaded with. |
| Claude Code: "isn't installed" or "not signed in"            | Follow the steps in the message. Click the blue commands to copy them. |
| Claude Code: "The Claude desktop app is installed, but..."   | Install the Claude Code command-line tool as well (see above). |
| "That isn't a link to a YouTube or Rumble video"             | The program only reads YouTube and Rumble videos. Copy the video's link from the address bar or its Share button. Channel and playlist pages aren't single videos. |
| "Rx Video Summarizer is already open"                        | Look for the window on the taskbar. If it isn't there, it may still be closing: wait a few seconds and start the program again. |
| "PDF Not Saved"                                              | The note was saved. If the message says fpdf2 isn't installed, run the command it shows. If the PDF is open in a viewer, close it and export again. |
| "...is busy (HTTP 503). Trying again"                        | The service is overloaded for a moment. The app tries twice more on its own; if it still fails, wait a minute and click **Regenerate**. |
| The status line says `services.json` couldn't be read        | The app is using its built-in service presets. Fix the file (it must be valid JSON) or put back the original, then restart. |
| The status line says it couldn't write to `app_data`         | The program's folder is read-only (for example, `C:\Program Files`). Move it somewhere you can write to, such as Documents. Until then, its files are kept in the folder the message names. |
| Something else went wrong                                    | Look in the log file, `app_data/rx_video_summarizer.log`. It records errors with details the window doesn't show. |

## Privacy

The transcript, and your questions, are sent only to the AI service you pick. With Strata, LM Studio or Ollama, everything stays on your PC. Settings (never API keys), recent videos and a small log file are kept on your PC in the `app_data` folder next to the program; see below.

## Settings and the app_data folder

Rx Video Summarizer is portable: it keeps its own files in an `app_data` folder next to the program, created on first run. Copy or move the program's folder, and your settings and recent videos go with it. To start fresh, close the program and delete `app_data`.

```
app_data/
├── settings.json               Your settings and your own summary styles (never API keys)
├── recent_videos/              The last 30 videos: transcripts, summaries, questions, thumbnails
├── rx_video_summarizer.log     Errors and a few measurements, for troubleshooting
├── app.lock                    Held while the program is open (see below)
└── app.port                    How a second start finds the open window
```

- **Your own styles** are in `settings.json` under `"custom_styles"`. Close the program before editing the file by hand, or your changes will be overwritten when it closes.
- **A folder you can't write to:** if the program is somewhere it can't write, such as `C:\Program Files`, it keeps its files in your user folder instead (Windows: `%LOCALAPPDATA%\Rx Video Summarizer`; macOS: `~/Library/Application Support/Rx Video Summarizer`; Linux: `~/.config/rx-video-summarizer`) and says so. `--doctor` shows which folder is in use.
- **One window per `app_data` folder.** Two windows would each keep their own copy of the settings, and whichever saved last would undo the other's changes. Starting the program again while it's open brings the open window to the front instead, even if it was minimized; `app.lock` and `app.port` make this work, and the lock is let go even after a crash. Several copies of the program, each with its own `app_data`, can all be open at the same time.

## Program files

```
Rx Video Summarizer/
├── rx_video_summarizer.py      Start the program here
├── run_summarizer.bat          Starts it on Windows (double-click)
├── build_exe.bat               Builds the Windows .exe and its portable zip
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
    │   └── OFL.txt             The font's license (SIL Open Font License)
    └── gui/                    The window
        ├── __init__.py
        ├── app.py
        ├── tokens.py
        ├── theme.py
        ├── conventions.py
        ├── menus.py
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
| `compat.py`   | Everything that depends on other programs' versions: Python and yt-dlp minimums, the JavaScript runtime and curl_cffi checks, Claude Code's options, and how LM Studio and Ollama report their loaded models. It also holds the `--doctor` check. Look here first when an update breaks something. |

**Getting the video**

| File          | What it does                                                 |
| ------------- | ------------------------------------------------------------ |
| `links.py`    | Recognizes and cleans YouTube and Rumble links, and builds the timed links used for clickable times. |
| `captions.py` | Joins caption files into timestamped paragraphs, places the chapters, handles languages, and tidies times in the AI's answers into the standard form. |
| `download.py` | Downloads the video's details and captions with yt-dlp: picks the best caption track (creator first, avoiding AI dubs), falls back through YouTube's translation, retries Rumble as different browsers, and fetches the thumbnail. |

**Talking to the AI**

| File             | What it does                                                 |
| ---------------- | ------------------------------------------------------------ |
| `ai_client.py`   | Talks to OpenAI-compatible servers: streams answers, hides "thinking" text, picks the model for `auto`, finds the context length, and retries when a service is busy. |
| `claude_code.py` | Runs Claude Code hidden in an empty folder with its tools off, reads its answer as it streams, and stops it cleanly. |
| `summarize.py`   | Writes summaries, translations and answers; splits and combines long transcripts; picks the parts that answer a question; suggests the note name. |
| `stylebook.py`   | The five built-in styles, the shared list-item layout, and your own. Change what a built-in style asks the AI for here. |

**Saving**

| File                 | What it does                                                 |
| -------------------- | ------------------------------------------------------------ |
| `history.py`         | Saves your settings and the last 30 videos in `app_data`.    |
| `export.py`          | Writes the Markdown notes: names, YAML properties, the thumbnail, the "note saved" sound. |
| `mdtext.py`          | Makes outside text safe in a note: HTML tags as text, code defused with an invisible character, pictures turned into links. |
| `single_instance.py` | Holds the `app_data` lock and brings the open window to the front when the program is started again. |
| `pdf_export.py`      | Saves the note as a PDF with fpdf2 and Open Sans: a bookmark for every heading, borrowed fonts for other scripts. |

**The window** (`rxvideo/gui/`)

| File                | What it does                                                 |
| ------------------- | ------------------------------------------------------------ |
| `app.py`            | The main window: layout, current video, jobs, Recent, Copy, Export, shortcuts, light and dark mode. |
| `settings_panel.py` | The Settings card. Remembers each service's own server, model and context. |
| `tabs.py`           | The Summary, Transcript and Ask video tabs, including Find and what the tabs say while empty. |
| `jobs.py`           | Runs the slow work in the background so the window never freezes, and ignores a stopped job's late results. |
| `reading.py`        | What the three reading boxes share: look, clickable times, cursor, line length. |
| `tokens.py`         | The design tokens: spacing, sizes, type ramp, every colour, light and dark. Change a colour here and the whole window follows. |
| `theme.py`          | Applies the tokens: fonts, ttk styles and classic Tk colours; switches between light and dark while open. |
| `conventions.py`    | What differs by system: Ctrl or Cmd, menu shortcuts, dialog button order, dark mode detection, the dark title bar. |
| `menus.py`          | The menu bar, with every command and its shortcut.           |
| `markdown_view.py`  | Shows Markdown and turns the box back into Markdown for Copy and Export, including your edits. |
| `style_editor.py`   | The **Edit styles...** window.                               |
| `widgets.py`        | Small parts: tooltips, message boxes with clickable links, confirmation dialogs, scroll bars, the clipboard. |

## License

Rx Video Summarizer is released under the [MIT License](LICENSE): you may use, copy, change and share it, including commercially, as long as the copyright notice and license text stay with it.

## Acknowledgements

Built on [yt-dlp](https://github.com/yt-dlp/yt-dlp), [curl_cffi](https://github.com/lexiforest/curl_cffi), [Deno](https://deno.com), [Pillow](https://python-pillow.org) and [fpdf2](https://py-pdf.github.io/fpdf2/) (LGPL-3.0 license); the window uses Python's Tkinter. PDFs use the [Open Sans](https://github.com/googlefonts/opensans) font (SIL Open Font License 1.1, in `rxvideo/assets/OFL.txt`). YouTube is a trademark of Google LLC and Rumble of Rumble Inc.; this project isn't affiliated with either.