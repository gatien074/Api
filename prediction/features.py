"""Construction des vecteurs de caractéristiques (features) pour le modèle."""

from typing import Optional

import numpy as np

from .stats import FormStats, TeamStats

EPS = 1e-6

# Libellés des 27 entrées du vecteur V2, dans l'ordre exact de build_team_features.
# Ils sont renvoyés avec chaque prédiction pour que l'interface affiche toutes
# les variables utilisées par le modèle, et leurs valeurs.
FEATURE_NAMES = [
    "Biais (constante)",
    "Attaque — buts marqués / match",
    "Défense — buts encaissés / match",
    "Attaque adverse — buts marqués / match",
    "Défense adverse — buts encaissés / match",
    "Différence Elo / 400",
    "Forme — points par match",
    "Forme adverse — points par match",
    "Forme — buts marqués / match",
    "Forme adverse — buts marqués / match",
    "Forme — buts encaissés / match",
    "Forme adverse — buts encaissés / match",
    "Elo / 400",
    "Elo adverse / 400",
    "Proxy xG — attaque / défense adverse",
    "Proxy xG — attaque adverse / défense",
    "Buts marqués dans le contexte du match",
    "Buts encaissés dans le contexte du match",
    "Buts marqués par l'adversaire dans son contexte",
    "Buts encaissés par l'adversaire dans son contexte",
    "Points par match",
    "Points par match (adversaire)",
    "Différence de buts / match",
    "Différence de buts / match (adversaire)",
    "Couverture des données",
    "Couverture des données (adversaire)",
    "Taux de buts du championnat",
]


def _n(form: Optional[FormStats]) -> int:
    """Nombre de matchs de forme (minimum 1 pour éviter la division par zéro)."""
    return max(len(form.results) if form is not None else [], 1)


def build_team_features(
    team: TeamStats,
    opponent: TeamStats,
    league: str,
    *,
    is_home: bool = False,
    league_goals_per_team: float = 1.25,
    feature_version: int = 2,
) -> np.ndarray:
    """Retourne le vecteur de features pour prédire les buts de `team`.

    `team` est l'équipe qui attaque, `opponent` la défense adverse.
    Le modèle de régression de Poisson (lien log) apprend à partir de ces features.
    """
    form_team = team.form if team.form is not None else FormStats.empty()
    form_opp = opponent.form if opponent.form is not None else FormStats.empty()
    # Le modèle V1 est conservé pour charger les anciens modèles déjà sauvegardés.
    if feature_version == 1:
        n_team = _n(form_team)
        n_opp = _n(form_opp)
        return np.array(
            [
                1.0,
                team.avg_scored,
                team.avg_conceded,
                opponent.avg_scored,
                opponent.avg_conceded,
                (team.elo - opponent.elo) / 400.0,
                form_team.points / n_team,
                form_opp.points / n_opp,
                form_team.goals_scored / n_team,
                form_opp.goals_scored / n_opp,
                form_team.goals_conceded / n_team,
                form_opp.goals_conceded / n_opp,
                team.elo / 400.0,
                opponent.elo / 400.0,
                team.avg_scored / opponent.avg_conceded if opponent.avg_conceded > EPS else team.avg_scored,
                opponent.avg_scored / team.avg_conceded if team.avg_conceded > EPS else opponent.avg_scored,
            ],
            dtype=float,
        )

    if is_home:
        venue_scored = getattr(team, "home_avg_scored", 0.0) or team.avg_scored
        venue_conceded = getattr(team, "home_avg_conceded", 0.0) or team.avg_conceded
        opponent_venue_scored = getattr(opponent, "away_avg_scored", 0.0) or opponent.avg_scored
        opponent_venue_conceded = getattr(opponent, "away_avg_conceded", 0.0) or opponent.avg_conceded
    else:
        venue_scored = getattr(team, "away_avg_scored", 0.0) or team.avg_scored
        venue_conceded = getattr(team, "away_avg_conceded", 0.0) or team.avg_conceded
        opponent_venue_scored = getattr(opponent, "home_avg_scored", 0.0) or opponent.avg_scored
        opponent_venue_conceded = getattr(opponent, "home_avg_conceded", 0.0) or opponent.avg_conceded

    team_ppg = team.points / (3.0 * team.played) if team.played else 0.0
    opponent_ppg = opponent.points / (3.0 * opponent.played) if opponent.played else 0.0
    team_goal_diff = (team.goals_for - team.goals_against) / team.played if team.played else 0.0
    opponent_goal_diff = (
        (opponent.goals_for - opponent.goals_against) / opponent.played if opponent.played else 0.0
    )

    return np.array(
        [
            1.0,  # biais
            team.avg_scored,  # l'équipe marque (force offensive)
            team.avg_conceded,  # l'équipe encaisse (faiblesse défensive)
            opponent.avg_scored,  # l'adversaire marque
            opponent.avg_conceded,  # l'adversaire encaisse
            (team.elo - opponent.elo) / 400.0,  # différence de force Elo normalisée
            form_team.points,  # déjà une moyenne de points par match
            form_opp.points,
            form_team.goals_scored,  # déjà une moyenne de buts par match
            form_opp.goals_scored,
            form_team.goals_conceded,
            form_opp.goals_conceded,
            team.elo / 400.0,  # Elo normalisé
            opponent.elo / 400.0,  # Elo adverse normalisé
            team.avg_scored / opponent.avg_conceded if opponent.avg_conceded > EPS else team.avg_scored,  # xG proxy : attaque / défense adverse
            opponent.avg_scored / team.avg_conceded if team.avg_conceded > EPS else opponent.avg_scored,  # xG proxy : attaque adverse / défense
            venue_scored,
            venue_conceded,
            opponent_venue_scored,
            opponent_venue_conceded,
            team_ppg,
            opponent_ppg,
            team_goal_diff,
            opponent_goal_diff,
            min(team.played / 12.0, 1.0),  # fiabilité des statistiques disponibles
            min(opponent.played / 12.0, 1.0),
            league_goals_per_team,
        ],
        dtype=float,
    )
