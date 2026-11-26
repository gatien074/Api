@echo off
REM Pronostics automatiques des matchs du jour (toutes competitions configurees).
REM Lance par l'automatisation OpenCode toutes les 3 heures.

cd /d "%~dp0"

REM Evite les avertissements Python dans les journaux.
set PYTHONWARNINGS=ignore

if not exist logs mkdir logs

echo. >> logs\predictions_today.log
echo ================================================== >> logs\predictions_today.log
echo [%date% %time%] Debut des pronostics du jour >> logs\predictions_today.log
echo ================================================== >> logs\predictions_today.log

if "%GOAL_API_KEY%"=="" goto read_user_env
goto run

:read_user_env
REM Si la variable n'est pas heritee par le processus, on lit la valeur
REM persistante de l'utilisateur dans le registre Windows.
for /f "tokens=2,*" %%A in ('reg query "HKCU\Environment" /v GOAL_API_KEY 2^>nul') do set "GOAL_API_KEY=%%B"

if "%GOAL_API_KEY%"=="" goto no_key

:run
python auto_predict.py --provider goal --days 0 --estimate-new-teams --output predictions_today.json >> logs\predictions_today.log 2>&1

if errorlevel 1 goto failed

echo [%date% %time%] Termine. Resultats : predictions_today.json >> logs\predictions_today.log
exit /b 0

:no_key
echo [%date% %time%] ERREUR : GOAL_API_KEY non definie. >> logs\predictions_today.log
echo ERREUR : GOAL_API_KEY non definie.
echo Configure-la avec la commande PowerShell suivante :
echo   [Environment]::SetEnvironmentVariable -Name GOAL_API_KEY -Value TA_CLE -Scope User
exit /b 1

:failed
echo [%date% %time%] Echec. Voir logs\predictions_today.log >> logs\predictions_today.log
exit /b 1
