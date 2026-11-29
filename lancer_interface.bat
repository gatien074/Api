@echo off
REM Ouvre l'interface web locale de l'IA de prediction.
REM L'interface recupere toutes ses donnees via l'API locale (port 8001).

cd /d "%~dp0"

REM Lance l'API de l'IA seulement si elle n'est pas deja active.
netstat -ano | findstr ":8001" >nul
if errorlevel 1 start "Pronostic - API IA" cmd /k python api\server.py

start "Pronostic - serveur" cmd /k python web\server.py
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:8000
