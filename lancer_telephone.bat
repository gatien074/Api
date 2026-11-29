@echo off
setlocal EnableDelayedExpansion
REM Acces a l'IA depuis le telephone sur le meme reseau Wi-Fi.
REM Le serveur ecoute sur toutes les interfaces (0.0.0.0).

cd /d "%~dp0"
set PYTHONWARNINGS=ignore

set "IP="
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /R /C:"IPv4"') do (
  set "CAND=%%a"
  set "CAND=!CAND: =!"
  if not defined IP if not "!CAND:~0,3!"=="169" set "IP=!CAND!"
)

echo.
echo ==================================================
echo  IA football - acces telephone
echo ==================================================
if defined IP (
  echo  Sur le telephone, ouvre :  http://%IP%:8000
) else (
  echo  Adresse IP locale introuvable.Verifie ipconfig.
)
echo  Le PC et le telephone doivent etre sur le meme Wi-Fi.
echo  Si Windows demande, autorise Python dans le pare-feu.
echo ==================================================
echo.

REM API IA sur toutes les interfaces.
netstat -ano | findstr ":8001" >nul
if errorlevel 1 start "Pronostic - API IA" cmd /k python api\server.py --host 0.0.0.0

REM Serveur web sur toutes les interfaces.
netstat -ano | findstr ":8000" >nul
if errorlevel 1 start "Pronostic - serveur" cmd /k python web\server.py --host 0.0.0.0

timeout /t 3 /nobreak >nul
start "" http://127.0.0.1:8000
