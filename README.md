# Freefall Windows v2

Voice / text se Windows PC chalao — bolo ya likho, app screen dekhti hai,
model se actions leti hai, aur click / type / scroll khud karti hai.

Concept [Freefall](https://github.com/walidboulanouar/freefall) (MIT, macOS)
se liya gaya hai. Yeh Windows version **original code** hai, us repo ka code
copy nahi kiya gaya. Credit concept ke liye original author ko jata hai.

## Feature table: macOS Freefall vs Freefall Windows v2

| Feature | macOS | Windows v2 | Note |
|---|---|---|---|
| Native app + tray/menu-bar | ✅ | ✅ | System tray icon (`pystray`), close = tray mein |
| Push-to-talk hold Ctrl+Space | ✅ | ✅ | Global hotkey (`keyboard` package), 🎤 button bhi |
| On-screen companion pointer | ✅ | ✅ | Animated overlay target tak urta hai, label ke sath |
| 4 modes Dry-run/Background/Drive/Guide | ✅ | ✅ | Background = act + cursor wapas (neeche limitation) |
| Spoken replies local TTS | ✅ | ✅ | `pyttsx3` / Windows SAPI, bina key |
| Any model: OpenAI | ✅ | ✅ | Streaming SSE |
| Anthropic Claude | ✅ | ✅ | Messages API + screenshot |
| Google Gemini | ✅ | ✅ | |
| OpenRouter | ✅ | ✅ | Streaming SSE |
| Ollama local | ✅ | ✅ | Vision model (llava) |
| LM Studio local | ✅ | ✅ | localhost:1234 OpenAI-compatible |
| Custom OpenAI-compatible server | ✅ | ✅ | Base URL field (vLLM waghera) |
| Codex CLI (ChatGPT plan, no key) | ✅ | ⚠️ Partial | `codex exec` text; screenshot file path prompt mein, image upload nahi |
| Continuous screen, changed frames only | ✅ | ✅ | Screen watcher, hash diff, sirf changed frame report |
| Multi-display | ✅ | ✅ | `ImageGrab(all_screens=True)` |
| Exclude app from capture | ✅ | ⚠️ Partial | Window title se region black mask (Win32 rect) |
| Voice partial transcripts | ✅ | ⚠️ Partial | Phrase segments interim text; word-by-word ke liye offline engine (Vosk) chahiye, included nahi |
| Instant commands, no model | ✅ | ✅ | scroll/tab/zoom/copy/paste/open/type/press... |
| Commands stream line-by-line, act as they arrive | ✅ | ✅ | OpenAI-compatible SSE; baaki providers line-by-line fallback |
| Fast decision model (for-me/done/risky) | ✅ | ⚠️ Partial | Local heuristic classifier, alag paid decision model nahi |
| Realtime / Live mode | ✅ preview | ⚠️ Partial | Live multi-step loop: observe → act → re-observe (max 6 steps). OpenAI Realtime / Gemini Live audio streaming nahi hai |
| Timing logs + replay + bench | ✅ | ✅ | JSONL runs, `replay` aur `bench` CLI |
| MCP server | ✅ | ✅ | `freefall_windows.py mcp` stdio JSON-RPC, 4 tools |
| Brain server WebSocket | ✅ | ✅ | `serve` ws://127.0.0.1:8765/v1/session, stdlib RFC6455 |
| Safety confirm send/delete/pay/password | ✅ | ✅ | + OTP/transfer/checkout bhi |
| Esc twice stop | ✅ | ✅ | Global; ek Esc = pause/resume |
| Mouse/keyboard touch pause | ✅ | ⚠️ Partial | User mouse grab detect → 3s pause; keyboard touch detection nahi |
| Onboarding + permissions walkthrough | ✅ | ✅ | First-run wizard + demo dry-run test |
| Demo mode, no key | ✅ | ✅ | |
| Doctor check | ✅ | ✅ | GUI button + `doctor` CLI, keys ke naam sirf, value kabhi nahi |

## Chalana kaise hai

**Option A — EXE banao (recommended):**
1. Is folder ko Windows PC par copy karo.
2. Python install karo (python.org, "Add Python to PATH" tick karo).
3. `build_exe.bat` double-click karo.
4. `dist\FreefallWindows.exe` ready ho jayegi.

> Note: PyInstaller cross-compile nahi karta, is liye Windows EXE Windows
> par hi banti hai.

**Option B — bina EXE:** `run.bat` double-click karo.

**CLI:**
```
python freefall_windows.py doctor
python freefall_windows.py demo
python freefall_windows.py run --text "scroll down"
python freefall_windows.py run --text "Chrome kholo" --mode drive
python freefall_windows.py replay
python freefall_windows.py bench
python freefall_windows.py mcp
python freefall_windows.py serve --port 8765
python freefall_windows.py --selftest
```

## Istemal

1. **Demo mode** (default): API key nahi chahiye.
2. **Model mode:** Provider chuno — OpenAI, Anthropic, Gemini, OpenRouter,
   Ollama, LM Studio, Custom (base URL), ya Muse. API key sirf isi PC
   par `~/.freefall-windows/config.json` mein save hoti hai.
3. **Modes:** Dry-run sirf plan; Guide ishara + bolta hai, act nahi karta;
   Background act karke cursor wapas lata hai; Drive visible act karta hai.
4. **Live mode** checkbox: multi-step loop, har step par nayi screenshot.
5. **Screen watcher:** changed frames log hotay hain.
6. **Exclude window:** title ka hissa likho, woh window screenshot mein
   black mask ho jayegi (masalan banking app).

## Safety

- Dry-run default ON; Background/Drive ke liye confirmation lazmi.
- Send/delete/pay/password/OTP jaisi command par alag confirmation.
- **Esc x2 = stop**, ek Esc = pause. Mouse top-left corner = failsafe.
- MCP/brain par risky command refuse hoti hai; brain model path dry-run only.
- Banking/password kaam is se mat karwao.

## Limits (wazeh baat)

- Background mode macOS jaisa true background nahi: Windows par click ke liye
  cursor asal mein move hota hai, phir purani jagah wapas aa jata hai.
- Live mode realtime audio/video stream nahi; screenshot loop hai, is liye
  macOS Live se slow hai.
- Voice Google speech service use karti hai (internet chahiye); partial
  transcript phrase-level hai, word-level nahi.
- Decision classifier local heuristic hai, alag fast model nahi.
- Model coordinates kabhi ghalat ho sakte hain — dry-run pehle.
- Admin mode wali apps par click ke liye Freefall bhi Admin chalao.
- EXE unsigned hai, antivirus pehli dafa warning de sakta hai:
  "More info → Run anyway".
- API-key providers yahan test nahi hue (key Umar ke PC par lagegi);
  demo/instant/MCP/brain/doctor/selftest verified hain.

## Files

- `freefall_windows.py` — poori app v2, ek file (~1400 lines)
- `build_exe.bat` — Windows par EXE banata hai
- `run.bat` — bina EXE chalata hai
- `requirements.txt` — pip packages
