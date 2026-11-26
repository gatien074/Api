"""Calcul des probabilités de score via la distribution de Poisson."""

import math
from typing import List

MAX_GOALS = 12


def poisson_pmf(k: int, lam: float) -> float:
    """Probabilité de marquer exactement k buts avec une moyenne de `lam` buts."""
    if k < 0 or lam <= 0:
        return 0.0
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def score_matrix(lambda_home: float, lambda_away: float, max_goals: int = MAX_GOALS) -> List[List[float]]:
    """Matrice des probabilités de score (rows = buts domicile, cols = buts extérieur)."""
    matrix = [[0.0] * (max_goals + 1) for _ in range(max_goals + 1)]
    total = 0.0
    for i in range(max_goals + 1):
        p_home = poisson_pmf(i, lambda_home)
        for j in range(max_goals + 1):
            p = p_home * poisson_pmf(j, lambda_away)
            matrix[i][j] = p
            total += p
    if total > 0:
        factor = 1.0 / total
        for i in range(max_goals + 1):
            for j in range(max_goals + 1):
                matrix[i][j] *= factor
    return matrix


def compute_outcomes(lambda_home: float, lambda_away: float) -> dict:
    """Calcule les probabilités de victoire/défaite et le score le plus probable.

    Le score le plus probable au sens strict est le mode de la loi jointe.
    Comme le mode d'une loi de Poisson vaut floor(lambda), ce score vaut
    presque toujours (1, 1) lorsque les deux moyennes sont entre 1 et 2 buts.
    C'est mathématiquement correct mais peu informatif : on expose donc aussi
    le score le plus probable *conditionnellement* au résultat prédit.
    """
    matrix = score_matrix(lambda_home, lambda_away)
    max_goals = len(matrix) - 1

    home_win = 0.0
    draw = 0.0
    away_win = 0.0
    most_likely_score = (0, 0)
    best_prob = 0.0

    by_outcome = {
        "home_win": ((0, 0), 0.0),
        "draw": ((0, 0), 0.0),
        "away_win": ((0, 0), 0.0),
    }

    for i in range(max_goals + 1):
        for j in range(max_goals + 1):
            p = matrix[i][j]
            if i > j:
                home_win += p
                key = "home_win"
            elif i == j:
                draw += p
                key = "draw"
            else:
                away_win += p
                key = "away_win"
            if p > best_prob:
                best_prob = p
                most_likely_score = (i, j)
            if p > by_outcome[key][1]:
                by_outcome[key] = ((i, j), p)

    sorted_scores = sorted(
        ((i, j, matrix[i][j]) for i in range(max_goals + 1) for j in range(max_goals + 1)),
        key=lambda x: x[2],
        reverse=True,
    )[:10]

    return {
        "lambda_home": lambda_home,
        "lambda_away": lambda_away,
        "matrix": matrix,
        "home_win": home_win,
        "draw": draw,
        "away_win": away_win,
        "most_likely_score": most_likely_score,
        "best_probability": best_prob,
        "sorted_scores": sorted_scores,
        "most_likely_score_by_outcome": {
            key: {"score": score, "probability": probability}
            for key, (score, probability) in by_outcome.items()
        },
    }
