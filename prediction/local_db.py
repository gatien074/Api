"""Base locale de football : aucune API externe nécessaire.

Toutes les données utilisées ici sont stockées dans le projet :
- ``data/goal_matches.csv`` : historique des résultats ;
- ``models/model.joblib`` : statistiques d'équipes et modèle entraîné ;
- ``predictions_live.json`` : miroir local des prochains matchs.

L'API de l'IA s'appuie sur cette base, pas sur un fournisseur tiers.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import live_service

ROOT = Path(__file__).resolve().parent.parent
MATCHES_PATH = ROOT / "data" / "goal_matches.csv"
FIELDS = ["date", "league", "home_team", "away_team", "home_score", "away_score"]

_cache: Optional[List[Dict[str, Any]]] = None
_cache_mtime: Optional[float] = 0.0


def matches() -> List[Dict[str, Any]]:
    """Historique local, chargé une fois puis mis en cache selon le mtime."""
    global _cache, _cache_mtime
    mtime = MATCHES_PATH.stat().st_mtime if MATCHES_PATH.exists() else 0
    if _cache is None or mtime != _cache_mtime:
        rows: List[Dict[str, Any]] = []
        if MATCHES_PATH.exists():
            with MATCHES_PATH.open(encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    try:
                        rows.append(
                            {
                                "date": row["date"],
                                "league": row["league"],
                                "home_team": row["home_team"],
                                "away_team": row["away_team"],
                                "home_score": float(row["home_score"]),
                                "away_score": float(row["away_score"]),
                            }
                        )
                    except (KeyError, TypeError, ValueError):
                        continue
        rows.sort(key=lambda m: m["date"])
        _cache, _cache_mtime = rows, mtime
    return _cache


def short_league(name: str) -> str:
    return str(name or "Inconnu").split(" - ")[0]


def leagues() -> List[Dict[str, Any]]:
    counts: Dict[str, int] = {}
    for match in matches():
        name = short_league(match["league"])
        counts[name] = counts.get(name, 0) + 1
    return [{"league": name, "matches": count} for name, count in sorted(counts.items())]


def teams() -> List[str]:
    model = _model()
    return sorted(model.team_stats)


def _model():
    from prediction import data_scout
    from prediction.model import FootballModel

    model = FootballModel.load(str(live_service.MODEL_PATH))
    data_scout.apply_overlay(model)
    return model


def team_detail(name: str) -> Optional[Dict[str, Any]]:
    model = _model()
    stats = model.team_stats.get(name)
    if stats is None:
        return None
    played = [m for m in matches() if name in (m["home_team"], m["away_team"])]
    recent = []
    for match in played[-5:]:
        home = match["home_team"] == name
        scored = match["home_score"] if home else match["away_score"]
        conceded = match["away_score"] if home else match["home_score"]
        recent.append(
            {
                "date": match["date"],
                "opponent": match["away_team"] if home else match["home_team"],
                "venue": "domicile" if home else "extérieur",
                "score": f"{int(scored)}-{int(conceded)}",
                "result": "V" if scored > conceded else ("N" if scored == conceded else "D"),
            }
        )
    return {
        "team": name,
        "league": stats.league,
        "played": stats.played,
        "elo": round(stats.elo, 1),
        "avg_scored": round(stats.avg_scored, 3),
        "avg_conceded": round(stats.avg_conceded, 3),
        "home_avg_scored": round(stats.home_avg_scored, 3),
        "home_avg_conceded": round(stats.home_avg_conceded, 3),
        "away_avg_scored": round(stats.away_avg_scored, 3),
        "away_avg_conceded": round(stats.away_avg_conceded, 3),
        "form": {
            "points": round(stats.form.points, 3) if stats.form else 0.0,
            "goals_scored": round(stats.form.goals_scored, 3) if stats.form else 0.0,
            "goals_conceded": round(stats.form.goals_conceded, 3) if stats.form else 0.0,
        },
        "recent": recent,
    }


def h2h(home: str, away: str, limit: int = 10) -> List[Dict[str, Any]]:
    found = [
        m
        for m in matches()
        if {m["home_team"], m["away_team"]} == {home, away}
    ]
    found.sort(key=lambda m: m["date"], reverse=True)
    return found[: max(0, min(limit, 100))]


def h2h_summary(home: str, away: str) -> Dict[str, Any]:
    games = h2h(home, away, limit=100)
    home_wins = draw = away_wins = 0
    goals_home = goals_away = 0
    for game in games:
        goals_home += game["home_score"] if game["home_team"] == home else game["away_score"]
        goals_away += game["away_score"] if game["home_team"] == home else game["home_score"]
        if game["home_score"] == game["away_score"]:
            draw += 1
        elif (game["home_score"] > game["away_score"]) == (game["home_team"] == home):
            home_wins += 1
        else:
            away_wins += 1
    n = len(games) or 1
    return {
        "played": len(games),
        "home_wins": home_wins,
        "draws": draw,
        "away_wins": away_wins,
        "avg_goals_home": round(goals_home / n, 2),
        "avg_goals_away": round(goals_away / n, 2),
        "last": h2h(home, away, limit=1)[0] if games else None,
    }


def upcoming() -> List[Dict[str, Any]]:
    """Miroir local des prochains matchs (aucun appel réseau)."""
    return [
        m
        for m in live_service.matches_for()
        if not m.get("archived") and not m.get("finished")
    ]


def add_result(
    date: str, league: str, home: str, away: str, home_score: float, away_score: float
) -> Dict[str, Any]:
    """Ajoute un résultat à la base locale (apprentissage sans API externe)."""
    with MATCHES_PATH.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writerow(
            {
                "date": date,
                "league": league,
                "home_team": home,
                "away_team": away,
                "home_score": home_score,
                "away_score": away_score,
            }
        )
    global _cache
    _cache = None
    return {
        "date": date,
        "league": league,
        "home_team": home,
        "away_team": away,
        "home_score": home_score,
        "away_score": away_score,
    }


def status() -> Dict[str, Any]:
    return {
        "source": "base locale",
        "file": str(MATCHES_PATH.relative_to(ROOT)),
        "matches": len(matches()),
        "teams": len(teams()),
        "leagues": len(leagues()),
        "upcoming": len(upcoming()),
        "external_api_required": False,
    }
