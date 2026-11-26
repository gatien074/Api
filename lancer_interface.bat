@echo off
REM Ouvre l'interface web locale de l'IA de prediction.

cd /d "%~dp0"

start "Pronostic - serveur" cmd /k python web\server.py
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:8000
