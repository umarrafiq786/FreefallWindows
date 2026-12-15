@echo off
REM Freefall Windows v2 - EXE builder. Run this ON WINDOWS (double-click).
REM PyInstaller cannot cross-compile: a Windows .exe must be built on Windows.
cd /d %~dp0
python --version || (echo Python nahi mila. python.org se install karo, "Add to PATH" tick karo. & pause & exit /b)
pip install --upgrade pyautogui pillow SpeechRecognition keyboard pystray pyttsx3 pyinstaller
REM pyaudio optional hai (voice ke liye). Fail ho to app phir bhi chalegi.
pip install pyaudio
pyinstaller --onefile --windowed --name FreefallWindows --hidden-import pystray._win32 --hidden-import pyttsx3.drivers.sapi5 freefall_windows.py
echo.
echo EXE ready: dist\FreefallWindows.exe
pause
