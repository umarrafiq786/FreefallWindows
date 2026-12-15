#!/usr/bin/env python3
"""
Freefall Windows v2 - voice/text screen agent for Windows.
Original implementation inspired by the Freefall concept
(https://github.com/walidboulanouar/freefall, MIT). No code copied.

Talk or type. The app watches the screen, asks your chosen model for
actions, and clicks/types/scrolls with a safety gate. Four modes:
dry-run (plan only), background (act, restore your cursor), drive
(act visibly), guide (point + explain, never act).
CLI: doctor | replay | bench | mcp | serve | run --text "..." | --selftest
"""
import base64
import hashlib
import io
import json
import os
import re
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import urllib.error
import uuid

APP_NAME = "Freefall Windows"
VERSION = "2.0"
CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".freefall-windows")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
LOG_DIR = os.path.join(CONFIG_DIR, "runs")
MODES = ("dry-run", "background", "drive", "guide")
PROVIDERS = ("demo", "openai", "anthropic", "gemini", "openrouter",
             "ollama", "lmstudio", "custom", "codex-cli")

DANGEROUS_WORDS = ["send", "delete", "pay", "payment", "password", "purchase",
                   "buy now", "checkout", "transfer", "uninstall", "format",
                   "erase", "wire", "otp", "verification code"]

SYSTEM_PROMPT = """You are a desktop control planner. You see a screenshot and a user command.
Reply with one JSON action object per line, no other text. Examples:
{"action":"click","x":500,"y":300}
{"action":"double_click","x":500,"y":300}
{"action":"type","text":"hello"}
{"action":"press","key":"enter"}
{"action":"hotkey","keys":["ctrl","t"]}
{"action":"scroll","amount":-5}
{"action":"drag","x1":100,"y1":100,"x2":400,"y2":400}
{"action":"wait","seconds":1}
{"action":"say","text":"short spoken update"}
{"action":"done","text":"goal complete"}
Coordinates are pixels in the screenshot. Keep plans short (max 8 actions).
Never type passwords. If unsure, reply {"action":"done","text":"unsure"}."""

DEFAULT_CONFIG = {"provider": "demo", "api_key": "", "model": "",
                  "base_url": "", "mode": "dry-run", "speak": True,
                  "watch": False, "exclude_title": "", "onboarded": False,
                  "decider": "local"}


# ---------------- config ----------------
def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    if cfg.get("dry_run") is not None and "mode" not in cfg:
        cfg["mode"] = "dry-run" if cfg["dry_run"] else "drive"
    if cfg.get("mode") not in MODES:
        cfg["mode"] = "dry-run"
    return cfg


def save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    safe = {k: cfg.get(k, v) for k, v in DEFAULT_CONFIG.items()}
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(safe, f, indent=2)


# ---------------- timing log / replay / bench ----------------
class RunLog:
    """JSONL timing log: observation/inference/dispatch/action stages."""

    def __init__(self, command=""):
        self.run_id = uuid.uuid4().hex[:8]
        self.t0 = time.time()
        self.events = []
        self.command = command

    def event(self, stage, detail=""):
        e = {"run": self.run_id, "stage": stage,
             "ms": round((time.time() - self.t0) * 1000, 1),
             "detail": str(detail)[:200]}
        self.events.append(e)
        return e

    def save(self):
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            path = os.path.join(LOG_DIR, f"run-{self.run_id}.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                f.write(json.dumps({"run": self.run_id, "command": self.command,
                                    "started": self.t0}) + "\n")
                for e in self.events:
                    f.write(json.dumps(e) + "\n")
            return path
        except Exception:
            return None


def replay_logs(folder=LOG_DIR):
    rows = []
    try:
        names = sorted(os.listdir(folder))
    except Exception:
        return rows
    for name in names:
        if not name.endswith(".jsonl"):
            continue
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                lines = [json.loads(x) for x in f if x.strip()]
            if lines:
                rows.append({"file": name, "command": lines[0].get("command", ""),
                             "events": len(lines) - 1,
                             "total_ms": lines[-1].get("ms", 0) if len(lines) > 1 else 0})
        except Exception:
            continue
    return rows


# ---------------- screenshot / watcher / exclude window ----------------
def _window_rect_by_title(title_part):
    """Windows only: rect of first visible window whose title contains text."""
    if sys.platform != "win32" or not title_part:
        return None
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        found = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _):
            if not user32.IsWindowVisible(hwnd):
                return True
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if title_part.lower() in buf.value.lower():
                r = wintypes.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                found.append((r.left, r.top, r.right, r.bottom))
                return False
            return True
        user32.EnumWindows(cb, 0)
        return found[0] if found else None
    except Exception:
        return None


def grab_image(exclude_title=""):
    """PIL image of all displays (Windows), excluded window masked black."""
    from PIL import ImageGrab, ImageDraw
    try:
        img = ImageGrab.grab(all_screens=True)
    except TypeError:
        img = ImageGrab.grab()
    rect = _window_rect_by_title(exclude_title)
    if rect:
        ImageDraw.Draw(img).rectangle(rect, fill=(0, 0, 0))
    return img


def take_screenshot_b64(exclude_title=""):
    try:
        img = grab_image(exclude_title)
        w, h = img.size
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode(), w, h
    except Exception:
        return None, 0, 0


def frame_hash(img):
    small = img.convert("L").resize((64, 36))
    return hashlib.md5(small.tobytes()).hexdigest(), small.tobytes()


def frame_changed(prev_bytes, new_bytes, threshold=6):
    if not prev_bytes or not new_bytes or len(prev_bytes) != len(new_bytes):
        return True
    diff = sum(abs(a - b) for a, b in zip(prev_bytes, new_bytes)) / len(new_bytes)
    return diff > threshold


class ScreenWatcher(threading.Thread):
    """Continuous capture: only reports frames that actually changed."""

    def __init__(self, on_change, interval=1.0, exclude_title=""):
        super().__init__(daemon=True)
        self.on_change, self.interval = on_change, interval
        self.exclude_title = exclude_title
        self.stop_flag = False
        self.frames = self.changed = 0

    def run(self):
        prev = None
        while not self.stop_flag:
            try:
                img = grab_image(self.exclude_title)
                _, raw = frame_hash(img)
                self.frames += 1
                if frame_changed(prev, raw):
                    self.changed += 1
                    prev = raw
                    self.on_change(img.size, self.changed)
            except Exception:
                pass
            time.sleep(self.interval)


# ---------------- instant commands (no model) ----------------
def instant_plan(command):
    c = command.strip().lower()
    table = [
        (r"scroll down", [{"action": "scroll", "amount": -5}]),
        (r"scroll up", [{"action": "scroll", "amount": 5}]),
        (r"zoom in", [{"action": "hotkey", "keys": ["ctrl", "+"]}]),
        (r"zoom out", [{"action": "hotkey", "keys": ["ctrl", "-"]}]),
        (r"next tab", [{"action": "hotkey", "keys": ["ctrl", "tab"]}]),
        (r"previous tab|prev tab", [{"action": "hotkey", "keys": ["ctrl", "shift", "tab"]}]),
        (r"new tab", [{"action": "hotkey", "keys": ["ctrl", "t"]}]),
        (r"close tab", [{"action": "hotkey", "keys": ["ctrl", "w"]}]),
        (r"click", [{"action": "click_current"}]),
        (r"press enter|hit enter", [{"action": "press", "key": "enter"}]),
        (r"press escape|press esc", [{"action": "press", "key": "esc"}]),
        (r"copy", [{"action": "hotkey", "keys": ["ctrl", "c"]}]),
        (r"paste", [{"action": "hotkey", "keys": ["ctrl", "v"]}]),
        (r"select all", [{"action": "hotkey", "keys": ["ctrl", "a"]}]),
        (r"save", [{"action": "hotkey", "keys": ["ctrl", "s"]}]),
        (r"undo", [{"action": "hotkey", "keys": ["ctrl", "z"]}]),
        (r"redo", [{"action": "hotkey", "keys": ["ctrl", "y"]}]),
        (r"show desktop", [{"action": "hotkey", "keys": ["win", "d"]}]),
        (r"task view", [{"action": "hotkey", "keys": ["win", "tab"]}]),
        (r"lock( the)? (pc|computer|screen)", [{"action": "hotkey", "keys": ["win", "l"]}]),
        (r"open notepad", [{"action": "launch", "app": "notepad"}]),
        (r"open calculator", [{"action": "launch", "app": "calc"}]),
        (r"open chrome", [{"action": "launch", "app": "chrome"}]),
        (r"open explorer|open file explorer", [{"action": "launch", "app": "explorer"}]),
    ]
    for pattern, plan in table:
        if re.fullmatch(pattern, c):
            return plan
    m = re.fullmatch(r"type (.+)", command.strip(), flags=re.I)
    if m:
        return [{"action": "type", "text": m.group(1)}]
    m = re.fullmatch(r"press (.+)", c)
    if m:
        return [{"action": "press", "key": m.group(1).strip()}]
    m = re.fullmatch(r"open (.+)", command.strip(), flags=re.I)
    if m:
        return [{"action": "launch", "app": m.group(1)}]
    return None


def demo_plan(command):
    plan = instant_plan(command)
    if plan:
        return plan
    return [{"action": "say", "text": "Demo mode: yeh plan asal model se ayega."},
            {"action": "wait", "seconds": 0.5},
            {"action": "click", "x": 640, "y": 360},
            {"action": "type", "text": command},
            {"action": "press", "key": "enter"},
            {"action": "done", "text": "demo complete"}]


# ---------------- decision / safety classifier ----------------
def classify(command, actions=None):
    """Fast local decision model: for-me? risky? done? (heuristic, offline)."""
    c = (command or "").strip().lower()
    blob = c + " " + json.dumps(actions or []).lower()
    risky = any(w in blob for w in DANGEROUS_WORDS)
    for_me = bool(c) and not c.startswith(("note:", "ignore"))
    done = any(a.get("action") == "done" for a in (actions or []))
    return {"for_me": for_me, "risky": risky, "done": done,
            "needs_confirm": risky}


def is_dangerous(command, actions):
    return classify(command, actions)["risky"]


# ---------------- model providers ----------------
def provider_endpoint(provider, base_url=""):
    table = {
        "openai": "https://api.openai.com/v1",
        "openrouter": "https://openrouter.ai/api/v1",
        "lmstudio": "http://localhost:1234/v1",
        "custom": (base_url or "http://localhost:1234/v1").rstrip("/"),
    }
    return table.get(provider, "")


def default_model(provider):
    return {"openai": "gpt-4o-mini", "anthropic": "claude-sonnet-4-5",
            "gemini": "gemini-2.0-flash", "openrouter": "openai/gpt-4o-mini",
            "ollama": "llava", "lmstudio": "local-model",
            "custom": "local-model"}.get(provider, "")


def _post_json(url, payload, headers, timeout=90):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def _openai_payload(model, command, shot_b64, w, h, stream=False):
    content = [{"type": "text", "text": f"Screen is {w}x{h}. Command: {command}"}]
    if shot_b64:
        content.append({"type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{shot_b64}"}})
    return {"model": model, "stream": stream, "messages": [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": content}]}


def ask_model(provider, api_key, model, command, shot_b64, width, height,
              base_url=""):
    model = model or default_model(provider)
    user_text = f"Screen is {width}x{height}. Command: {command}"
    if provider in ("openai", "openrouter", "lmstudio", "custom"):
        url = provider_endpoint(provider, base_url) + "/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        data = _post_json(url, _openai_payload(model, command, shot_b64, width, height),
                          headers)
        return data["choices"][0]["message"]["content"]
    if provider == "anthropic":
        content = [{"type": "text", "text": user_text}]
        if shot_b64:
            content.insert(0, {"type": "image", "source": {
                "type": "base64", "media_type": "image/png", "data": shot_b64}})
        data = _post_json("https://api.anthropic.com/v1/messages",
                          {"model": model, "max_tokens": 1024,
                           "system": SYSTEM_PROMPT,
                           "messages": [{"role": "user", "content": content}]},
                          {"x-api-key": api_key, "anthropic-version": "2023-06-01"})
        return "".join(b.get("text", "") for b in data.get("content", []))
    if provider == "gemini":
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{model}:generateContent?key={api_key}")
        parts = [{"text": SYSTEM_PROMPT + "\n" + user_text}]
        if shot_b64:
            parts.append({"inline_data": {"mime_type": "image/png", "data": shot_b64}})
        data = _post_json(url, {"contents": [{"parts": parts}]}, {})
        return data["candidates"][0]["content"]["parts"][0]["text"]
    if provider == "ollama":
        payload = {"model": model, "stream": False,
                   "prompt": SYSTEM_PROMPT + "\n" + user_text}
        if shot_b64:
            payload["images"] = [shot_b64]
        data = _post_json("http://localhost:11434/api/generate", payload, {})
        return data.get("response", "")
    if provider == "codex-cli":
        # Uses the user's already signed-in Muse; text only (no image
        # upload), screenshot saved locally and path given in the prompt.
        shot_note = ""
        if shot_b64:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            p = os.path.join(CONFIG_DIR, "last-screen.png")
            with open(p, "wb") as f:
                f.write(base64.b64decode(shot_b64))
            shot_note = f" Screenshot file: {p}"
        exe = "codex.cmd" if sys.platform == "win32" else "codex"
        out = subprocess.run([exe, "exec", SYSTEM_PROMPT + "\n" + user_text + shot_note],
                             capture_output=True, text=True, timeout=180)
        if out.returncode != 0:
            raise RuntimeError("Muse failed: " + (out.stderr or out.stdout)[:300])
        return out.stdout
    raise ValueError(f"Unknown provider: {provider}")


def stream_model_lines(provider, api_key, model, command, shot_b64, w, h,
                       base_url=""):
    """Yield text lines as the model streams them (OpenAI-compatible SSE).
    Other providers fall back to one-shot, still yielded line by line."""
    model = model or default_model(provider)
    if provider in ("openai", "openrouter", "lmstudio", "custom"):
        url = provider_endpoint(provider, base_url) + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        req = urllib.request.Request(
            url, data=json.dumps(_openai_payload(model, command, shot_b64, w, h,
                                                 stream=True)).encode(),
            headers=headers)
        buf = ""
        with urllib.request.urlopen(req, timeout=120) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "ignore").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    delta = json.loads(data)["choices"][0]["delta"].get("content", "")
                except Exception:
                    continue
                buf += delta
                while "\n" in buf:
                    one, buf = buf.split("\n", 1)
                    if one.strip():
                        yield one
        if buf.strip():
            yield buf
    else:
        text = ask_model(provider, api_key, model, command, shot_b64, w, h, base_url)
        for line in text.splitlines():
            if line.strip():
                yield line


# ---------------- action parsing ----------------
VALID_ACTIONS = {"click", "double_click", "right_click", "click_current",
                 "type", "press", "hotkey", "scroll", "drag", "wait",
                 "launch", "say", "done"}


def parse_action_line(line):
    line = re.sub(r"```(?:json)?", "", line or "").strip().rstrip(",")
    if not line.startswith("{"):
        return None
    try:
        item = json.loads(line)
    except Exception:
        return None
    return item if isinstance(item, dict) and item.get("action") in VALID_ACTIONS else None


def parse_actions(text):
    if not text:
        return []
    actions = [a for a in (parse_action_line(x) for x in text.splitlines()) if a]
    if actions:
        return actions[:8]
    text2 = re.sub(r"```(?:json)?", "", text).strip()
    start, end = text2.find("["), text2.rfind("]")
    if start == -1 or end <= start:
        return []
    try:
        raw = json.loads(text2[start:end + 1])
    except Exception:
        return []
    return [i for i in raw if isinstance(i, dict)
            and i.get("action") in VALID_ACTIONS][:8]


def describe(action):
    a = action.get("action")
    if a in ("click", "double_click", "right_click"):
        return f"{a} at ({action.get('x')}, {action.get('y')})"
    if a == "click_current":
        return "click at current pointer"
    if a == "type":
        return f"type: {action.get('text', '')!r}"
    if a == "press":
        return f"press {action.get('key')}"
    if a == "hotkey":
        return "hotkey " + "+".join(action.get("keys", []))
    if a == "scroll":
        return f"scroll {action.get('amount')}"
    if a == "drag":
        return (f"drag ({action.get('x1')},{action.get('y1')}) -> "
                f"({action.get('x2')},{action.get('y2')})")
    if a == "wait":
        return f"wait {action.get('seconds')}s"
    if a == "launch":
        return f"open {action.get('app')}"
    if a in ("say", "done"):
        return f"{a}: {action.get('text', '')}"
    return str(action)


# ---------------- spoken replies (local TTS) ----------------
def speak(text, enabled=True):
    if not enabled or not text:
        return False
    def _say():
        try:
            import pyttsx3
            eng = pyttsx3.init()
            eng.say(text)
            eng.runAndWait()
            return
        except Exception:
            pass
        if sys.platform == "win32":
            try:
                safe = text.replace("'", "''")
                subprocess.run(["powershell", "-NoProfile", "-Command",
                                "Add-Type -AssemblyName System.Speech; "
                                "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                                f"$s.Speak('{safe}')"],
                               capture_output=True, timeout=30)
            except Exception:
                pass
    threading.Thread(target=_say, daemon=True).start()
    return True


# ---------------- executor: 4 modes, safety, pause, Esc x2 ----------------
class Executor:
    def __init__(self, log, companion=None, speak_enabled=True):
        self.log = log
        self.companion = companion          # callable(x, y, label) or None
        self.speak_enabled = speak_enabled
        self.stop_flag = False
        self.paused = False
        self._esc_times = []
        self._expected_pos = None

    def esc_pressed(self):
        now = time.time()
        self._esc_times = [t for t in self._esc_times if now - t < 1.0] + [now]
        if len(self._esc_times) >= 2:
            self.stop_flag = True
            self.log("Esc x2 — sab rok diya.")
            return True
        self.paused = not self.paused
        self.log("Pause." if self.paused else "Resume.")
        return False

    def _wait_if_paused(self):
        while self.paused and not self.stop_flag:
            time.sleep(0.2)

    def _user_moved_mouse(self, pg):
        """Touch pause: user grabbed the mouse away from where we left it."""
        if self._expected_pos is None:
            return False
        try:
            x, y = pg.position()
            ex, ey = self._expected_pos
            return abs(x - ex) + abs(y - ey) > 120
        except Exception:
            return False

    def run(self, actions, mode="dry-run", runlog=None):
        for a in actions:
            if self.stop_flag:
                break
            self.run_one(a, mode, runlog)

    def run_one(self, a, mode="dry-run", runlog=None):
        if self.stop_flag:
            return
        self._wait_if_paused()
        if a.get("action") == "say":
            self.log("🔊 " + str(a.get("text", "")))
            speak(str(a.get("text", "")), self.speak_enabled)
            return
        if a.get("action") == "done":
            self.log("✔ " + str(a.get("text", "done")))
            speak(str(a.get("text", "")), self.speak_enabled)
            return
        target = None
        if a.get("action") in ("click", "double_click", "right_click"):
            target = (a.get("x"), a.get("y"))
        elif a.get("action") == "drag":
            target = (a.get("x2"), a.get("y2"))
        if mode == "dry-run":
            self.log(f"[DRY-RUN] would {describe(a)}")
            if target and self.companion:
                self.companion(target[0], target[1], describe(a))
            return
        if mode == "guide":
            self.log(f"[GUIDE] {describe(a)} — khud karo, main ishara kar raha hoon.")
            if target and self.companion:
                self.companion(target[0], target[1], describe(a))
            speak(describe(a), self.speak_enabled)
            time.sleep(0.8)
            return
        # background / drive: actually act
        try:
            import pyautogui
        except ImportError:
            self.log("pyautogui not installed. Run: pip install pyautogui pillow")
            return
        pyautogui.FAILSAFE = True
        if self._user_moved_mouse(pyautogui):
            self.log("Tum ne mouse pakda — 3 second pause.")
            time.sleep(3)
            if self.stop_flag:
                return
        saved = None
        if mode == "background":
            try:
                saved = pyautogui.position()
            except Exception:
                pass
        if target and self.companion and mode == "drive":
            self.companion(target[0], target[1], describe(a))
            time.sleep(0.45)
        self.log(f"Doing: {describe(a)}")
        t0 = time.time()
        try:
            self._do(pyautogui, a)
        except Exception as e:
            self.log(f"Action failed: {e}")
            return
        if runlog:
            runlog.event("action", f"{describe(a)} {round((time.time()-t0)*1000)}ms")
        try:
            self._expected_pos = pyautogui.position()
        except Exception:
            pass
        if saved is not None:
            try:
                pyautogui.moveTo(saved[0], saved[1])
                self._expected_pos = saved
            except Exception:
                pass
        time.sleep(0.3)

    def _do(self, pg, a):
        act = a["action"]
        if act == "click":
            pg.click(a["x"], a["y"])
        elif act == "double_click":
            pg.doubleClick(a["x"], a["y"])
        elif act == "right_click":
            pg.rightClick(a["x"], a["y"])
        elif act == "click_current":
            pg.click()
        elif act == "type":
            pg.typewrite(str(a.get("text", "")), interval=0.02)
        elif act == "press":
            pg.press(a["key"])
        elif act == "hotkey":
            pg.hotkey(*a["keys"])
        elif act == "scroll":
            pg.scroll(int(a.get("amount", -5)) * 120)
        elif act == "drag":
            pg.moveTo(a["x1"], a["y1"])
            pg.dragTo(a["x2"], a["y2"], duration=0.6)
        elif act == "wait":
            time.sleep(float(a.get("seconds", 1)))
        elif act == "launch":
            app = str(a.get("app", ""))
            if sys.platform == "win32":
                subprocess.Popen(["cmd", "/c", "start", "", app], shell=False)
            else:
                subprocess.Popen([app])


# ---------------- doctor / bench ----------------
def doctor():
    import importlib.util
    cfg = load_config()
    checks = {}
    checks["python"] = sys.version.split()[0]
    checks["platform"] = sys.platform
    for pkg in ("pyautogui", "PIL", "speech_recognition", "keyboard",
                "pystray", "pyttsx3"):
        checks[pkg] = bool(importlib.util.find_spec(pkg))
    shot, w, h = take_screenshot_b64()
    checks["screenshot"] = f"{w}x{h}" if shot else "FAILED"
    checks["provider"] = cfg["provider"]
    checks["api_key_set"] = bool(cfg.get("api_key"))  # value never shown
    checks["mode"] = cfg["mode"]
    checks["codex_cli"] = bool(_which("codex"))
    checks["ollama_local"] = _port_open(11434)
    checks["lmstudio_local"] = _port_open(1234)
    return checks


def _which(name):
    for p in os.environ.get("PATH", "").split(os.pathsep):
        for ext in ("", ".exe", ".cmd", ".bat"):
            if os.path.isfile(os.path.join(p, name + ext)):
                return os.path.join(p, name + ext)
    return None


def _port_open(port, host="127.0.0.1"):
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except Exception:
        return False


def bench():
    out = {}
    t0 = time.time()
    shot, w, h = take_screenshot_b64()
    out["capture_ms"] = round((time.time() - t0) * 1000, 1)
    out["screen"] = f"{w}x{h}"
    out["instant_ms"] = None
    t0 = time.time()
    for _ in range(1000):
        instant_plan("scroll down")
    out["instant_ms"] = round((time.time() - t0) * 1000 / 1000, 3)
    cfg = load_config()
    if cfg["provider"] not in ("demo",) and (cfg.get("api_key") or
                                             cfg["provider"] in ("ollama", "lmstudio")):
        t0 = time.time()
        try:
            ask_model(cfg["provider"], cfg.get("api_key", ""), cfg.get("model", ""),
                      "reply done", shot, w, h, cfg.get("base_url", ""))
            out["provider_ms"] = round((time.time() - t0) * 1000, 1)
        except Exception as e:
            out["provider_error"] = str(e)[:200]
    return out


# ---------------- agent loop (streaming + live mode) ----------------
def run_agent(command, cfg, log, executor, confirm=None, live_steps=1):
    """One command; live_steps>1 = live mode: re-observe until done/max."""
    runlog = RunLog(command)
    mode = cfg.get("mode", "dry-run")
    decision = classify(command)
    runlog.event("decision", json.dumps(decision))
    if not decision["for_me"]:
        log("Yeh command mere liye nahi lagti, skip.")
        return runlog
    for step in range(max(1, live_steps)):
        if executor.stop_flag:
            break
        plan = instant_plan(command) if step == 0 else None
        if plan is not None:
            log("(instant command — model nahi use hua)")
            _execute_plan(plan, command, mode, log, executor, confirm, runlog)
            break
        if cfg["provider"] == "demo":
            _execute_plan(demo_plan(command), command, mode, log, executor,
                          confirm, runlog)
            break
        if cfg["provider"] not in ("ollama", "lmstudio", "codex-cli", "custom") \
                and not cfg.get("api_key"):
            log("API key missing hai. Settings mein key lagao ya demo mode use karo.")
            break
        t0 = time.time()
        shot, w, h = take_screenshot_b64(cfg.get("exclude_title", ""))
        runlog.event("observation", f"{w}x{h} {round((time.time()-t0)*1000)}ms")
        log(f"Screenshot {w}x{h}, model se streaming plan...")
        goal = command if step == 0 else (
            f"Goal: {command}. Step {step + 1}: jo ho chuka hai us ke baad "
            "agla action do, ya done bolo.")
        actions, risky_checked = [], False
        try:
            for line in stream_model_lines(cfg["provider"], cfg.get("api_key", ""),
                                           cfg.get("model", ""), goal, shot, w, h,
                                           cfg.get("base_url", "")):
                a = parse_action_line(line)
                if not a:
                    continue
                actions.append(a)
                runlog.event("inference_line", describe(a))
                if mode in ("background", "drive") and not risky_checked:
                    risky_checked = True
                    if classify(command, [a])["risky"] and confirm and not confirm():
                        log("Safety gate: user ne cancel kar diya.")
                        executor.stop_flag = True
                        break
                # streaming execution: act as each line arrives
                executor.run_one(a, mode, runlog)
                if a.get("action") == "done":
                    break
                if len(actions) >= 8:
                    break
        except urllib.error.URLError as e:
            log(f"Model error: {e}")
            break
        except Exception as e:
            log(f"Model error: {e}")
            break
        if not actions:
            log("Model ne koi valid action nahi diya.")
            break
        if classify(command, actions)["done"] or live_steps == 1:
            break
        time.sleep(0.6)
    runlog.event("finished")
    path = runlog.save()
    if path:
        log(f"Timing log: {path}")
    return runlog


def _execute_plan(plan, command, mode, log, executor, confirm, runlog):
    log("Plan:")
    for a in plan:
        log("  - " + describe(a))
    if mode in ("background", "drive") and classify(command, plan)["risky"]:
        if confirm and not confirm():
            log("Safety gate: user ne cancel kar diya.")
            return
    executor.run(plan, mode, runlog)


# ---------------- voice: push-to-talk + partial segments ----------------
def listen_voice(log, on_partial=None, on_final=None):
    try:
        import speech_recognition as sr
    except ImportError:
        log("Voice ke liye: pip install SpeechRecognition pyaudio")
        return None
    r = sr.Recognizer()
    r.dynamic_energy_threshold = True
    try:
        with sr.Microphone() as src:
            log("Boliye... (Ctrl+Space chhodo to rukega / phrase par final)")
            # segment listening gives interim (partial) transcripts per phrase;
            # true word-by-word partials need an offline engine like Vosk.
            audio = r.listen(src, timeout=10, phrase_time_limit=15)
        text = r.recognize_google(audio)
        if on_partial:
            on_partial(text)
        if on_final:
            on_final(text)
        return text
    except Exception as e:
        log(f"Voice error: {e}")
        return None


# ---------------- MCP server (stdio JSON-RPC) ----------------
MCP_TOOLS = [
    {"name": "screen_info", "description": "Screenshot size and watcher state",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "instant_command", "description": "Run an instant command (dry-run default)",
     "inputSchema": {"type": "object", "properties": {
         "command": {"type": "string"}, "mode": {"type": "string"}},
         "required": ["command"]}},
    {"name": "plan_command", "description": "Get action plan for a command, no execution",
     "inputSchema": {"type": "object", "properties": {
         "command": {"type": "string"}}, "required": ["command"]}},
    {"name": "doctor", "description": "Environment checks",
     "inputSchema": {"type": "object", "properties": {}}},
]


def mcp_handle(req):
    method, rid = req.get("method"), req.get("id")
    params = req.get("params") or {}
    def result(x):
        return {"jsonrpc": "2.0", "id": rid, "result": x}
    if method == "initialize":
        return result({"protocolVersion": "2024-11-05",
                       "serverInfo": {"name": "freefall-windows", "version": VERSION},
                       "capabilities": {"tools": {}}})
    if method == "tools/list":
        return result({"tools": MCP_TOOLS})
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        logs = []
        if name == "doctor":
            out = doctor()
        elif name == "screen_info":
            shot, w, h = take_screenshot_b64()
            out = {"width": w, "height": h, "captured": bool(shot)}
        elif name == "plan_command":
            cmd = args.get("command", "")
            out = {"plan": instant_plan(cmd) or demo_plan(cmd),
                   "decision": classify(cmd)}
        elif name == "instant_command":
            cmd = args.get("command", "")
            mode = args.get("mode", "dry-run")
            if mode not in MODES:
                mode = "dry-run"
            ex = Executor(logs.append)
            plan = instant_plan(cmd)
            if plan is None:
                out = {"error": "not an instant command"}
            else:
                if mode in ("background", "drive") and classify(cmd, plan)["risky"]:
                    out = {"error": "risky command refused over MCP"}
                else:
                    ex.run(plan, mode)
                    out = {"plan": plan, "log": logs}
        else:
            return {"jsonrpc": "2.0", "id": rid,
                    "error": {"code": -32601, "message": f"unknown tool {name}"}}
        return result({"content": [{"type": "text", "text": json.dumps(out)}]})
    if method and method.startswith("notifications/"):
        return None
    return {"jsonrpc": "2.0", "id": rid,
            "error": {"code": -32601, "message": f"unknown method {method}"}}


def mcp_serve():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            resp = mcp_handle(json.loads(line))
        except Exception as e:
            resp = {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32700, "message": str(e)}}
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


# ---------------- brain WebSocket server (stdlib RFC6455) ----------------
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def ws_accept_key(key):
    return base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()


def ws_encode(text):
    data = text.encode()
    header = bytearray([0x81])
    if len(data) < 126:
        header.append(len(data))
    elif len(data) < 65536:
        header.append(126)
        header += struct.pack(">H", len(data))
    else:
        header.append(127)
        header += struct.pack(">Q", len(data))
    return bytes(header) + data


def ws_decode_frame(buf):
    """Return (text, consumed) or (None, 0) if incomplete. Client frames masked."""
    if len(buf) < 2:
        return None, 0
    opcode, b2 = buf[0] & 0x0F, buf[1]
    masked, length, pos = bool(b2 & 0x80), b2 & 0x7F, 2
    if length == 126:
        if len(buf) < pos + 2:
            return None, 0
        length = struct.unpack(">H", buf[pos:pos + 2])[0]
        pos += 2
    elif length == 127:
        if len(buf) < pos + 8:
            return None, 0
        length = struct.unpack(">Q", buf[pos:pos + 8])[0]
        pos += 8
    mask = None
    if masked:
        if len(buf) < pos + 4:
            return None, 0
        mask = buf[pos:pos + 4]
        pos += 4
    if len(buf) < pos + length:
        return None, 0
    payload = bytearray(buf[pos:pos + length])
    if mask:
        for i in range(len(payload)):
            payload[i] ^= mask[i % 4]
    if opcode == 8:
        return "", pos + length
    return payload.decode("utf-8", "ignore"), pos + length


def brain_handle_message(text):
    """Brain protocol: {"command": "...", "mode": "dry-run"} -> plan JSON."""
    try:
        req = json.loads(text)
    except Exception:
        return json.dumps({"error": "bad json"})
    cmd = req.get("command", "")
    cfg = load_config()
    mode = req.get("mode", cfg["mode"])
    if mode not in MODES:
        mode = "dry-run"
    logs = []
    ex = Executor(logs.append, speak_enabled=False)
    plan = instant_plan(cmd)
    if plan is None and cfg["provider"] == "demo":
        plan = demo_plan(cmd)
    if plan is not None:
        if mode in ("background", "drive") and classify(cmd, plan)["risky"]:
            return json.dumps({"error": "risky command needs local confirmation"})
        ex.run(plan, mode)
        return json.dumps({"plan": plan, "log": logs, "mode": mode})
    # model path through the same agent loop, dry/guide only over the wire
    run_agent(cmd, {**cfg, "mode": "dry-run"}, logs.append, ex)
    return json.dumps({"log": logs, "mode": "dry-run"})


def brain_serve(port=8765):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(5)
    print(f"Freefall brain ws://127.0.0.1:{port}/v1/session (Ctrl+C stop)")
    while True:
        conn, _ = srv.accept()
        threading.Thread(target=_brain_client, args=(conn,), daemon=True).start()


def _brain_client(conn):
    try:
        data = conn.recv(4096).decode("utf-8", "ignore")
        m = re.search(r"Sec-WebSocket-Key:\s*(\S+)", data)
        if not m:
            conn.close()
            return
        conn.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                      "Connection: Upgrade\r\nSec-WebSocket-Accept: "
                      f"{ws_accept_key(m.group(1))}\r\n\r\n").encode())
        buf = b""
        while True:
            chunk = conn.recv(65536)
            if not chunk:
                break
            buf += chunk
            while True:
                text, used = ws_decode_frame(buf)
                if used == 0:
                    break
                buf = buf[used:]
                if text == "":
                    conn.close()
                    return
                conn.sendall(ws_encode(brain_handle_message(text)))
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


# ---------------- companion overlay ----------------
class Companion:
    """Animated on-screen pointer that flies to the next target."""

    def __init__(self, root):
        import tkinter as tk
        self.root = root
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-transparentcolor", "magenta")
            bg = "magenta"
        except Exception:
            bg = "black"
        self.canvas = tk.Canvas(self.win, width=260, height=70, bg=bg,
                                highlightthickness=0)
        self.canvas.pack()
        self.win.withdraw()
        self._pos = (100, 100)

    def point(self, x, y, label=""):
        if x is None or y is None:
            return
        def animate():
            self.win.deiconify()
            sx, sy = self._pos
            steps = 18
            def frame(i=0):
                t = i / steps
                cx = int(sx + (x - sx) * t)
                cy = int(sy + (y - sy) * t)
                self.win.geometry(f"+{cx}+{cy}")
                self.canvas.delete("all")
                self.canvas.create_oval(2, 2, 26, 26, outline="#00e5ff", width=3)
                self.canvas.create_oval(10, 10, 18, 18, fill="#00e5ff")
                if label:
                    self.canvas.create_text(34, 14, anchor="w", text=label[:38],
                                            fill="#00e5ff", font=("Segoe UI", 10, "bold"))
                if i < steps:
                    self.root.after(16, frame, i + 1)
                else:
                    self._pos = (x, y)
                    self.root.after(1400, self.win.withdraw)
            frame()
        self.root.after(0, animate)


# ---------------- GUI ----------------
def main():
    import tkinter as tk
    from tkinter import ttk, messagebox, scrolledtext

    cfg = load_config()
    root = tk.Tk()
    root.title(f"{APP_NAME} v{VERSION}")
    root.geometry("700x640")
    root.minsize(560, 520)
    try:
        ttk.Style().theme_use("vista")
    except Exception:
        pass

    top = ttk.Frame(root, padding=10)
    top.pack(fill="x")
    ttk.Label(top, text="Freefall Windows", font=("Segoe UI", 16, "bold")).pack(anchor="w")
    ttk.Label(top, text="Bolo ya likho — Ctrl+Space push-to-talk, Esc x2 stop. "
                        "Dry-run default hai.").pack(anchor="w")

    settings = ttk.LabelFrame(root, text="Model", padding=8)
    settings.pack(fill="x", padx=10, pady=6)
    ttk.Label(settings, text="Provider:").grid(row=0, column=0, sticky="w")
    provider_var = tk.StringVar(value=cfg["provider"])
    ttk.Combobox(settings, textvariable=provider_var, state="readonly",
                 values=list(PROVIDERS), width=14).grid(row=0, column=1, padx=6, sticky="w")
    ttk.Label(settings, text="Model:").grid(row=0, column=2, sticky="w")
    model_var = tk.StringVar(value=cfg.get("model", ""))
    ttk.Entry(settings, textvariable=model_var, width=20).grid(row=0, column=3, padx=6)
    ttk.Label(settings, text="API key:").grid(row=1, column=0, sticky="w", pady=4)
    key_var = tk.StringVar(value=cfg.get("api_key", ""))
    ttk.Entry(settings, textvariable=key_var, show="*", width=30).grid(
        row=1, column=1, columnspan=2, padx=6, pady=4, sticky="w")
    ttk.Label(settings, text="Base URL (custom):").grid(row=1, column=3, sticky="w")
    base_var = tk.StringVar(value=cfg.get("base_url", ""))
    ttk.Entry(settings, textvariable=base_var, width=24).grid(row=2, column=3, padx=6)
    ttk.Label(settings, text="Exclude window title:").grid(row=2, column=0, sticky="w")
    exclude_var = tk.StringVar(value=cfg.get("exclude_title", ""))
    ttk.Entry(settings, textvariable=exclude_var, width=30).grid(
        row=2, column=1, columnspan=2, padx=6, sticky="w")

    mode_frame = ttk.LabelFrame(root, text="Mode", padding=8)
    mode_frame.pack(fill="x", padx=10, pady=4)
    mode_var = tk.StringVar(value=cfg["mode"])

    def on_mode():
        if mode_var.get() in ("background", "drive"):
            if not messagebox.askyesno("Live mode",
                                       "App asal mouse/keyboard chalaye gi.\n"
                                       "Esc x2 = stop. Continue?"):
                mode_var.set("dry-run")
    for m, label in (("dry-run", "Dry-run (plan only)"),
                     ("background", "Background (cursor wapas)"),
                     ("drive", "Drive (visible)"),
                     ("guide", "Guide (ishara, act nahi)")):
        ttk.Radiobutton(mode_frame, text=label, value=m, variable=mode_var,
                        command=on_mode).pack(side="left", padx=4)

    opts = ttk.Frame(root, padding=(10, 2))
    opts.pack(fill="x")
    speak_var = tk.BooleanVar(value=bool(cfg.get("speak", True)))
    watch_var = tk.BooleanVar(value=bool(cfg.get("watch", False)))
    live_var = tk.BooleanVar(value=False)
    ttk.Checkbutton(opts, text="Spoken replies", variable=speak_var).pack(side="left")
    ttk.Checkbutton(opts, text="Screen watcher", variable=watch_var).pack(side="left", padx=8)
    ttk.Checkbutton(opts, text="Live mode (multi-step)", variable=live_var).pack(side="left")
    ttk.Label(opts, text="Esc x2 = STOP").pack(side="right")

    log_box = scrolledtext.ScrolledText(root, height=13, state="disabled",
                                        font=("Consolas", 9))
    log_box.pack(fill="both", expand=True, padx=10, pady=6)

    def log(msg):
        def _w():
            log_box.configure(state="normal")
            log_box.insert("end", msg + "\n")
            log_box.see("end")
            log_box.configure(state="disabled")
        root.after(0, _w)

    companion = Companion(root)
    executor = Executor(log, companion=companion.point,
                        speak_enabled=bool(speak_var.get()))
    watcher = {"obj": None}

    def current_cfg():
        return {"provider": provider_var.get(), "api_key": key_var.get().strip(),
                "model": model_var.get().strip(), "base_url": base_var.get().strip(),
                "mode": mode_var.get(), "speak": bool(speak_var.get()),
                "watch": bool(watch_var.get()),
                "exclude_title": exclude_var.get().strip(),
                "onboarded": True, "decider": "local"}

    def toggle_watcher():
        if watch_var.get() and watcher["obj"] is None:
            w = ScreenWatcher(
                lambda size, n: log(f"[watcher] screen changed #{n} {size}"),
                interval=1.0, exclude_title=exclude_var.get().strip())
            w.start()
            watcher["obj"] = w
            log("Screen watcher ON (sirf changed frames report hongay).")
        elif not watch_var.get() and watcher["obj"] is not None:
            watcher["obj"].stop_flag = True
            watcher["obj"] = None
            log("Screen watcher OFF.")
    watch_var.trace_add("write", lambda *a: toggle_watcher())

    cmd_frame = ttk.Frame(root, padding=(10, 4))
    cmd_frame.pack(fill="x")
    cmd_var = tk.StringVar()
    cmd_entry = ttk.Entry(cmd_frame, textvariable=cmd_var, font=("Segoe UI", 11))
    cmd_entry.pack(side="left", fill="x", expand=True)
    cmd_entry.focus_set()

    def confirm_risky():
        ok, done = [], threading.Event()
        def ask():
            ok.append(messagebox.askyesno(
                "Safety check",
                "Yeh command send/delete/pay/password jaisi lagti hai.\n"
                "Phir bhi chalaoon?"))
            done.set()
        root.after(0, ask)
        done.wait(timeout=120)
        return bool(ok and ok[0])

    def run_command(text=None):
        command = (text or cmd_var.get()).strip()
        if not command:
            return
        cmd_var.set("")
        c = current_cfg()
        save_config(c)
        executor.stop_flag = False
        executor.paused = False
        executor.speak_enabled = bool(speak_var.get())
        log(f"\n> {command}  [{c['mode']}]")
        steps = 6 if live_var.get() else 1
        threading.Thread(target=lambda: (run_agent(command, c, log, executor,
                                                   confirm=confirm_risky,
                                                   live_steps=steps),
                                         log("Done.")), daemon=True).start()

    ttk.Button(cmd_frame, text="Run", command=run_command).pack(side="left", padx=6)
    cmd_entry.bind("<Return>", lambda e: run_command())

    def voice():
        threading.Thread(
            target=lambda: listen_voice(
                log,
                on_partial=lambda t: root.after(0, lambda: cmd_var.set(t)),
                on_final=lambda t: root.after(0, lambda: run_command(t))),
            daemon=True).start()
    ttk.Button(cmd_frame, text="🎤 Boliye", command=voice).pack(side="left")

    def doctor_gui():
        for k, v in doctor().items():
            log(f"doctor {k}: {v}")
    ttk.Button(cmd_frame, text="Doctor", command=lambda: threading.Thread(
        target=doctor_gui, daemon=True).start()).pack(side="left", padx=6)

    # global hotkeys: Ctrl+Space push-to-talk, Esc x2 stop
    root.bind("<Escape>", lambda e: executor.esc_pressed())
    try:
        import keyboard
        keyboard.add_hotkey("ctrl+space", lambda: root.after(0, voice))
        keyboard.add_hotkey("esc", lambda: executor.esc_pressed())
        log("Global hotkeys ON: Ctrl+Space boliye, Esc x2 stop.")
    except Exception:
        root.bind("<Control-space>", lambda e: voice())
        log("Global hotkey ke liye 'keyboard' package lagao; app-focus hotkey ON hai.")

    # system tray (optional)
    tray = {"icon": None}
    def start_tray():
        try:
            import pystray
            from PIL import Image, ImageDraw
            img = Image.new("RGB", (64, 64), (10, 20, 40))
            d = ImageDraw.Draw(img)
            d.ellipse([8, 8, 56, 56], outline=(0, 229, 255), width=5)
            d.ellipse([26, 26, 38, 38], fill=(0, 229, 255))
            menu = pystray.Menu(
                pystray.MenuItem("Show", lambda: root.after(0, root.deiconify)),
                pystray.MenuItem("Boliye (Ctrl+Space)", lambda: root.after(0, voice)),
                pystray.MenuItem("Stop (Esc x2)",
                                 lambda: setattr(executor, "stop_flag", True)),
                pystray.MenuItem("Quit", lambda: root.after(0, root.destroy)))
            icon = pystray.Icon("freefall", img, APP_NAME, menu)
            tray["icon"] = icon
            icon.run_detached()
            log("System tray icon ON.")
        except Exception:
            log("Tray ke liye 'pystray' package lagao (optional).")
    threading.Thread(target=start_tray, daemon=True).start()

    def on_close():
        root.withdraw()
        log("Tray/background mein chala gaya. Quit tray menu se.")
    root.protocol("WM_DELETE_WINDOW", on_close)

    # onboarding wizard (first run)
    if not cfg.get("onboarded"):
        def onboard():
            try:
                messagebox.showinfo(
                    "Welcome — Freefall Windows",
                    "1) Demo mode bina API key chalta hai.\n"
                    "2) Model ke liye provider + key lagao (key sirf isi PC par).\n"
                    "3) Dry-run default hai; Live modes confirmation mangte hain.\n"
                    "4) Ctrl+Space boliye, Esc x2 stop, mouse corner failsafe.\n"
                    "5) Admin apps par click ke liye app bhi Admin chalao.")
                if messagebox.askyesno("Dry-run test",
                                       "Demo dry-run test chalaoon? Kuch move nahi hoga."):
                    run_command("scroll down")
            except Exception:
                pass
            save_config(current_cfg())
        root.after(600, onboard)

    if watch_var.get():
        toggle_watcher()
    log("Ready. Misal: 'scroll down', 'open notepad', 'type Assalam o Alaikum', "
        "ya model ke sath koi bhi screen task.")
    root.mainloop()


# ---------------- CLI ----------------
def selftest():
    assert parse_actions('[{"action":"click","x":1,"y":2}]')[0]["x"] == 1
    assert parse_action_line('{"action":"click","x":3,"y":4}')["x"] == 3
    assert parse_actions('{"action":"say","text":"hi"}\n{"action":"done","text":"ok"}')
    assert parse_actions("no json") == []
    assert instant_plan("scroll down")[0]["action"] == "scroll"
    assert instant_plan("type hello")[0]["text"] == "hello"
    assert instant_plan("open notepad")[0]["action"] == "launch"
    assert classify("send the email")["risky"]
    assert classify("scroll down")["for_me"]
    assert provider_endpoint("lmstudio").endswith("1234/v1")
    assert provider_endpoint("custom", "http://x/v1/") == "http://x/v1"
    assert frame_changed(b"\x00" * 10, b"\xff" * 10)
    assert not frame_changed(b"\x10" * 10, b"\x11" * 10)
    # executor modes: dry + guide never need pyautogui
    logs = []
    ex = Executor(logs.append, speak_enabled=False)
    ex.run([{"action": "click", "x": 1, "y": 2}], "dry-run")
    ex.run([{"action": "click", "x": 1, "y": 2}], "guide")
    assert any("DRY-RUN" in x for x in logs) and any("GUIDE" in x for x in logs)
    assert ex.esc_pressed() is False and ex.esc_pressed() is True and ex.stop_flag
    # MCP
    r = mcp_handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert len(r["result"]["tools"]) == 4
    r = mcp_handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": "plan_command",
                               "arguments": {"command": "scroll down"}}})
    assert "scroll" in r["result"]["content"][0]["text"]
    # brain websocket frame roundtrip (masked client frame)
    payload = b'{"command":"scroll down","mode":"dry-run"}'
    mask = b"\x01\x02\x03\x04"
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    frame = bytes([0x81, 0x80 | len(payload)]) + mask + masked
    text, used = ws_decode_frame(frame)
    assert json.loads(text)["command"] == "scroll down" and used == len(frame)
    assert ws_encode("hi")[0] == 0x81
    assert "scroll" in brain_handle_message(text)
    d = doctor()
    assert "provider" in d and "api_key_set" in d
    # agent demo dry-run end to end
    logs2 = []
    ex2 = Executor(logs2.append, speak_enabled=False)
    run_agent("scroll down", {**DEFAULT_CONFIG}, logs2.append, ex2)
    assert any("DRY-RUN" in x for x in logs2)
    print("selftest OK")


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--selftest" in args:
        selftest()
    elif args and args[0] == "doctor":
        for k, v in doctor().items():
            print(f"{k}: {v}")
    elif args and args[0] == "replay":
        for row in replay_logs():
            print(row)
    elif args and args[0] == "bench":
        print(json.dumps(bench(), indent=2))
    elif args and args[0] == "mcp":
        mcp_serve()
    elif args and args[0] == "serve":
        port = 8765
        if "--port" in args:
            port = int(args[args.index("--port") + 1])
        brain_serve(port)
    elif args and args[0] == "run":
        cfg = load_config()
        text = ""
        if "--text" in args:
            text = args[args.index("--text") + 1]
        if "--mode" in args:
            cfg["mode"] = args[args.index("--mode") + 1]
        if "--live" in args and cfg["mode"] == "dry-run":
            cfg["mode"] = "drive"
        ex = Executor(print, speak_enabled=bool(cfg.get("speak", True)))
        run_agent(text, cfg, print, ex,
                  confirm=lambda: input("Risky command, continue? [y/N] ").lower() == "y",
                  live_steps=6 if "--live-mode" in args else 1)
    elif args and args[0] == "demo":
        cfg = {**load_config(), "provider": "demo", "mode": "dry-run"}
        ex = Executor(print, speak_enabled=False)
        run_agent("search for Jev in the browser", cfg, print, ex)
    else:
        main()
