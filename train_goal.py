"""Réentraîne le modèle à partir des historiques GOAL API.

Exemples :
    python train_goal.py --api-key VOTRE_CLE
    python train_goal.py --leagues "Ligue 1,Premier League" --seasons 2024,2025,2026
"""

import argparse
import csv
import os
from datetime import date

from auto_predict import GOAL_LEAGUES
from prediction.goal_api_client import GoalAPIClient
from prediction.model import FootballModel


def parse_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def save_matches(matches: list[dict], path: str) -> None:
    """Sauvegarde l'historique récupéré afin de pouvoir l'évaluer hors ligne."""
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    columns = ["date", "league", "home_team", "away_team", "home_score", "away_score"]
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(matches)


def main() -> None:
    parser = argparse.ArgumentParser(description="Entraîne le modèle avec les données GOAL API.")
    parser.add_argument("--api-key", default=None, help="Clé GOAL API (ou variable GOAL_API_KEY).")
    parser.add_argument(
        "--leagues",
        default="Ligue 1",
        help=f"Championnat(s), séparés par des virgules. Choix : {', '.join(GOAL_LEAGUES)}",
    )
    parser.add_argument(
        "--seasons",
        default="2024,2025,2026",
        help="Années de début des saisons, séparées par des virgules, ou 'auto' pour les 3 dernières.",
    )
    parser.add_argument("--output", default="models/model.joblib", help="Fichier du modèle entraîné.")
    parser.add_argument(
        "--data-output",
        default="data/goal_matches.csv",
        help="CSV de l'historique GOAL API sauvegardé localement.",
    )
    args = parser.parse_args()

    api_key = args.api_key or os.environ.get("GOAL_API_KEY") or ""
    if not api_key:
        print("Erreur : définis GOAL_API_KEY ou passe --api-key.")
        return

    leagues = parse_csv(args.leagues)
    unknown = [league for league in leagues if league not in GOAL_LEAGUES]
    if unknown:
        print(f"Championnat(s) inconnu(s) : {', '.join(unknown)}")
        print(f"Choix possibles : {', '.join(GOAL_LEAGUES)}")
        return

    try:
        season_items = parse_csv(args.seasons)
        if any(item.lower() == "auto" for item in season_items):
            today = date.today()
            current = today.year if today.month >= 7 else today.year - 1
            seasons = [current - 2, current - 1, current]
        else:
            seasons = [int(item) for item in season_items]
    except ValueError:
        print("Erreur : --seasons doit contenir des années (ex. 2024,2025,2026) ou 'auto'.")
        return

    client = GoalAPIClient(api_key)
    matches = []
    try:
        for league_name in leagues:
            league_id = GOAL_LEAGUES[league_name]
            if league_id is None:
                league_id = client.find_league_id(league_name)
            for season in seasons:
                fixtures = client.get_league_fixtures(league_id, season)
                matches.extend(fixtures)
                print(f"GOAL API : {len(fixtures)} matchs terminés — {league_name}, saison {season}/{season + 1}")
    finally:
        client.close()

    if len(matches) < 30:
        print("Erreur : pas assez de matchs pour entraîner un modèle fiable.")
        return

    # Évite les doublons si un fournisseur retourne plusieurs fois le même match.
    unique = {
        (m["date"], m["league"], m["home_team"], m["away_team"]): m
        for m in matches
    }
    matches = sorted(unique.values(), key=lambda m: m["date"])
    print(f"\nEntraînement sur {len(matches)} matchs uniques...")
    save_matches(matches, args.data_output)
    print(f"Historique sauvegardé : {args.data_output}")

    model = FootballModel.train(matches)
    model.save(args.output)
    print(f"Modèle enregistré : {args.output}")
    print(f"Équipes disponibles : {len(model.team_stats)}")


if __name__ == "__main__":
    main()
