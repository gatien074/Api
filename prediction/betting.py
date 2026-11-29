"""Lecture « paris » et raisonnement transparent de l'IA.

Ce module ne place aucun pari et ne se connecte à aucun bookmaker. Il traduit
les probabilités du modèle en cotes équitables et compare, si l'utilisateur
fournit des cotes, la valeur mathématique de chaque option. Il s'agit d'une
aide à l'analyse, jamais d'une garantie de gain.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from .scoring import poisson_pmf


def fair_odds(probability: float) -> Optional[float]:
    if not probability or probability <= 0 or not math.isfinite(probability):
        return None
    return round(1.0 / probability, 2)


def _matrix_from_grid(grid: List[List[float]]) -> Dict[tuple, float]:
    return {
        (i, j): float(grid[i][j]) / 100.0
        for i in range(len(grid))
        for j in range(len(grid[i]))
    }


def _matrix_from_lambdas(home: float, away: float) -> Dict[tuple, float]:
    matrix = {}
    for i in range(9):
        for j in range(9):
            matrix[(i, j)] = poisson_pmf(i, home) * poisson_pmf(j, away)
    return matrix


def markets(prediction: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Marchés dérivés de la prédiction, avec probabilité et cote équitable."""
    live = prediction.get("live") or {}
    grid = live.get("score_grid")
    if grid:
        dist = _matrix_from_grid(grid)
    else:
        dist = _matrix_from_lambdas(
            float(prediction.get("expected_home_goals") or 0),
            float(prediction.get("expected_away_goals") or 0),
        )

    def prob_of(fn) -> float:
        return min(1.0, sum(p for (i, j), p in dist.items() if fn(i, j)))

    items = [
        ("1", "Victoire domicile", prediction.get("home_win", 0)),
        ("X", "Match nul", prediction.get("draw", 0)),
        ("2", "Victoire extérieur", prediction.get("away_win", 0)),
        ("1X", "Domicile ou nul", (prediction.get("home_win") or 0) + (prediction.get("draw") or 0)),
        ("X2", "Nul ou extérieur", (prediction.get("draw") or 0) + (prediction.get("away_win") or 0)),
        ("12", "Victoire de l'un des deux", 1.0 - (prediction.get("draw") or 0)),
        ("btts_yes", "Buts des deux équipes — oui", prob_of(lambda i, j: i >= 1 and j >= 1)),
        ("btts_no", "Buts des deux équipes — non", prob_of(lambda i, j: i == 0 or j == 0)),
        ("over_2_5", "Plus de 2,5 buts", prob_of(lambda i, j: i + j >= 3)),
        ("under_2_5", "Moins de 2,5 buts", prob_of(lambda i, j: i + j <= 2)),
    ]

    result = []
    for key, label, probability in items:
        probability = float(probability or 0)
        result.append(
            {
                "key": key,
                "label": label,
                "probability": round(probability, 4),
                "fair_odds": fair_odds(probability),
                "kind": "1x2" if key in ("1", "X", "2") else "special",
            }
        )

    scores = (prediction.get("sorted_scores") or [])[:5]
    if scores:
        for score in scores:
            try:
                home, away, probability = int(score[0]), int(score[1]), float(score[2])
            except (TypeError, ValueError, IndexError):
                continue
            result.append(
                {
                    "key": f"score_{home}_{away}",
                    "label": f"Score exact {home}-{away}",
                    "probability": round(probability, 4),
                    "fair_odds": fair_odds(probability),
                    "kind": "score",
                }
            )
    return result


def overround(odds: List[float]) -> Optional[float]:
    """Marge bookmaker sur un ensemble de cotes (1X2 le plus souvent)."""
    values = [float(o) for o in odds if o and float(o) > 1]
    if len(values) < 2:
        return None
    return round((sum(1.0 / o for o in values) - 1.0) * 100, 2)


def evaluate_offers(
    offerings: List[Dict[str, Any]], offered: Dict[str, float]
) -> List[Dict[str, Any]]:
    """Compare cote fournie et probabilité du modèle (valeur + Kelly plafonné)."""
    result = []
    for item in offerings:
        odds = offered.get(item["key"])
        try:
            odds = float(odds) if odds not in (None, "") else None
        except (TypeError, ValueError):
            odds = None
        if not odds or odds <= 1:
            continue
        probability = float(item["probability"])
        edge = probability * odds - 1.0
        kelly = (probability * odds - 1.0) / (odds - 1.0)
        kelly = max(0.0, min(kelly, 0.05))
        label = "valeur positive" if edge > 0.02 else ("neutre" if edge > -0.05 else "sans valeur")
        result.append(
            {
                **item,
                "offered_odds": round(odds, 2),
                "edge": round(edge, 4),
                "kelly_fraction": round(kelly, 4),
                "verdict": label,
            }
        )
    return sorted(result, key=lambda x: x["edge"], reverse=True)


def reasoning(
    prediction: Dict[str, Any],
    live: Optional[Dict[str, Any]] = None,
    h2h: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Raisonnement structuré : chaque facteur, sa lecture et son poids."""
    home = prediction["home_team"]
    away = prediction["away_team"]
    home_s, away_s = prediction["home_stats"], prediction["away_stats"]
    factors: List[Dict[str, Any]] = []

    def add(name: str, reading: str, direction: str, weight: float) -> None:
        factors.append(
            {
                "factor": name,
                "reading": reading,
                "direction": direction,
                "weight": round(weight, 2),
            }
        )

    elo_gap = home_s["elo"] - away_s["elo"]
    add(
        "Elo",
        f"{home} {home_s['elo']:.0f} contre {away} {away_s['elo']:.0f} (écart {elo_gap:+.0f}).",
        "home" if elo_gap > 25 else ("away" if elo_gap < -25 else "neutre"),
        min(abs(elo_gap) / 300.0, 1.0),
    )

    attack_gap = home_s["avg_scored"] - away_s["avg_scored"]
    add(
        "Attaque",
        f"Buts marqués par match : {home_s['avg_scored']:.2f} contre {away_s['avg_scored']:.2f}.",
        "home" if attack_gap > 0.15 else ("away" if attack_gap < -0.15 else "neutre"),
        min(abs(attack_gap) / 1.5, 1.0),
    )

    defence_gap = away_s["avg_conceded"] - home_s["avg_conceded"]
    add(
        "Défense",
        f"Buts encaissés par match : {home_s['avg_conceded']:.2f} contre {away_s['avg_conceded']:.2f}."
        " (un écart faible est un avantage).",
        "home" if defence_gap > 0.15 else ("away" if defence_gap < -0.15 else "neutre"),
        min(abs(defence_gap) / 1.5, 1.0),
    )

    form_gap = home_s["form"]["points"] - away_s["form"]["points"]
    add(
        "Forme récente",
        f"Points par match sur 5 : {home_s['form']['points']:.2f} contre {away_s['form']['points']:.2f}.",
        "home" if form_gap > 0.25 else ("away" if form_gap < -0.25 else "neutre"),
        min(abs(form_gap) / 1.5, 1.0),
    )

    venue_gap = home_s["home_avg_scored"] - away_s["away_avg_scored"]
    add(
        "Domicile / extérieur",
        f"À domicile {home_s['home_avg_scored']:.2f} buts, à l'extérieur {away_s['away_avg_scored']:.2f} buts.",
        "home" if venue_gap > 0.2 else ("away" if venue_gap < -0.2 else "neutre"),
        min(abs(venue_gap) / 1.5, 1.0),
    )

    if h2h and h2h.get("played"):
        add(
            "Confrontations",
            f"{h2h['played']} matchs : {h2h['home_wins']} victoires {home}, {h2h['draws']} nuls, "
            f"{h2h['away_wins']} victoires {away}.",
            "home" if h2h["home_wins"] > h2h["away_wins"] else (
                "away" if h2h["away_wins"] > h2h["home_wins"] else "neutre"
            ),
            min(h2h["played"] / 20.0, 1.0) * 0.6,
        )

    coverage = prediction.get("data_coverage", 0)
    add(
        "Fiabilité des données",
        f"Couverture {coverage:.0%} — confiance {prediction.get('confidence_level', '?')}.",
        "neutre",
        1.0 - float(coverage or 0),
    )

    if live:
        score = live.get("score") or [0, 0]
        minute = live.get("minute") or 0
        add(
            "Scénario en cours",
            f"{score[0]}-{score[1]} à la {minute}' ; buts restants attendus "
            f"{live.get('goals_remaining', [0, 0])[0]:.2f} – {live.get('goals_remaining', [0, 0])[1]:.2f}.",
            "home" if score[0] > score[1] else ("away" if score[1] > score[0] else "neutre"),
            0.8,
        )

    return sorted(factors, key=lambda f: f["weight"], reverse=True)
