"""Script de prédiction : `python predict.py PSG Marseille`"""

import argparse
from typing import Any

from prediction.model import FootballModel
from prediction.teams import resolve_team


def format_pct(p: float) -> str:
    return f"{p * 100:.1f}%"


def print_report(result: dict[str, Any]) -> None:
    home = result["home_team"]
    away = result["away_team"]
    home_stats = result["home_stats"]
    away_stats = result["away_stats"]

    print(f"\n⚽  {home}  vs  {away}")
    print(f"Compétition : {result['league']}")
    print(f"Buts attendus : {result['expected_home_goals']:.2f} - {result['expected_away_goals']:.2f}")
    score = result["most_likely_score"]
    print(
        f"Score le plus probable : {score[0]} - {score[1]} "
        f"({result['best_probability'] * 100:.1f}% des scénarios)"
    )

    home_p = result["home_win"]
    draw_p = result["draw"]
    away_p = result["away_win"]

    print("\nProbabilités de résultat :")
    print(f"  Victoire {home} : {format_pct(home_p)}")
    print(f"  Match nul       : {format_pct(draw_p)}")
    print(f"  Victoire {away} : {format_pct(away_p)}")
    print(
        f"  Confiance données : {result['confidence_level']} "
        f"({result['confidence_score'] * 100:.0f}/100)"
    )

    outcome_labels = {
        "home_win": f"victoire {home}",
        "draw": "match nul",
        "away_win": f"victoire {away}",
    }
    predicted = result["predicted_outcome"]
    conditional = result["conditional_score"]
    print(
        f"\nRésultat prédit : {outcome_labels[predicted]}\n"
        f"Score le plus probable dans ce cas : {conditional[0]} - {conditional[1]} "
        f"({result['conditional_score_probability'] * 100:.1f}%)"
    )
    print(
        "  (le score global 1-1 est le mode mathématique de Poisson : "
        "il ne veut pas dire que le match finira 1-1)"
    )

    print("\nTop 5 des scores les plus probables :")
    for i, j, p in result["sorted_scores"][:5]:
        print(f"  {i} - {j} : {p * 100:.1f}%")

    print("\nStatistiques utilisées :")
    print(f"  {home} : {home_stats['played']} matchs, moyenne buts marqués {home_stats['avg_scored']:.2f}, "
          f"encaissés {home_stats['avg_conceded']:.2f}, Elo {home_stats['elo']:.0f}, "
          f"forme (5 derniers) {home_stats['form']['points']:.2f} pts")
    print(f"  {away} : {away_stats['played']} matchs, moyenne buts marqués {away_stats['avg_scored']:.2f}, "
          f"encaissés {away_stats['avg_conceded']:.2f}, Elo {away_stats['elo']:.0f}, "
          f"forme (5 derniers) {away_stats['form']['points']:.2f} pts")


def main() -> None:
    parser = argparse.ArgumentParser(description="Prédit un match de football avec l'IA.")
    parser.add_argument("teams", nargs=2, help="Les deux équipes (ex : PSG Marseille)")
    parser.add_argument("--model", default="models/model.joblib", help="Chemin du modèle entraîné.")
    parser.add_argument(
        "--league",
        default=None,
        help="Championnat ou compétition du match (ex. 'Ligue 1', 'Champions League').",
    )
    args = parser.parse_args()

    model = FootballModel.load(args.model)

    home = resolve_team(args.teams[0], list(model.team_stats.keys()))
    away = resolve_team(args.teams[1], list(model.team_stats.keys()))

    if home not in model.team_stats or away not in model.team_stats:
        print(f"Erreur : équipe introuvable.")
        print(f"Équipes disponibles : {sorted(model.team_stats.keys())}")
        return

    result = model.predict_match(home, away, league=args.league)

    print_report(result)


if __name__ == "__main__":
    main()
