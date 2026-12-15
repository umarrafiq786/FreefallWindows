# Freefall Windows

Voice / text se Windows PC chalao — bolo ya likho, app screen dekhti hai,
model se plan leti hai, aur click / type / scroll khud karti hai.

Concept [Freefall](https://github.com/walidboulanouar/freefall) (MIT, macOS)
se liya gaya hai. Yeh Windows version **original code** hai, us repo ka code
copy nahi kiya gaya. Credit concept ke liye original author ko jata hai.

## Chalana kaise hai

**Option A — EXE banao (recommended):**
1. Is folder ko Windows PC par copy karo.
2. Python install karo (python.org, "Add Python to PATH" tick karo).
3. `build_exe.bat` double-click karo.
4. `dist\FreefallWindows.exe` ready ho jayegi.

> Note: PyInstaller cross-compile nahi karta, is liye Windows EXE Windows
> par hi banti hai. Source bilkul ready hai, ek double-click ka kaam hai.

**Option B — bina EXE:** `run.bat` double-click karo.

## Istemal

1. **Demo mode** (default): API key nahi chahiye. Command likho, plan
   dry-run mein dikhega. Instant commands asal mein bhi chal sakti hain
   Live mode mein: `scroll down`, `next tab`, `open notepad`,
   `type Assalam o Alaikum`, `press enter`, `show desktop`.
2. **Model mode:** Provider chuno — OpenAI, Gemini, OpenRouter, ya Ollama
   (local, free, `ollama run llava` pehle chalao). API key box mein lagao.
   Key sirf tumhare PC par `~/.freefall-windows/config.json` mein save hoti
   hai, kahin bheji nahi jati siwaye us provider ke.
3. Command likho ya 🎤 button dabaa kar bolo (voice ke liye mic +
   SpeechRecognition/pyaudio chahiye).
4. **Dry-run default ON hai** — pehle plan dekho. Live karne par app
   confirmation mangegi, phir asal mouse/keyboard chalega.

## Safety

- Dry-run default ON, Live ke liye confirmation lazmi.
- Send / delete / pay / password jaisi command par alag safety confirmation.
- **Esc dabao = foran stop** (app focus mein na ho tab bhi, agar `keyboard`
  package install hai).
- Mouse ko screen ke top-left corner mein le jao to pyautogui failsafe bhi
  rok deta hai.
- Model ko password type karne se roka gaya hai prompt mein, phir bhi
  banking/password wale kaam is se mat karwao.

## Permissions

Windows par koi khaas permission nahi chahiye. Kuch apps jo Administrator
mode mein chal rahi hon, un par click kaam nahi karega jab tak Freefall bhi
Administrator mode mein na chale (right-click → Run as administrator).
Antivirus pehli dafa EXE par warning de sakta hai kyunki unsigned hai —
"More info → Run anyway".

## Limits (wazeh baat)

- Yeh macOS wale Freefall jaisa continuous screen-stream agent nahi hai;
  har command par ek screenshot + ek plan banta hai (max 8 actions).
- Model coordinates kabhi ghalat ho sakte hain — is liye dry-run pehle.
- Voice Google speech service use karti hai (internet chahiye).
- Ollama local model slow ho sakta hai, vision model (llava) zaroori hai.

## Files

- `freefall_windows.py` — poori app, ek file
- `build_exe.bat` — Windows par EXE banata hai
- `run.bat` — bina EXE chalata hai
- `requirements.txt` — pip packages
