"""Planificateur : lance auto_predict.py automatiquement à intervalles réguliers.

Usage :
    python scheduler.py                    # Toutes les 6 heures
    python scheduler.py --hours 12         # Toutes les 12 heures
    python scheduler.py --hours 1          # Toutes les heures
"""

import argparse
import os
import subprocess
import sys
import time
from datetime import datetime


def run_prediction(
    api_key: str,
    provider: str,
    days: int,
    league: str = None,
    estimate_new_teams: bool = False,
    output: str = None,
    pass_api_key: bool = False,
) -> None:
    """Lance le script de prédiction."""
    cmd = [sys.executable, "auto_predict.py", "--provider", provider, "--days", str(days)]
    # Quand la clé vient d'une variable d'environnement, le processus enfant
    # l'hérite : on évite ainsi de l'exposer dans sa ligne de commande.
    if api_key and pass_api_key:
        cmd.extend(["--api-key", api_key])
    if league:
        cmd.extend(["--league", league])
    if estimate_new_teams:
        cmd.append("--estimate-new-teams")
    if output:
        cmd.extend(["--output", output])

    print(f"\n[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Lancement des prédictions...")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        print(result.stdout)
        if result.returncode != 0:
            print(f"Erreur : {result.stderr}")
    except subprocess.TimeoutExpired:
        print("Timeout : les prédictions ont pris trop de temps.")
    except Exception as e:
        print(f"Erreur lors de l'exécution : {e}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Planifie les prédictions automatiques.")
    parser.add_argument("--api-key", default=None, help="Clé API (optionnelle si GOAL_API_KEY est configurée).")
    parser.add_argument("--provider", default="goal", choices=["goal", "apisports"], help="Fournisseur API.")
    parser.add_argument("--hours", type=float, default=6, help="Intervalle en heures (défaut : 6).")
    parser.add_argument("--days", type=int, default=8, help="Nombre de jours après aujourd'hui à couvrir (défaut : 8).")
    parser.add_argument("--league", default=None, help="Championnat à suivre, ex. 'Ligue 1'.")
    parser.add_argument("--estimate-new-teams", action="store_true", help="Estime les clubs promus absents du modèle.")
    parser.add_argument("--output", default=None, help="Fichier de sortie JSON.")
    parser.add_argument("--once", action="store_true", help="Exécute une seule fois puis quitte.")
    args = parser.parse_args()
    api_key = args.api_key or (
        os.environ.get("GOAL_API_KEY") if args.provider == "goal" else os.environ.get("APISPORTS_API_KEY")
    ) or ""
    if not api_key:
        variable = "GOAL_API_KEY" if args.provider == "goal" else "APISPORTS_API_KEY"
        print(f"Erreur : fournis --api-key ou configure la variable {variable}.")
        return

    interval = args.hours * 3600  # en secondes

    if args.once:
        run_prediction(
            api_key,
            args.provider,
            args.days,
            args.league,
            args.estimate_new_teams,
            args.output,
            pass_api_key=bool(args.api_key),
        )
        return

    print(f"Planificateur démarré. Intervalle : {args.hours}h")
    print(f"Prédictions sur {args.days} jours. Ctrl+C pour arrêter.\n")

    try:
        while True:
            run_prediction(
                api_key,
                args.provider,
                args.days,
                args.league,
                args.estimate_new_teams,
                args.output,
                pass_api_key=bool(args.api_key),
            )
            print(f"\nProchaine exécution dans {args.hours} heures...")
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\n\nPlanificateur arrêté.")


if __name__ == "__main__":
    main()
