@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Ankara Rail Transit v3 Web Arayuzu baslatiliyor...
echo Tarayici: http://localhost:8765
start "" "http://localhost:8765"
python server.py
pause
