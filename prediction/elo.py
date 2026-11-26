"""Gestion des classements Elo des équipes."""

from typing import Dict

DEFAULT_RATING = 1500.0
DEFAULT_K = 32.0
DEFAULT_HOME_ADVANTAGE = 70.0
RATING_SCALE = 400.0


def expected_score(rating_a: float, rating_b: float) -> float:
    """Retourne la probabilité de victoire attendue de A face à B."""
    return 1.0 / (1.0 + 10.0 ** (-(rating_a - rating_b) / RATING_SCALE))


def update_ratings(
    ratings: Dict[str, float],
    home_team: str,
    away_team: str,
    home_score: int,
    away_score: int,
    k: float = DEFAULT_K,
    home_advantage: float = DEFAULT_HOME_ADVANTAGE,
) -> None:
    """Met à jour les classements Elo après un match.

    L'avantage dû au domicile est ajouté au rating du côté domicile
    uniquement pour le calcul de la probabilité attendue.
    """
    home_rating = ratings.get(home_team, DEFAULT_RATING)
    away_rating = ratings.get(away_team, DEFAULT_RATING)
    home_elo_for_calc = home_rating + home_advantage
    exp_home = expected_score(home_elo_for_calc, away_rating)

    if home_score > away_score:
        score_home = 1.0
    elif home_score == away_score:
        score_home = 0.5
    else:
        score_home = 0.0

    ratings[home_team] = home_rating + k * (score_home - exp_home)
    ratings[away_team] = away_rating + k * ((1.0 - score_home) - (1.0 - exp_home))
