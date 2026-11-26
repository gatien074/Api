"""Script d'entraînement du modèle de prédiction de football."""

import argparse
import os
from typing import List

from prediction.api_client import FootballAPIClient
from prediction.data_loader import load_matches, load_teams
from prediction.model import FootballModel

# Championnats majeurs couverts par l'API
CHAMPIONATS = [
    (61, "Ligue 1", 2024),
    (61, "Ligue 1", 2025),
    (39, "Premier League", 2024),
    (39, "Premier League", 2025),
    (140, "La Liga", 2024),
    (140, "La Liga", 2025),
    (78, "Bundesliga", 2024),
    (78, "Bundesliga", 2025),
]


def fetch_matches_from_api(api_key: str, seasons: List[int]) -> List:
    """Récupère les matchs terminés via l'API-Football pour plusieurs saisons."""
    client = FootballAPIClient(api_key)
    matches = []
    for season in seasons:
        for league_id, league_name, _ in CHAMPIONATS:
            try:
                found = client.get_league_fixtures(league_id, season)
                matches.extend(found)
                print(f"API : {len(found)} matchs {league_name} saison {season}")
            except Exception as e:
                print(f"Erreur {league_name} {season} : {e}")
    return matches


def evaluate_on_recent(model_trained, test_matches: List) -> None:
    """Évalue un modèle entraîné sur les matchs de test."""
    correct_score = 0
    correct_result = 0
    total = len(test_matches)
    goal_errors = []

    for m in test_matches:
        result = model_trained.predict_match(m["home_team"], m["away_team"])
        score = result["most_likely_score"]
        if score[0] == int(m["home_score"]) and score[1] == int(m["away_score"]):
            correct_score += 1
        if (result["home_win"] >= result["away_win"]) == (m["home_score"] > m["away_score"]):
            correct_result += 1
        goal_errors.append(
            abs(result["expected_home_goals"] - m["home_score"])
            + abs(result["expected_away_goals"] - m["away_score"])
        )

    print(f"\nÉvaluation sur {total} matchs :")
    print(f"Précision du score exact : {correct_score / max(total, 1) * 100:.1f}%")
    print(f"Précision du résultat (1X2)   : {correct_result / max(total, 1) * 100:.1f}%")
    print(f"Erreur moyenne de buts          : {sum(goal_errors) / max(len(goal_errors), 1):.2f} buts")


def main() -> None:
    parser = argparse.ArgumentParser(description="Entraîne le modèle IA de pronostic football.")
    parser.add_argument("--data", default="data/matches_sample.csv", help="Fichier CSV des matchs.")
    parser.add_argument("--teams", default="data/teams_sample.csv", help="Fichier CSV des équipes.")
    parser.add_argument("--output", default="models/model.joblib", help="Fichier de sortie du modèle.")
    parser.add_argument("--api-key", default=None, help="Cle API (ou variable FOOTBALL_API_KEY / APISPORTS_API_KEY).")
    parser.add_argument("--seasons", default="2024,2025", help="Saison(s) a telecharger via l API (ex: 2024,2025).")
    parser.add_argument("--evaluate", action="store_true", help="Evaluation du modele sur les matchs de 2025.")
    args = parser.parse_args()

    matches = load_matches(args.data)
    initial_ratings = {}
    if os.path.exists(args.teams):
        teams_info = load_teams(args.teams)
        initial_ratings = {team: info["elo"] for team, info in teams_info.items()}
        print(f"Chargement des {len(initial_ratings)} equipes depuis {args.teams}...")

    print(f"Chargement de {len(matches)} matchs depuis {args.data}...")

    api_key = args.api_key or os.environ.get("FOOTBALL_API_KEY") or os.environ.get("APISPORTS_API_KEY") or ""
    if api_key:
        seasons = [int(s) for s in args.seasons.split(",") if s.strip().isdigit()]
        api_matches = fetch_matches_from_api(api_key, seasons)
        if api_matches:
            matches = api_matches
            print(f"Total matchs charges via l API : {len(matches)}")

    if args.evaluate:
        recent = [m for m in matches if str(m["date"])[:4] == "2025"]
        older = [m for m in matches if str(m["date"])[:4] < "2025"]
        model_trained = FootballModel.train(older, initial_ratings=initial_ratings)
        evaluate_on_recent(model_trained, recent)

    model = FootballModel.train(matches, initial_ratings=initial_ratings)

    model.save(args.output)

    print(f"Modèle entraîné avec succès sur {len(matches)} matchs.")
    print(f"Équipes dans le modèle : {len(model.team_stats)}")
    print(f"Modèle sauvegardé dans : {args.output}")


if __name__ == "__main__":
    main()