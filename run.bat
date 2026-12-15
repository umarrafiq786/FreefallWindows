@echo off
REM Bina EXE banaye seedha chalao (Python zaroori hai)
cd /d %~dp0
pip install pyautogui pillow SpeechRecognition keyboard
python freefall_windows.py
pause
