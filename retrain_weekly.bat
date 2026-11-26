@echo off
REM Reentrainement hebdomadaire du modele sur toutes les competitions,
REM suivi d'une evaluation et de la regeneration des pronostics du jour.

cd /d "%~dp0"

REM Evite les avertissements scikit-learn dans les journaux.
set PYTHONWARNINGS=ignore

if not exist logs mkdir logs

echo. >> logs\retrain_weekly.log
echo ================================================== >> logs\retrain_weekly.log
echo [%date% %time%] Debut du reentrainement hebdomadaire >> logs\retrain_weekly.log
echo ================================================== >> logs\retrain_weekly.log

if "%GOAL_API_KEY%"=="" goto read_user_env
goto run

:read_user_env
REM Lecture de la variable persistante si le processus ne l'a pas heritee.
for /f "tokens=2,*" %%A in ('reg query "HKCU\Environment" /v GOAL_API_KEY 2^>nul') do set "GOAL_API_KEY=%%B"
if "%GOAL_API_KEY%"=="" goto no_key

:run
python train_goal.py --leagues "Ligue 1,Premier League,La Liga,Bundesliga,Serie A,Champions League,UEFA Europa League" --seasons auto >> logs\retrain_weekly.log 2>&1
if errorlevel 1 goto failed

python evaluate.py --data data\goal_matches.csv >> logs\retrain_weekly.log 2>&1

echo [%date% %time%] Reentrainement termine. Regeneration des pronostics... >> logs\retrain_weekly.log
call "%~dp0auto_today.bat"

echo [%date% %time%] Cycle hebdomadaire termine. >> logs\retrain_weekly.log
exit /b 0

:no_key
echo [%date% %time%] ERREUR : GOAL_API_KEY non definie. >> logs\retrain_weekly.log
exit /b 1

:failed
echo [%date% %time%] Echec du reentrainement. Voir logs\retrain_weekly.log >> logs\retrain_weekly.log
exit /b 1
