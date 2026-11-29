"""Rapport de match enrichi, style « Events IA ».

Transforme les probabilités du modèle, les statistiques en direct et
l'historique en une analyse lisible : récit, points clés, forces/faiblesses,
momentum, événements et scénarios. Aucun LLM n'est utilisé : tout est
calculé à partir des données et explicitement traçable.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from . import betting


def _fmt(value: float, digits: int = 2) -> str:
    return f"{float(value):.{digits}f}".replace(".", ",")


def momentum(live: Dict[str, Any]) -> Dict[str, Any]:
    """Qui domine le match à partir des statistiques en direct."""
    stats = live.get("stats") or {}
    if not stats:
        return {"available": False, "label": "Statistiques en direct indisponibles", "score": 0.0}

    def share(key: str) -> Optional[List[float]]:
        values = stats.get(key)
        if not values:
            return None
        total = float(values[0]) + float(values[1])
        if total <= 0:
            return None
        return [100 * float(values[0]) / total, 100 * float(values[1]) / total]

    signals = []
    for key, label, weight in (
        ("Ball Possession", "possession", 0.30),
        ("Shots Total", "tirs", 0.30),
        ("Dangerous Attacks", "attaques dangereuses", 0.25),
        ("Corners", "corners", 0.15),
    ):
        values = share(key)
        if values:
            signals.append((label, weight, values[0] - values[1]))

    if not signals:
        return {"available": False, "label": "Statistiques insuffisantes", "score": 0.0}

    total_weight = sum(w for _, w, _ in signals)
    score = sum(w * delta for _, w, delta in signals) / total_weight
    if score > 12:
        label = "Domination nette de l'équipe à domicile"
    elif score > 4:
        label = "Légère domination de l'équipe à domicile"
    elif score < -12:
        label = "Domination nette de l'équipe extérieure"
    elif score < -4:
        label = "Légère domination de l'équipe extérieure"
    else:
        label = "Équilibre"

    return {
        "available": True,
        "label": label,
        "score": round(score, 1),
        "signals": [
            {"label": label, "home": round(50 + delta / 2, 1), "away": round(50 - delta / 2, 1)}
            for label, _, delta in signals
        ],
    }


def scenarios(prediction: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Scénarios chiffrés, avant match ou en cours de match."""
    live = prediction.get("live") or {}
    home, away = prediction["home_team"], prediction["away_team"]
    p_home, p_draw, p_away = (
        float(prediction.get("home_win") or 0),
        float(prediction.get("draw") or 0),
        float(prediction.get("away_win") or 0),
    )
    result = []

    if live:
        score = live.get("score") or [0, 0]
        lam_h, lam_a = (live.get("goals_remaining") or [0, 0])[:2]
        lam_h, lam_a = float(lam_h), float(lam_a)
        total = lam_h + lam_a
        next_home = lam_h / total if total > 0 else 0.5
        result.append(
            {
                "title": "Prochain but",
                "reading": f"Probabilité que {home} marque en premier : {_fmt(next_home * 100, 1)} % "
                f"contre {_fmt((1 - next_home) * 100, 1)} % pour {away}.",
                "probability": round(next_home, 4),
            }
        )
        no_goal = math.exp(-total)
        result.append(
            {
                "title": "Aucun autre but",
                "reading": f"Le score actuel ({score[0]}-{score[1]}) resterait inchangé avec "
                f"{_fmt(no_goal * 100, 1)} % de probabilité.",
                "probability": round(no_goal, 4),
            }
        )

    outcome_names = {
        "home_win": f"Victoire {home}",
        "draw": "Match nul",
        "away_win": f"Victoire {away}",
    }
    outcome = prediction.get("predicted_outcome")
    result.append(
        {
            "title": "Scénario principal",
            "reading": f"{outcome_names.get(outcome, outcome)} : {_fmt(max(p_home, p_draw, p_away) * 100, 1)} % "
            f"— score le plus probable dans ce scénario : {prediction.get('conditional_score')}.",
            "probability": round(max(p_home, p_draw, p_away), 4),
        }
    )
    runner_up = sorted(
        (("home_win", p_home), ("draw", p_draw), ("away_win", p_away)),
        key=lambda x: x[1],
        reverse=True,
    )[1]
    result.append(
        {
            "title": "Scénario alternatif",
            "reading": f"Surprise possible : {outcome_names[runner_up[0]]} à {_fmt(runner_up[1] * 100, 1)} %.",
            "probability": round(runner_up[1], 4),
        }
    )
    return result


def events_timeline(
    prediction: Dict[str, Any], history: Optional[List[Dict[str, Any]]] = None
) -> List[Dict[str, Any]]:
    """Événements du match : buts en direct puis changements de score."""
    live = prediction.get("live") or {}
    items = []
    for event in live.get("events") or []:
        if event.get("type") in {"GOAL", "PENALTY"}:
            team = event.get("team")
            name = (
                prediction["home_team"]
                if team == "home"
                else prediction["away_team"] if team == "away" else ""
            )
            items.append(
                {
                    "minute": event.get("minute"),
                    "type": "but",
                    "team": name,
                    "detail": event.get("player") or "",
                    "score": event.get("score"),
                }
            )
    for event in (history or [])[:8]:
        if event.get("type") not in {"but en direct", "match terminé"}:
            continue
        changes = event.get("changes") or []
        if changes:
            items.append(
                {
                    "minute": None,
                    "type": event["type"],
                    "team": event.get("home") or "",
                    "detail": changes[0].get("label", "") + " : "
                    + str(changes[0].get("before", ""))
                    + " → " + str(changes[0].get("after", "")),
                    "score": None,
                }
            )
    return items


def build_report(
    prediction: Dict[str, Any],
    h2h: Optional[Dict[str, Any]] = None,
    history: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    home, away = prediction["home_team"], prediction["away_team"]
    live = prediction.get("live") or {}
    factors = betting.reasoning(prediction, live=live, h2h=h2h)
    top = factors[:3]
    momentum_data = momentum(live)

    strengths_home, strengths_away, weaknesses = [], [], []
    home_s, away_s = prediction["home_stats"], prediction["away_stats"]
    if home_s["avg_scored"] > away_s["avg_scored"]:
        strengths_home.append("attaque")
        weaknesses.append("Défense de " + away + " face à une attaque supérieure")
    else:
        strengths_away.append("attaque")
    if home_s["avg_conceded"] < away_s["avg_conceded"]:
        strengths_home.append("défense")
        weaknesses.append("Attaque de " + away + " moins productive")
    else:
        strengths_away.append("défense")
    if home_s["form"]["points"] > away_s["form"]["points"]:
        strengths_home.append("forme")
    else:
        strengths_away.append("forme")

    paragraphs = []
    paragraphs.append(
        f"Le modèle donne {home} à {_fmt((prediction.get('home_win') or 0) * 100, 1)} %, "
        f"le nul à {_fmt((prediction.get('draw') or 0) * 100, 1)} % et {away} à "
        f"{_fmt((prediction.get('away_win') or 0) * 100, 1)} %."
    )
    if top:
        paragraphs.append(
            "Les signaux les plus forts sont : "
            + ", ".join(f["factor"].casefold() for f in top)
            + "."
        )
    if live:
        score = live.get("score") or [0, 0]
        paragraphs.append(
            f"En cours de match ({score[0]}-{score[1]}, {live.get('minute')}'), "
            f"{momentum_data['label'].casefold()} et le score projeté est "
            f"{prediction.get('conditional_score')}."
        )
    else:
        paragraphs.append(
            f"Pronostic avant coup d'envoi : {prediction.get('predicted_outcome')}, "
            f"score le plus probable dans ce scénario {prediction.get('conditional_score')}."
        )
    if prediction.get("confidence_level") == "faible":
        paragraphs.append("La confiance est faible : les données disponibles sont limitées.")

    return {
        "home_team": home,
        "away_team": away,
        "league": prediction.get("league"),
        "is_live": bool(live),
        "summary": " ".join(paragraphs),
        "key_points": [
            {"factor": f["factor"], "reading": f["reading"], "direction": f["direction"]}
            for f in factors[:5]
        ],
        "strengths": {"home": strengths_home, "away": strengths_away},
        "weaknesses": weaknesses,
        "momentum": momentum_data,
        "events": events_timeline(prediction, history),
        "scenarios": scenarios(prediction),
        "verdict": {
            "outcome": prediction.get("predicted_outcome"),
            "score": prediction.get("conditional_score"),
            "confidence": prediction.get("confidence_level"),
            "expected_goals": [
                round(float(prediction.get("expected_home_goals") or 0), 2),
                round(float(prediction.get("expected_away_goals") or 0), 2),
            ],
        },
        "note": "Analyse calculée à partir des données du modèle et du flux en direct. Aucune garantie de résultat.",
    }
