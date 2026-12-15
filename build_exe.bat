@echo off
REM Freefall Windows - EXE builder. Run this ON WINDOWS (double-click).
REM PyInstaller cannot cross-compile: a Windows .exe must be built on Windows.
cd /d %~dp0
python --version || (echo Python nahi mila. python.org se install karo, "Add to PATH" tick karo. & pause & exit /b)
pip install --upgrade pyautogui pillow SpeechRecognition keyboard pyinstaller
REM pyaudio optional hai (voice ke liye). Fail ho to app phir bhi chalegi.
pip install pyaudio
pyinstaller --onefile --windowed --name FreefallWindows freefall_windows.py
echo.
echo EXE ready: dist\FreefallWindows.exe
pause
