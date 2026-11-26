"""Évalue le modèle sur une période future jamais vue à l'entraînement.

Exemple :
    python evaluate.py --data data/goal_matches.csv
"""

import argparse
import math

from prediction.data_loader import load_matches
from prediction.model import FootballModel
from prediction.teams import resolve_team


def actual_outcome(home_score: float, away_score: float) -> int:
    """0 = domicile, 1 = nul, 2 = extérieur."""
    if home_score > away_score:
        return 0
    if home_score < away_score:
        return 2
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Backtest chronologique du modèle de football.")
    parser.add_argument("--data", default="data/goal_matches.csv", help="CSV de matchs historiques.")
    parser.add_argument(
        "--test-fraction",
        type=float,
        default=0.20,
        help="Partie la plus récente réservée au test (défaut : 0.20).",
    )
    args = parser.parse_args()

    if not 0.05 <= args.test_fraction < 0.50:
        parser.error("--test-fraction doit être compris entre 0.05 et 0.49.")

    matches = sorted(load_matches(args.data), key=lambda match: match["date"])
    split_index = int(len(matches) * (1.0 - args.test_fraction))
    train_matches, test_matches = matches[:split_index], matches[split_index:]
    if len(train_matches) < 50 or not test_matches:
        parser.error("Pas assez de matchs pour un backtest fiable.")

    print(f"Entraînement : {len(train_matches)} matchs jusqu'au {train_matches[-1]['date']}")
    print(f"Test futur : {len(test_matches)} matchs à partir du {test_matches[0]['date']}")
    model = FootballModel.train(train_matches)

    evaluated = 0
    correct_result = 0
    correct_score = 0
    correct_conditional_score = 0
    brier_total = 0.0
    log_loss_total = 0.0
    goal_mae_total = 0.0

    for match in test_matches:
        home = resolve_team(match["home_team"], list(model.team_stats))
        away = resolve_team(match["away_team"], list(model.team_stats))
        result = model.predict_match(
            home,
            away,
            league=match["league"],
            allow_estimated_teams=True,
        )
        actual = actual_outcome(match["home_score"], match["away_score"])
        probabilities = [result["home_win"], result["draw"], result["away_win"]]
        predicted = max(range(3), key=lambda index: probabilities[index])

        evaluated += 1
        correct_result += int(predicted == actual)
        actual_score = (int(match["home_score"]), int(match["away_score"]))
        correct_score += int(result["most_likely_score"] == actual_score)
        correct_conditional_score += int(result["conditional_score"] == actual_score)
        brier_total += sum(
            (probability - float(index == actual)) ** 2
            for index, probability in enumerate(probabilities)
        )
        log_loss_total -= math.log(max(probabilities[actual], 1e-12))
        goal_mae_total += abs(result["expected_home_goals"] - match["home_score"])
        goal_mae_total += abs(result["expected_away_goals"] - match["away_score"])

    print("\n=== Backtest chronologique ===")
    print(f"Matchs évalués                 : {evaluated}")
    print(f"Précision résultat 1X2         : {correct_result / evaluated * 100:.1f}%")
    print(f"Précision du score exact       : {correct_score / evaluated * 100:.1f}% (mode global)")
    print(
        f"Précision du score conditionnel: {correct_conditional_score / evaluated * 100:.1f}% "
        "(mode du résultat prédit)"
    )
    print(f"Erreur moyenne de buts (MAE)   : {goal_mae_total / (2 * evaluated):.3f}")
    print(f"Brier score (probabilités)     : {brier_total / evaluated:.3f} (plus bas = mieux)")
    print(f"Log loss (probabilités)        : {log_loss_total / evaluated:.3f} (plus bas = mieux)")
    print("\nCes métriques mesurent des matchs postérieurs aux données d'entraînement.")


if __name__ == "__main__":
    main()
