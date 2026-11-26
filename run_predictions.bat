@echo off
REM Script de prédiction automatique - double-cliquez pour lancer
REM Prédictions des 7 prochains jours

echo ========================================
echo    IA FOOTBALL - Prédictions automatiques
echo ========================================
echo.

if "%GOAL_API_KEY%"=="" (
    set /p GOAL_API_KEY=Entrez votre cle GOAL API :
)

python auto_predict.py --provider goal --days 8 --estimate-new-teams --output predictions_today.json

echo.
echo Appuyez sur une touche pour fermer...
pause > nul
