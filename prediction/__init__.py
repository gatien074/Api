"""Package d'analyse et de prédiction de matchs de football."""

from .elo import DEFAULT_RATING, DEFAULT_K, DEFAULT_HOME_ADVANTAGE, expected_score, update_ratings

__all__ = [
    "DEFAULT_RATING",
    "DEFAULT_K",
    "DEFAULT_HOME_ADVANTAGE",
    "expected_score",
    "update_ratings",
]
