@echo off
REM Lance l'API locale de l'IA football (donnees du projet uniquement).

cd /d "%~dp0"
set PYTHONWARNINGS=ignore

start "Pronostic - API IA" cmd /k python api\server.py
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:8001/docs
