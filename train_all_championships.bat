@echo off
REM Entraine l'IA sur les cinq grands championnats GOAL API.

echo ========================================
echo  IA FOOTBALL - Entrainement complet
echo ========================================
echo.

if "%GOAL_API_KEY%"=="" (
    set /p GOAL_API_KEY=Entrez votre cle GOAL API :
)

python train_goal.py --leagues "Ligue 1,Premier League,La Liga,Bundesliga,Serie A,Champions League,UEFA Europa League" --seasons 2024,2025,2026

echo.
echo Entrainement termine. Appuyez sur une touche pour fermer...
pause > nul
