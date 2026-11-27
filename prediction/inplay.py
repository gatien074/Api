"""Recalcul des probabilités pendant un match (données en direct).

Méthode transparente : on part des buts attendus avant le coup d'envoi, on les
ramène au temps restant, on les ajuste prudemment avec les tirs / attaques
dangereuses / possession observés, puis on ajoute le score actuel pour obtenir
la distribution du score final. Ce n'est pas un modèle entraîné sur du live :
c'est une mise à jour bayésienne simple et explicitement présentée comme telle.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from . import live_service
from .teams import resolve_team

_model = None

MAX_GOALS = 12


def get_model():
    global _model
    if _model is None:
        from prediction.model import FootballModel

        _model = FootballModel.load(str(live_service.MODEL_PATH))
    try:
        from . import data_scout

        data_scout.apply_overlay(_model)
    except Exception:  # noqa: BLE001
        pass
    return _model


def poisson(k: int, lam: float) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    log_factorial = 0.0
    for i in range(2, k + 1):
        log_factorial += math.log(i)
    return math.exp(-lam + k * math.log(lam) - log_factorial)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _stat(stats: Dict[str, Any], key: str, index: int, default: float = 0.0) -> float:
    values = stats.get(key) or []
    if len(values) <= index or values[index] is None:
        return default
    return float(values[index])


def dominance(stats: Dict[str, Any]) -> float:
    """Multiplicateur prudent de force offensive, borné pour éviter les à-coups."""
    if not stats:
        return 1.0

    def pressure(index: int) -> float:
        shots = _stat(stats, "Shots Total", index)
        if shots == 0:
            shots = _stat(stats, "On Target", index) + _stat(stats, "Shots On Goal", index) + _stat(
                stats, "Off Target", index
            )
        danger = _stat(stats, "Dangerous Attacks", index)
        possession = _stat(stats, "Ball Possession", index, 50.0)
        return shots + 0.35 * danger + 0.02 * possession + 1.0

    try:
        ratio = pressure(0) / pressure(1)
    except ZeroDivisionError:
        return 1.0
    return clamp(ratio**0.35, 0.60, 1.70)


def final_distribution(
    lam_home: float,
    lam_away: float,
    score_home: int,
    score_away: int,
) -> Tuple[Dict[str, float], Dict[Tuple[int, int], float]]:
    """Probabilités du résultat final et du score final, score actuel inclus."""
    home_probs = [poisson(i, lam_home) for i in range(MAX_GOALS + 1)]
    away_probs = [poisson(j, lam_away) for j in range(MAX_GOALS + 1)]
    totals = {"home_win": 0.0, "draw": 0.0, "away_win": 0.0}
    scores: Dict[Tuple[int, int], float] = {}

    for i, p_home in enumerate(home_probs):
        for j, p_away in enumerate(away_probs):
            probability = p_home * p_away
            final_home, final_away = score_home + i, score_away + j
            key = (final_home, final_away)
            scores[key] = scores.get(key, 0.0) + probability
            if final_home > final_away:
                totals["home_win"] += probability
            elif final_home == final_away:
                totals["draw"] += probability
            else:
                totals["away_win"] += probability

    total = sum(totals.values()) or 1.0
    for key in totals:
        totals[key] /= total
    for key in scores:
        scores[key] /= total
    return totals, scores


def best_score(scores: Dict[Tuple[int, int], float], outcome: Optional[str] = None) -> Tuple[int, int]:
    if outcome:
        def match(key: Tuple[int, int]) -> bool:
            home, away = key
            if outcome == "home_win":
                return home > away
            if outcome == "away_win":
                return home < away
            return home == away

        candidates = {key: value for key, value in scores.items() if match(key)}
        if candidates:
            return max(candidates, key=candidates.get)
    return max(scores, key=scores.get)


def update_prediction(
    prematch: Dict[str, Any],
    live: Dict[str, Any],
    model=None,
) -> Dict[str, Any]:
    """Retourne une copie du pronostic enrichie des probabilités en direct."""
    prediction = dict(prematch)
    model = model or get_model()

    base_home = float(prematch.get("expected_home_goals") or 0.0)
    base_away = float(prematch.get("expected_away_goals") or 0.0)
    score_home = int(live.get("home_score") or 0)
    score_away = int(live.get("away_score") or 0)
    minute = clamp(int(live.get("minute") or 0), 0, 120)
    status = str(live.get("status") or "").upper()

    finished = status in {"FINISHED", "FT", "AET", "PEN"}
    effective_minute = 90 if finished else clamp(minute, 1, 90)
    remaining = 0.0 if finished else max(0.1, 90 - effective_minute)
    scale = remaining / 90.0

    factor = dominance(live.get("stats") or {})
    lam_home = clamp(base_home * scale * factor, 0.01, 4.0)
    lam_away = clamp(base_away * scale / factor, 0.01, 4.0)

    totals, scores = final_distribution(lam_home, lam_away, score_home, score_away)
    outcome = max(totals, key=totals.get)
    conditional = best_score(scores, outcome)
    overall = best_score(scores)

    # Matrice 6x6 lisible dans l'interface (score final, pas seuls les buts restants).
    grid = [[round(scores.get((i, j), 0.0) * 100, 2) for j in range(6)] for i in range(6)]

    base_confidence = float(prematch.get("confidence_score") or 0.5)
    elapsed_factor = 0.60 + 0.40 * (effective_minute / 90.0)
    stats_factor = 0.85 if (live.get("stats") or {}) else 1.0
    confidence = clamp(base_confidence * elapsed_factor * stats_factor, 0.05, 0.95)
    level = "élevée" if confidence >= 0.70 else ("modérée" if confidence >= 0.42 else "faible")

    stats = live.get("stats") or {}
    possession_home = _stat(stats, "Ball Possession", 0, 50.0)
    possession_away = _stat(stats, "Ball Possession", 1, 50.0)
    possession_total = possession_home + possession_away or 100.0

    prediction.update(
        {
            "home_win": totals["home_win"],
            "draw": totals["draw"],
            "away_win": totals["away_win"],
            "predicted_outcome": outcome,
            "most_likely_score": list(overall),
            "conditional_score": list(conditional),
            "conditional_score_probability": scores.get(conditional, 0.0),
            "best_probability": scores.get(overall, 0.0),
            "confidence_score": confidence,
            "confidence_level": level,
            "expected_home_goals": score_home + lam_home,
            "expected_away_goals": score_away + lam_away,
            "live": {
                "fixture_id": live.get("fixture_id"),
                "status": status,
                "period": live.get("period"),
                "minute": minute,
                "clock_updated_at": live.get("clock_updated_at"),
                "score": [score_home, score_away],
                "goals_remaining": [lam_home, lam_away],
                "projected_score": [round(score_home + lam_home, 2), round(score_away + lam_away, 2)],
                "dominance": round(factor, 3),
                "possession": [
                    round(100 * possession_home / possession_total, 1),
                    round(100 * possession_away / possession_total, 1),
                ],
                "stats": stats,
                "events": live.get("events") or [],
                "score_grid": grid,
                "updated_at": live_service.now_iso(),
                "finished": finished,
                "prematch": {
                    "home_win": prematch.get("home_win"),
                    "draw": prematch.get("draw"),
                    "away_win": prematch.get("away_win"),
                    "expected_home_goals": base_home,
                    "expected_away_goals": base_away,
                },
            },
        }
    )
    return prediction


def build_live_predictions(
    live_matches: List[Dict[str, Any]],
    previous: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Associe chaque match en direct à son pronostic recalculé."""
    model = get_model()
    names = list(model.team_stats)
    previous = previous or {}
    results = []

    for live in live_matches:
        home = resolve_team(live["home_team"], names)
        away = resolve_team(live["away_team"], names)
        try:
            base = model.predict_match(home, away, league=live["league"], allow_estimated_teams=True)
        except Exception:  # noqa: BLE001
            continue
        base["date"] = live["date"]
        base["league"] = live["league"]
        prediction = update_prediction(base, live, model=model)
        prediction["fixture_id"] = live["fixture_id"]
        prediction["estimated_home_team"] = home not in model.team_stats
        prediction["estimated_away_team"] = away not in model.team_stats

        old = previous.get(live["fixture_id"])
        if old:
            prediction["previous_live"] = {
                "score": (old.get("live") or {}).get("score"),
                "minute": (old.get("live") or {}).get("minute"),
                "home_win": old.get("home_win"),
                "draw": old.get("draw"),
                "away_win": old.get("away_win"),
            }
        results.append(prediction)
    return results
