#!/usr/bin/env python3
"""
Freefall Windows - voice/text screen agent for Windows.
Original implementation inspired by the Freefall concept
(https://github.com/walidboulanouar/freefall, MIT). No code copied.

Talk or type a command. The app screenshots the screen, asks your chosen
model for a JSON action plan, then (in Live mode) executes click/type/
press/scroll/drag actions with pyautogui. Dry-run is ON by default.
"""
import base64
import io
import json
import os
import re
import sys
import threading
import time
import urllib.request
import urllib.error

APP_NAME = "Freefall Windows"
CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".freefall-windows")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")

DANGEROUS_WORDS = ["send", "delete", "pay", "payment", "password", "purchase",
                   "buy now", "checkout", "transfer", "uninstall", "format"]

SYSTEM_PROMPT = """You are a desktop control planner. You see a screenshot and a user command.
Reply with ONLY a JSON array of actions, no other text. Each action is an object:
{"action":"click","x":500,"y":300}
{"action":"double_click","x":500,"y":300}
{"action":"type","text":"hello"}
{"action":"press","key":"enter"}
{"action":"hotkey","keys":["ctrl","t"]}
{"action":"scroll","amount":-5}
{"action":"drag","x1":100,"y1":100,"x2":400,"y2":400}
{"action":"wait","seconds":1}
Coordinates are pixels in the screenshot. Keep plans short (max 8 actions).
Never type passwords. If unsure, return []."""


# ---------------- config ----------------
def load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"provider": "demo", "api_key": "", "model": "", "dry_run": True}


def save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


# ---------------- screenshot ----------------
def take_screenshot_b64():
    """Return (base64_png, width, height) or (None, 0, 0)."""
    try:
        from PIL import ImageGrab
        img = ImageGrab.grab()
        w, h = img.size
        # downscale for model cost, remember scale in caller if needed
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode(), w, h
    except Exception:
        return None, 0, 0


# ---------------- instant commands (no model) ----------------
def instant_plan(command):
    c = command.strip().lower()
    table = [
        (r"scroll down", [{"action": "scroll", "amount": -5}]),
        (r"scroll up", [{"action": "scroll", "amount": 5}]),
        (r"next tab", [{"action": "hotkey", "keys": ["ctrl", "tab"]}]),
        (r"previous tab|prev tab", [{"action": "hotkey", "keys": ["ctrl", "shift", "tab"]}]),
        (r"new tab", [{"action": "hotkey", "keys": ["ctrl", "t"]}]),
        (r"close tab", [{"action": "hotkey", "keys": ["ctrl", "w"]}]),
        (r"press enter|hit enter", [{"action": "press", "key": "enter"}]),
        (r"press escape|press esc", [{"action": "press", "key": "esc"}]),
        (r"copy", [{"action": "hotkey", "keys": ["ctrl", "c"]}]),
        (r"paste", [{"action": "hotkey", "keys": ["ctrl", "v"]}]),
        (r"select all", [{"action": "hotkey", "keys": ["ctrl", "a"]}]),
        (r"save", [{"action": "hotkey", "keys": ["ctrl", "s"]}]),
        (r"undo", [{"action": "hotkey", "keys": ["ctrl", "z"]}]),
        (r"show desktop", [{"action": "hotkey", "keys": ["win", "d"]}]),
        (r"open notepad", [{"action": "hotkey", "keys": ["win", "r"]},
                           {"action": "wait", "seconds": 0.6},
                           {"action": "type", "text": "notepad"},
                           {"action": "press", "key": "enter"}]),
        (r"open calculator", [{"action": "hotkey", "keys": ["win", "r"]},
                              {"action": "wait", "seconds": 0.6},
                              {"action": "type", "text": "calc"},
                              {"action": "press", "key": "enter"}]),
        (r"open chrome", [{"action": "hotkey", "keys": ["win", "r"]},
                          {"action": "wait", "seconds": 0.6},
                          {"action": "type", "text": "chrome"},
                          {"action": "press", "key": "enter"}]),
    ]
    for pattern, plan in table:
        if re.fullmatch(pattern, c):
            return plan
    m = re.fullmatch(r"type (.+)", command.strip(), flags=re.I)
    if m:
        return [{"action": "type", "text": m.group(1)}]
    m = re.fullmatch(r"open (.+)", command.strip(), flags=re.I)
    if m:
        return [{"action": "hotkey", "keys": ["win", "r"]},
                {"action": "wait", "seconds": 0.6},
                {"action": "type", "text": m.group(1)},
                {"action": "press", "key": "enter"}]
    return None


def demo_plan(command):
    """Offline demo planner: shows what a plan looks like without any API key."""
    plan = instant_plan(command)
    if plan:
        return plan
    return [
        {"action": "wait", "seconds": 0.5},
        {"action": "click", "x": 640, "y": 360},
        {"action": "type", "text": command},
        {"action": "press", "key": "enter"},
    ]


# ---------------- model providers ----------------
def _post_json(url, payload, headers):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode())


def ask_model(provider, api_key, model, command, shot_b64, width, height):
    user_text = f"Screen is {width}x{height}. Command: {command}"
    if provider in ("openai", "openrouter"):
        url = ("https://api.openai.com/v1/chat/completions" if provider == "openai"
               else "https://openrouter.ai/api/v1/chat/completions")
        model = model or ("gpt-4o-mini" if provider == "openai" else "openai/gpt-4o-mini")
        content = [{"type": "text", "text": user_text}]
        if shot_b64:
            content.append({"type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{shot_b64}"}})
        data = _post_json(url, {"model": model, "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": content}]},
            {"Authorization": f"Bearer {api_key}"})
        return data["choices"][0]["message"]["content"]
    if provider == "gemini":
        model = model or "gemini-2.0-flash"
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{model}:generateContent?key={api_key}")
        parts = [{"text": SYSTEM_PROMPT + "\n" + user_text}]
        if shot_b64:
            parts.append({"inline_data": {"mime_type": "image/png", "data": shot_b64}})
        data = _post_json(url, {"contents": [{"parts": parts}]}, {})
        return data["candidates"][0]["content"]["parts"][0]["text"]
    if provider == "ollama":
        model = model or "llava"
        payload = {"model": model, "stream": False,
                   "prompt": SYSTEM_PROMPT + "\n" + user_text}
        if shot_b64:
            payload["images"] = [shot_b64]
        data = _post_json("http://localhost:11434/api/generate", payload, {})
        return data.get("response", "")
    raise ValueError(f"Unknown provider: {provider}")


# ---------------- action parsing + safety ----------------
VALID_ACTIONS = {"click", "double_click", "right_click", "type", "press",
                 "hotkey", "scroll", "drag", "wait"}


def parse_actions(text):
    """Extract a JSON action array from model text. Returns list of dicts."""
    if not text:
        return []
    text = re.sub(r"```(?:json)?", "", text).strip()
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end == -1 or end <= start:
        return []
    try:
        raw = json.loads(text[start:end + 1])
    except Exception:
        return []
    actions = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and item.get("action") in VALID_ACTIONS:
            actions.append(item)
    return actions[:8]


def is_dangerous(command, actions):
    blob = (command + " " + json.dumps(actions)).lower()
    return any(w in blob for w in DANGEROUS_WORDS)


def describe(action):
    a = action.get("action")
    if a in ("click", "double_click", "right_click"):
        return f"{a} at ({action.get('x')}, {action.get('y')})"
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
    return str(action)


# ---------------- execution ----------------
class Executor:
    def __init__(self, log):
        self.log = log
        self.stop_flag = False

    def run(self, actions, dry_run):
        if dry_run:
            for a in actions:
                self.log(f"[DRY-RUN] would {describe(a)}")
            return
        try:
            import pyautogui
        except ImportError:
            self.log("pyautogui not installed. Run: pip install pyautogui pillow")
            return
        pyautogui.FAILSAFE = True  # slam mouse to top-left corner to abort
        for a in actions:
            if self.stop_flag:
                self.log("Stopped by user (Esc).")
                break
            self.log(f"Doing: {describe(a)}")
            try:
                self._do(pyautogui, a)
            except Exception as e:
                self.log(f"Action failed: {e}")
                break
            time.sleep(0.35)

    def _do(self, pg, a):
        act = a["action"]
        if act == "click":
            pg.click(a["x"], a["y"])
        elif act == "double_click":
            pg.doubleClick(a["x"], a["y"])
        elif act == "right_click":
            pg.rightClick(a["x"], a["y"])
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


# ---------------- GUI ----------------
def main():
    import tkinter as tk
    from tkinter import ttk, messagebox, scrolledtext

    cfg = load_config()
    root = tk.Tk()
    root.title(APP_NAME)
    root.geometry("640x560")
    root.minsize(520, 460)

    style = ttk.Style()
    try:
        style.theme_use("vista")
    except Exception:
        pass

    top = ttk.Frame(root, padding=10)
    top.pack(fill="x")
    ttk.Label(top, text="Freefall Windows", font=("Segoe UI", 16, "bold")).pack(anchor="w")
    ttk.Label(top, text="Type or speak a command. Dry-run is ON by default — "
                        "nothing moves until you switch to Live.").pack(anchor="w")

    settings = ttk.LabelFrame(root, text="Model", padding=8)
    settings.pack(fill="x", padx=10, pady=6)
    ttk.Label(settings, text="Provider:").grid(row=0, column=0, sticky="w")
    provider_var = tk.StringVar(value=cfg.get("provider", "demo"))
    provider_box = ttk.Combobox(settings, textvariable=provider_var, state="readonly",
                                values=["demo", "openai", "gemini", "openrouter", "ollama"],
                                width=16)
    provider_box.grid(row=0, column=1, padx=6, sticky="w")
    ttk.Label(settings, text="Model (optional):").grid(row=0, column=2, sticky="w")
    model_var = tk.StringVar(value=cfg.get("model", ""))
    ttk.Entry(settings, textvariable=model_var, width=22).grid(row=0, column=3, padx=6)
    ttk.Label(settings, text="API key:").grid(row=1, column=0, sticky="w", pady=4)
    key_var = tk.StringVar(value=cfg.get("api_key", ""))
    ttk.Entry(settings, textvariable=key_var, show="*", width=46).grid(
        row=1, column=1, columnspan=3, padx=6, pady=4, sticky="w")
    ttk.Label(settings, text="Key sirf isi PC par save hoti hai "
                              "(~/.freefall-windows/config.json). Demo mode ko key nahi chahiye."
              ).grid(row=2, column=0, columnspan=4, sticky="w")

    mode = ttk.Frame(root, padding=(10, 2))
    mode.pack(fill="x")
    dry_var = tk.BooleanVar(value=bool(cfg.get("dry_run", True)))

    def on_mode_change():
        if not dry_var.get():
            if not messagebox.askyesno(
                    "Live mode",
                    "Live mode mein app asal mein mouse/keyboard chalaye gi.\n"
                    "Esc dabane se ruk jayegi. Continue?"):
                dry_var.set(True)

    ttk.Checkbutton(mode, text="Dry-run (sirf plan dikhao, kuch mat karo)",
                    variable=dry_var, command=on_mode_change).pack(side="left")
    ttk.Label(mode, text="Esc = STOP").pack(side="right")

    log_box = scrolledtext.ScrolledText(root, height=14, state="disabled",
                                        font=("Consolas", 9))
    log_box.pack(fill="both", expand=True, padx=10, pady=6)

    def log(msg):
        def _write():
            log_box.configure(state="normal")
            log_box.insert("end", msg + "\n")
            log_box.see("end")
            log_box.configure(state="disabled")
        root.after(0, _write)

    executor = Executor(log)

    cmd_frame = ttk.Frame(root, padding=(10, 4))
    cmd_frame.pack(fill="x")
    cmd_var = tk.StringVar()
    cmd_entry = ttk.Entry(cmd_frame, textvariable=cmd_var, font=("Segoe UI", 11))
    cmd_entry.pack(side="left", fill="x", expand=True)
    cmd_entry.focus_set()

    def save_settings():
        save_config({"provider": provider_var.get(), "api_key": key_var.get().strip(),
                     "model": model_var.get().strip(), "dry_run": bool(dry_var.get())})

    def run_command():
        command = cmd_var.get().strip()
        if not command:
            return
        cmd_var.set("")
        save_settings()
        executor.stop_flag = False
        log(f"\n> {command}")

        def work():
            plan = instant_plan(command)
            if plan is not None:
                log("(instant command — model nahi use hua)")
            elif provider_var.get() == "demo":
                plan = demo_plan(command)
                log("(demo mode — asal model ke liye provider + API key lagao)")
            else:
                if provider_var.get() != "ollama" and not key_var.get().strip():
                    log("API key missing hai. Settings mein key lagao ya demo mode use karo.")
                    return
                shot, w, h = take_screenshot_b64()
                log(f"Screenshot {w}x{h}, model se plan mang raha hoon...")
                try:
                    text = ask_model(provider_var.get(), key_var.get().strip(),
                                     model_var.get().strip(), command, shot, w, h)
                except urllib.error.URLError as e:
                    log(f"Model error: {e}")
                    return
                except Exception as e:
                    log(f"Model error: {e}")
                    return
                plan = parse_actions(text)
                if not plan:
                    log(f"Model ne koi valid action nahi diya. Raw: {text[:300]}")
                    return
            log("Plan:")
            for a in plan:
                log("  - " + describe(a))
            if not dry_var.get() and is_dangerous(command, plan):
                ok = []
                done = threading.Event()

                def ask():
                    ok.append(messagebox.askyesno(
                        "Safety check",
                        "Yeh command send/delete/pay/password jaisi lagti hai.\n"
                        "Phir bhi Live mein chalaoon?"))
                    done.set()
                root.after(0, ask)
                done.wait()
                if not ok or not ok[0]:
                    log("Safety gate: user ne cancel kar diya.")
                    return
            executor.run(plan, bool(dry_var.get()))
            log("Done.")

        threading.Thread(target=work, daemon=True).start()

    ttk.Button(cmd_frame, text="Run", command=run_command).pack(side="left", padx=6)
    cmd_entry.bind("<Return>", lambda e: run_command())

    def voice():
        def work():
            try:
                import speech_recognition as sr
            except ImportError:
                log("Voice ke liye: pip install SpeechRecognition pyaudio")
                return
            r = sr.Recognizer()
            try:
                with sr.Microphone() as src:
                    log("Boliye... (sun raha hoon)")
                    audio = r.listen(src, timeout=8, phrase_time_limit=10)
                text = r.recognize_google(audio)
                log(f"Suna: {text}")
                root.after(0, lambda: (cmd_var.set(text), run_command()))
            except Exception as e:
                log(f"Voice error: {e}")
        threading.Thread(target=work, daemon=True).start()

    ttk.Button(cmd_frame, text="🎤 Boliye", command=voice).pack(side="left")

    def on_escape(event=None):
        executor.stop_flag = True
        log("Esc — stop signal bhej diya.")

    root.bind("<Escape>", on_escape)
    try:
        import keyboard  # global Esc even when app not focused
        keyboard.add_hotkey("esc", on_escape)
    except Exception:
        pass

    log("Ready. Misal: 'scroll down', 'open notepad', 'type Assalam o Alaikum', "
        "ya model ke sath 'Chrome kholo aur YouTube search karo'.")
    root.mainloop()


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        assert parse_actions('[{"action":"click","x":1,"y":2}]')[0]["x"] == 1
        assert parse_actions("no json") == []
        assert instant_plan("scroll down")[0]["action"] == "scroll"
        assert instant_plan("type hello")[0]["text"] == "hello"
        assert is_dangerous("send the email", [])
        print("selftest OK")
    else:
        main()
