@echo off
REM Bina EXE banaye seedha chalao (Python zaroori hai)
cd /d %~dp0
pip install pyautogui pillow SpeechRecognition keyboard pystray pyttsx3
python freefall_windows.py
pause
