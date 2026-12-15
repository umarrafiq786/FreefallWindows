# Freefall Windows

![Platform](https://img.shields.io/badge/platform-Windows-0078D6)
![Python](https://img.shields.io/badge/python-3.x-3776AB)
![Version](https://img.shields.io/badge/version-2.0-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Status](https://img.shields.io/badge/status-working%20prototype-orange)

**Talk, it clicks.** Freefall Windows is a voice and text screen agent for
Windows. Speak or type a command, the app captures your screen, asks your
chosen AI model for a short action plan, and then clicks, types, scrolls, and
drags for you — behind a safety gate, with a dry-run mode on by default.

> Inspired by the [Freefall](https://github.com/walidboulanouar/freefall)
> concept for macOS (MIT). This Windows version is an **original
> implementation** — no code was copied from that repository. Full credit for
> the concept goes to the original author.

**Developed by Umar Rafiq**

---

## Table of Contents

- [Overview](#overview)
- [Feature Table: macOS Freefall vs Freefall Windows](#feature-table-macos-freefall-vs-freefall-windows)
- [Requirements](#requirements)
- [Installation](#installation)
- [Run](#run)
- [Build the EXE](#build-the-exe)
- [Quick Start](#quick-start)
- [Modes](#modes)
- [Providers](#providers)
- [Voice and Hotkeys](#voice-and-hotkeys)
- [Instant Commands](#instant-commands)
- [CLI Commands](#cli-commands)
- [MCP Server](#mcp-server)
- [Brain WebSocket Server](#brain-websocket-server)
- [Safety](#safety)
- [Configuration](#configuration)
- [Troubleshooting](#troubleshooting)
- [Limitations](#limitations)
- [Roadmap](#roadmap)
- [License](#license)

---

## Overview

Freefall Windows runs as a single Python file
(`freefall_windows.py`, about 1,400 lines) with a Tkinter GUI, a system-tray
icon, and a command-line interface. The flow for a model command is:

1. You speak (push-to-talk) or type a command.
2. Instant commands (scroll, tabs, copy, open an app, …) run immediately with
   no model involved.
3. Otherwise the app takes a screenshot of all displays — optionally masking
   one window you want kept private — and sends it with your command to the
   provider you selected.
4. The model replies with one JSON action per line
   (`click`, `double_click`, `right_click`, `type`, `press`, `hotkey`,
   `scroll`, `drag`, `wait`, `launch`, `say`, `done`). Plans are capped at
   8 actions, and the system prompt forbids typing passwords.
5. Actions stream in line by line and execute as they arrive (true SSE
   streaming for OpenAI-compatible providers; line-by-line fallback for the
   rest), depending on the mode you picked.
6. Every run is written to a JSONL timing log you can replay and benchmark.

A demo mode works with no API key at all, so you can try the interface,
modes, and safety prompts before connecting any model.

## Feature Table: macOS Freefall vs Freefall Windows

| Feature | macOS Freefall | Freefall Windows v2 | Notes |
|---|---|---|---|
| Native app + tray/menu-bar | ✅ | ✅ | System-tray icon (`pystray`); closing the window sends it to the tray |
| Push-to-talk (hold Ctrl+Space) | ✅ | ✅ | Global hotkey via the `keyboard` package, plus a 🎤 button |
| On-screen companion pointer | ✅ | ✅ | Animated overlay flies to the target with a label |
| Four modes: Dry-run / Background / Drive / Guide | ✅ | ✅ | Background restores your cursor afterwards (see [Limitations](#limitations)) |
| Spoken replies (local TTS) | ✅ | ✅ | `pyttsx3` / Windows SAPI, no key needed |
| OpenAI | ✅ | ✅ | Streaming SSE |
| Anthropic Claude | ✅ | ✅ | Messages API with screenshot |
| Google Gemini | ✅ | ✅ | |
| OpenRouter | ✅ | ✅ | Streaming SSE |
| Ollama (local) | ✅ | ✅ | Vision model such as `llava` |
| LM Studio (local) | ✅ | ✅ | `http://localhost:1234/v1`, OpenAI-compatible |
| Custom OpenAI-compatible server | ✅ | ✅ | Base URL field (vLLM, etc.) |
| Codex CLI (ChatGPT plan, no key) | ✅ | ⚠️ Partial | `codex exec`, text only; screenshot saved to a file and its path put in the prompt — no image upload |
| Continuous screen capture, changed frames only | ✅ | ✅ | Screen watcher with frame-hash diff; only changed frames are reported |
| Multi-display | ✅ | ✅ | `ImageGrab(all_screens=True)` |
| Exclude an app from capture | ✅ | ⚠️ Partial | Window matched by title text; its region is masked black in the screenshot |
| Voice partial transcripts | ✅ | ⚠️ Partial | Phrase-level interim text; word-by-word partials need an offline engine such as Vosk, which is not included |
| Instant commands, no model | ✅ | ✅ | Scroll / tabs / zoom / copy / paste / open / type / press … |
| Commands stream line by line, act as they arrive | ✅ | ✅ | SSE for OpenAI-compatible providers; line-by-line fallback otherwise |
| Fast decision model (for-me / done / risky) | ✅ | ⚠️ Partial | Local offline heuristic classifier, not a separate fast model |
| Realtime / Live mode | ✅ preview | ⚠️ Partial | Live multi-step loop: observe → act → re-observe (max 6 steps). No OpenAI Realtime / Gemini Live audio streaming |
| Timing logs + replay + bench | ✅ | ✅ | JSONL run logs, `replay` and `bench` CLI commands |
| MCP server | ✅ | ✅ | `freefall_windows.py mcp`, stdio JSON-RPC, 4 tools |
| Brain server (WebSocket) | ✅ | ✅ | `serve` on `ws://127.0.0.1:8765/v1/session`, stdlib RFC 6455 implementation |
| Safety confirmation for send / delete / pay / password | ✅ | ✅ | Also OTP, transfer, checkout, and more (see [Safety](#safety)) |
| Esc twice to stop | ✅ | ✅ | Global; a single Esc pauses/resumes |
| Mouse/keyboard touch pause | ✅ | ⚠️ Partial | Detects you grabbing the mouse and pauses 3 s; keyboard-touch detection is not implemented |
| Onboarding + permissions walkthrough | ✅ | ✅ | First-run wizard with an optional demo dry-run test |
| Demo mode, no key | ✅ | ✅ | Default provider |
| Doctor check | ✅ | ✅ | GUI button + `doctor` CLI; reports whether a key is set, never its value |

## Requirements

- **Windows** (the GUI and automation are built for Windows; a few CLI
  commands also run elsewhere for testing).
- **Python 3.x** from [python.org](https://www.python.org/) — tick
  **"Add Python to PATH"** during setup.
- Python packages (installed for you by `run.bat` / `build_exe.bat`, or from
  `requirements.txt`):
  - `pyautogui` — mouse and keyboard automation
  - `pillow` — screenshots
  - `SpeechRecognition` + `pyaudio` — voice input (`pyaudio` is optional;
    without it everything except voice still works)
  - `keyboard` — global hotkeys
  - `pystray` — system-tray icon
  - `pyttsx3` — spoken replies
- For model commands: an API key for your provider, **or** a local model
  (Ollama / LM Studio / any OpenAI-compatible server), **or** a signed-in
  Muse. Demo mode and instant commands need none of these.
- Internet access for cloud providers and for voice recognition (Google
  speech service). Local providers work offline.

## Installation

1. Copy this folder to your Windows PC (or download it from the GitHub
   repository).
2. Install Python from [python.org](https://www.python.org/) with
   **"Add Python to PATH"** ticked.
3. Either double-click `run.bat` (installs packages and starts the app) or
   install the packages yourself:

   ```bat
   pip install -r requirements.txt
   ```

## Run

**Option A — no EXE (quickest):**

```bat
run.bat
```

`run.bat` installs the required packages and starts the GUI.

**Option B — from a terminal:**

```bat
python freefall_windows.py
```

**Option C — the built EXE:** run `dist\FreefallWindows.exe` after
[building it](#build-the-exe).

On first run an onboarding wizard explains the basics and offers a demo
dry-run test that moves nothing. Closing the window minimizes the app to the
system tray; use the tray menu to show it again, start voice input, stop, or
quit.

## Build the EXE

1. Copy this folder to a Windows PC with Python installed.
2. Double-click **`build_exe.bat`**.
3. When it finishes, the executable is at **`dist\FreefallWindows.exe`**.

The script installs the dependencies plus PyInstaller and builds a
single-file, windowed executable.

> **Note:** PyInstaller cannot cross-compile, so a Windows `.exe` must be
> built on Windows. The EXE is unsigned, so Windows SmartScreen / antivirus
> may warn on first run — choose **"More info → Run anyway"** if you trust
> your own build.

## Quick Start

1. Start the app. It opens in **demo mode** with **dry-run** on — nothing on
   your screen will move.
2. Type `scroll down` and press **Run** (or Enter). Instant commands like
   this never call a model; in dry-run the log shows
   `[DRY-RUN] would scroll -5` and the companion pointer shows the target.
3. Try `open notepad` or `type Assalam o Alaikum` in dry-run to see the plan.
4. To use a real model: pick a **provider**, paste your **API key** (stored
   only on this PC), optionally set a **model** name, and type a screen task
   such as `search for Jev in the browser`. Watch the plan stream into the
   log.
5. When you trust the plans, switch to **Drive** or **Background** mode. The
   app asks for confirmation first, and risky commands ask again.
6. Press **Esc twice** at any time to stop everything. One Esc pauses.

## Modes

| Mode | What happens |
|---|---|
| **Dry-run** (default) | Shows the plan in the log and points the companion overlay at targets. Nothing is clicked or typed. |
| **Guide** | Points at each target, describes the action in the log, and speaks it. Never acts — you do it yourself. |
| **Background** | Acts, then moves your cursor back to where it was. Note: the cursor still physically moves during the action (see [Limitations](#limitations)). |
| **Drive** | Acts visibly: the companion pointer flies to the target, then the click/type/scroll happens. |

Switching to Background or Drive asks for confirmation. **Live mode**
(checkbox in the GUI, `--live-mode` on the CLI) repeats the
observe → act → re-observe loop for up to 6 steps, taking a fresh screenshot
each step, until the model says `done`.

## Providers

Pick a provider in the GUI. Leave the model field empty to use the default.

| Provider value | Service | Default model | Key needed | Notes |
|---|---|---|---|---|
| `demo` | Built-in demo | — | No | Shows a sample plan; instant commands still work |
| `openai` | OpenAI | `gpt-4o-mini` | Yes | Streaming SSE |
| `anthropic` | Anthropic Claude | `claude-sonnet-4-5` | Yes | Messages API with screenshot |
| `gemini` | Google Gemini | `gemini-2.0-flash` | Yes | |
| `openrouter` | OpenRouter | `openai/gpt-4o-mini` | Yes | Streaming SSE |
| `ollama` | Ollama (local) | `llava` | No | `http://localhost:11434`; use a vision model |
| `lmstudio` | LM Studio (local) | `local-model` | No | `http://localhost:1234/v1` |
| `custom` | Any OpenAI-compatible server | `local-model` | Optional | Set the **Base URL** field (e.g. vLLM) |
| `codex-cli` | Muse | — | No (uses your signed-in CLI) | Text only; screenshot saved to `~/.freefall-windows/last-screen.png` and its path included in the prompt |

Screenshots are sent to the provider you choose (cloud providers receive the
image; local providers keep it on your machine). Use the
**Exclude window title** field to mask a sensitive window before capture.

## Voice and Hotkeys

| Shortcut | Action |
|---|---|
| **Ctrl+Space** | Push-to-talk: speak a command (global hotkey; also the 🎤 button) |
| **Esc** | Pause / resume the current run |
| **Esc twice** (within 1 second) | Stop everything |
| Mouse to the **top-left corner** | PyAutoGUI failsafe — aborts automation |

Voice uses `SpeechRecognition` with the Google speech service, so it needs a
microphone, `pyaudio`, and an internet connection. Listening times out after
10 s and caps a phrase at 15 s. Interim transcripts are phrase-level, not
word-by-word. Spoken replies use local text-to-speech (`pyttsx3` / Windows
SAPI) and can be turned off with the **Spoken replies** checkbox.

If the `keyboard` package is missing, hotkeys only work while the app window
has focus.

## Instant Commands

These run immediately with no model call. Matching is exact (case-insensitive)
after trimming spaces.

| Command | Action |
|---|---|
| `scroll down` / `scroll up` | Scroll |
| `zoom in` / `zoom out` | Ctrl + `+` / Ctrl + `-` |
| `next tab` | Ctrl+Tab |
| `previous tab` / `prev tab` | Ctrl+Shift+Tab |
| `new tab` | Ctrl+T |
| `close tab` | Ctrl+W |
| `click` | Click at the current pointer position |
| `press enter` / `hit enter` | Enter key |
| `press escape` / `press esc` | Esc key |
| `press <key>` | Any single key, e.g. `press f5` |
| `copy` / `paste` / `select all` | Ctrl+C / Ctrl+V / Ctrl+A |
| `save` / `undo` / `redo` | Ctrl+S / Ctrl+Z / Ctrl+Y |
| `show desktop` | Win+D |
| `task view` | Win+Tab |
| `lock pc` / `lock computer` / `lock screen` | Win+L |
| `open notepad` | Launch Notepad |
| `open calculator` | Launch Calculator |
| `open chrome` | Launch Chrome |
| `open explorer` / `open file explorer` | Launch File Explorer |
| `open <app>` | Launch any app by name |
| `type <text>` | Type the given text |

## CLI Commands

```bat
python freefall_windows.py                 :: start the GUI
python freefall_windows.py doctor          :: environment checks
python freefall_windows.py demo            :: demo dry-run, no key needed
python freefall_windows.py run --text "scroll down"
python freefall_windows.py run --text "open Chrome and search for Jev" --mode drive
python freefall_windows.py run --text "..." --live-mode
python freefall_windows.py replay          :: list past run logs
python freefall_windows.py bench           :: timing benchmark
python freefall_windows.py mcp             :: MCP server (stdio)
python freefall_windows.py serve --port 8765
python freefall_windows.py --selftest      :: built-in tests
```

- **`doctor`** — prints Python version, platform, which packages are
  installed, screenshot size, current provider/mode, whether an API key is
  set (never the value), and whether Muse / Ollama / LM Studio are
  reachable locally.
- **`demo`** — runs a sample command (`search for Jev in the browser`) in
  demo provider + dry-run.
- **`run --text "..."`** — runs one command with your saved configuration.
  `--mode` overrides the mode (`dry-run`, `background`, `drive`, `guide`).
  `--live-mode` enables the multi-step loop (max 6 steps). Risky commands
  prompt `Risky command, continue? [y/N]` in the terminal.
- **`replay`** — lists saved JSONL run logs with command, event count, and
  total time.
- **`bench`** — measures screenshot capture time and instant-command latency,
  and provider round-trip time if a provider is configured.
- **`mcp`** — starts the [MCP server](#mcp-server) on stdio.
- **`serve [--port 8765]`** — starts the
  [brain WebSocket server](#brain-websocket-server).
- **`--selftest`** — runs the built-in test suite (action parsing, instant
  commands, classifier, executor modes, MCP, WebSocket framing, doctor, and
  an end-to-end demo dry-run) and prints `selftest OK`.

## MCP Server

Freefall Windows can act as a Model Context Protocol server over stdio
JSON-RPC (protocol version `2024-11-05`):

```bat
python freefall_windows.py mcp
```

Example client configuration:

```json
{
  "mcpServers": {
    "freefall-windows": {
      "command": "python",
      "args": ["C:\\path\\to\\freefall_windows.py", "mcp"]
    }
  }
}
```

### MCP Tools

| Tool | Arguments | Description |
|---|---|---|
| `screen_info` | — | Screenshot width/height and whether capture succeeded |
| `plan_command` | `command` (required) | Returns the action plan and safety classification; executes nothing |
| `instant_command` | `command` (required), `mode` (optional, default `dry-run`) | Runs an instant command; risky commands in Background/Drive mode are refused over MCP |
| `doctor` | — | Environment checks (same as the `doctor` CLI) |

## Brain WebSocket Server

The brain server lets another program on the same machine send commands over
a WebSocket. It binds to **localhost only** (`127.0.0.1`):

```bat
python freefall_windows.py serve --port 8765
:: Freefall brain ws://127.0.0.1:8765/v1/session (Ctrl+C stop)
```

### Protocol

Connect to `ws://127.0.0.1:8765/v1/session` and send one JSON text message
per command:

```json
{"command": "scroll down", "mode": "dry-run"}
```

- `command` (required) — an instant command, or any command if a model
  provider is configured.
- `mode` (optional) — `dry-run`, `background`, `drive`, or `guide`; defaults
  to your saved mode. Invalid values fall back to `dry-run`.

Responses are JSON text messages:

```json
{"plan": [{"action": "scroll", "amount": -5}], "log": ["[DRY-RUN] would scroll -5"], "mode": "dry-run"}
```

Safety rules on this interface:

- Risky instant commands in Background/Drive mode are refused with
  `{"error": "risky command needs local confirmation"}`.
- Model-planned commands always run in **dry-run** over the wire, whatever
  mode you request — a remote caller can never make the model click for real.
- Malformed JSON returns `{"error": "bad json"}`.

The WebSocket implementation is a small stdlib RFC 6455 server (no extra
dependencies). It is intended for local tools on the same PC; do not expose
the port to a network.

## Safety

- **Dry-run is the default.** Background and Drive modes ask for confirmation
  before they are enabled.
- **Risky-command gate.** If a command or plan contains words such as
  `send`, `delete`, `pay`, `payment`, `password`, `purchase`, `buy now`,
  `checkout`, `transfer`, `uninstall`, `format`, `erase`, `wire`, `otp`, or
  `verification code`, the app asks for separate confirmation before acting
  in Background/Drive mode. Over MCP and the brain server, risky commands
  are refused instead.
- **Esc twice stops everything**; a single Esc pauses. Moving the mouse to
  the top-left corner triggers the PyAutoGUI failsafe.
- **Touch pause.** If you grab the mouse during a run, the app pauses for
  3 seconds.
- **The model is told never to type passwords**, and plans are capped at
  8 actions.
- **Privacy masking.** The *Exclude window title* field blacks out a matching
  window in every screenshot before it is sent to a model.
- **API keys stay on your PC** in the local config file (see
  [Configuration](#configuration)); `doctor` reports only whether a key is
  set.
- Do not use this app for banking or password entry. Review dry-run plans
  before trusting a new model with Drive mode.

## Configuration

Settings are saved automatically to:

```
%USERPROFILE%\.freefall-windows\config.json
```

(`~/.freefall-windows/config.json`). Fields:

| Field | Meaning |
|---|---|
| `provider` | Selected provider (default `demo`) |
| `api_key` | Your API key, stored locally in plain text — protect this file |
| `model` | Model name override (empty = provider default) |
| `base_url` | Base URL for the `custom` provider |
| `mode` | `dry-run` (default), `background`, `drive`, or `guide` |
| `speak` | Spoken replies on/off (default on) |
| `watch` | Screen watcher on/off |
| `exclude_title` | Window-title text to mask in screenshots |
| `onboarded` | Whether the first-run wizard has been shown |
| `decider` | Decision classifier (`local`) |

Run timing logs are written as JSONL files under
`~/.freefall-windows/runs/`. The Muse provider also saves the latest
screenshot to `~/.freefall-windows/last-screen.png`.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Python nahi mila` / Python not found | Install Python from python.org and tick **"Add Python to PATH"**, then reopen the terminal |
| `pyautogui not installed` | Run `pip install pyautogui pillow`, or start via `run.bat` |
| Voice does nothing / errors | Install `SpeechRecognition` and `pyaudio`, check the microphone, and make sure you are online (Google speech service) |
| Global hotkeys don't work | Install the `keyboard` package; without it, hotkeys work only while the app has focus. Some systems need the app run as Administrator for global hotkeys |
| No tray icon | Install `pystray`; the app still works without it |
| No spoken replies | Install `pyttsx3`; on Windows the app falls back to SAPI via PowerShell |
| Clicks don't land in an admin app | Run Freefall Windows as Administrator too — Windows blocks input to elevated windows from non-elevated apps |
| SmartScreen / antivirus warning on the EXE | The EXE is unsigned. If you built it yourself, choose **"More info → Run anyway"** |
| `API key missing` in the log | Pick a provider and paste a key, use a local provider (Ollama/LM Studio), or stay in demo mode |
| Model gives no valid actions | Try a vision-capable model, a clearer command, or check the provider/model name; run `doctor` to verify setup |
| Ollama / LM Studio not detected | Start the local server first (Ollama on port 11434, LM Studio on 1234), then run `doctor` |
| Screenshot failed in `doctor` | Make sure `pillow` is installed and you are on a desktop session (not a locked screen) |

## Limitations

Honest limits of v2 — please read before relying on it:

- **Background mode is not true background control.** Unlike macOS, Windows
  clicks require moving the real cursor; the app moves it, acts, and puts it
  back. Anything under the cursor during that moment can be affected.
- **Live mode is a screenshot loop**, not a realtime audio/video stream
  (no OpenAI Realtime or Gemini Live). It is slower than the macOS preview.
- **Voice needs the internet** (Google speech service) and partial
  transcripts are phrase-level, not word-by-word. An offline engine such as
  Vosk is not included.
- **The decision classifier is a local heuristic** (keyword-based), not a
  separate fast model. It can miss risky phrasing or flag harmless commands.
- **Exclude-window masking is partial**: it matches the first visible window
  whose title contains your text and blacks out that rectangle. Overlapping
  or renamed windows may not be masked.
- **Touch pause covers the mouse only**; keyboard-touch detection is not
  implemented.
- **Muse is text-only** here: the screenshot is saved to a file and its
  path is included in the prompt; the image itself is not uploaded.
- **Model coordinates can be wrong.** Always review the dry-run plan first,
  especially with a new model.
- **API-key providers were not tested with live keys during development**;
  demo mode, instant commands, MCP, the brain server, doctor, and the
  selftest are verified. Your first real-provider run is the real test —
  start in dry-run.
- **The EXE is unsigned** and must be built on Windows (PyInstaller cannot
  cross-compile).
- Elevated (Admin) windows only accept input if this app also runs elevated.

## Roadmap

- Offline voice recognition with word-level partial transcripts (e.g. Vosk)
- True realtime Live mode (OpenAI Realtime / Gemini Live)
- A small fast decision model option alongside the local heuristic
- Keyboard-touch pause detection
- Signed EXE releases and an installer
- Per-app exclude list with multiple masked windows
- Richer MCP tools (screenshot return, mode control with local confirmation)

## License

MIT License. You are free to use, modify, and distribute this software with
attribution.

Concept credit: [Freefall](https://github.com/walidboulanouar/freefall) for
macOS (MIT) by its original author. Freefall Windows is an original Windows
implementation inspired by that concept; no code was copied from the original
repository.

---

**Developed by Umar Rafiq**
