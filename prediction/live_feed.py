"""Flux de données en direct pendant les matchs (GOAL API).

Complète ``live_service`` qui ne traite que les matchs programmés : ici on
récupère le score, la minute, les statistiques et les événements des matchs
en cours, afin de recalculer les probabilités en direct.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from goal_api import GoalAPI

from .live_service import api_key

# Compétitions suivies par le modèle. Le suffixe « - League Phase » est accepté,
# mais pas « Premier League Cup » ou « Premier League International Cup ».
TRACKED = [
    "Ligue 1",
    "Premier League",
    "La Liga",
    "Bundesliga",
    "Serie A",
    "Champions League",
    "Europa League",
]

_STAT_KEYS = (
    "Shots Total",
    "Shots On Goal",
    "Shots Off Goal",
    "Shots Blocked",
    "On Target",
    "Off Target",
    "Attacks",
    "Dangerous Attacks",
    "Ball Possession",
    "Corners",
    "Fouls",
    "Yellow Cards",
    "Red Cards",
    "Saves",
    "Passes Total",
    "Passes Accurate",
)


def is_tracked(league_name: str) -> bool:
    name = (league_name or "").casefold()
    for league in TRACKED:
        pattern = rf"^(?:uefa )?{re.escape(league.casefold())}(?: - |$)"
        if re.match(pattern, name):
            return True
    return False


def _number(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(str(value).rstrip("%").strip())
    except ValueError:
        return None


def _parse_stats(raw: Dict[str, Any]) -> Dict[str, List[float]]:
    """Statistiques en cours, dédupliquées (la API peut renvoyer deux sources)."""
    match = (raw.get("data") or {}).get("match") or {}
    rows = match.get("fullTime") or match.get("firstHalf") or []
    result: Dict[str, List[float]] = {}
    for row in rows:
        name = str(row.get("type") or "")
        if name not in _STAT_KEYS or name in result:
            continue
        home = _number(row.get("home"))
        away = _number(row.get("away"))
        if home is not None and away is not None:
            result[name] = [home, away]
    return result


def _parse_events(raw: Dict[str, Any]) -> List[Dict[str, Any]]:
    events = []
    for item in (raw.get("data") or []) if isinstance(raw.get("data"), list) else []:
        minute = item.get("timeNum")
        if minute in (None, ""):
            minute = item.get("time")
        try:
            minute_value = int(float(minute))
        except (TypeError, ValueError):
            minute_value = None
        team = str(item.get("info") or "").lower() or None
        player = item.get("homeScorer") or item.get("awayScorer")
        if team is None and item.get("homeScorer"):
            team = "home"
        elif team is None and item.get("awayScorer"):
            team = "away"
        events.append(
            {
                "minute": minute_value,
                "type": str(item.get("type") or "").upper(),
                "team": team,
                "score": item.get("score"),
                "player": player,
            }
        )
    events.sort(key=lambda e: e["minute"] if e["minute"] is not None else 999)
    return events


def _parse_fixture(
    raw: Dict[str, Any], stats: Dict[str, Any], events_raw: Dict[str, Any]
) -> Dict[str, Any]:
    def score(key: str) -> Optional[int]:
        value = raw.get(key)
        try:
            return int(float(value)) if value not in (None, "") else None
        except ValueError:
            return None

    try:
        minute = int(float(raw.get("matchElapsed") or raw.get("matchMinute") or 0))
    except (TypeError, ValueError):
        minute = 0

    events = _parse_events(events_raw)
    # Le score du calendrier peut prendre quelques secondes de retard sur les
    # événements : on synchronise avec le dernier but connu.
    for event in reversed(events):
        if event["type"] not in {"GOAL", "PENALTY"} or not event.get("score"):
            continue
        parts = str(event["score"]).replace("–", "-").split("-")
        if len(parts) != 2:
            continue
        try:
            goal_home, goal_away = int(parts[0].strip()), int(parts[1].strip())
        except ValueError:
            continue
        if goal_home >= (score("homeTeamScore") or 0) and goal_away >= (score("awayTeamScore") or 0):
            raw = dict(raw)
            raw["homeTeamScore"] = goal_home
            raw["awayTeamScore"] = goal_away
        break

    return {
        "fixture_id": str(raw.get("id") or ""),
        "date": str(raw.get("matchDate") or "")[:10],
        "league": str(raw.get("leagueName") or "Inconnu"),
        "home_team": str(raw.get("homeTeamName") or "Inconnu"),
        "away_team": str(raw.get("awayTeamName") or "Inconnu"),
        "home_score": score("homeTeamScore"),
        "away_score": score("awayTeamScore"),
        "status": str(raw.get("matchStatus") or ""),
        "period": str(raw.get("matchPeriod") or ""),
        "minute": minute,
        "clock_updated_at": raw.get("clockUpdatedAt"),
        "stats": _parse_stats(stats),
        "events": events,
    }


def fetch_live(limit: int = 40, tracked_only: bool = True) -> List[Dict[str, Any]]:
    """Matchs en direct avec score, minute, statistiques et événements."""
    key = api_key()
    if not key:
        raise RuntimeError("Clé GOAL_API_KEY absente.")
    client = GoalAPI(api_key=key)
    try:
        payload = client.fixtures.live()
        fixtures = payload.get("data") or []
        # L'endpoint peut renvoyer des matchs qui viennent de se terminer :
        # seuls les matchs réellement en cours doivent rester dans le direct.
        fixtures = [
            f
            for f in fixtures
            if str(f.get("matchStatus") or "").upper() in {"LIVE", "INPLAY", "PLAYING"}
        ]
        if tracked_only:
            fixtures = [f for f in fixtures if is_tracked(f.get("leagueName") or "")]
        fixtures = fixtures[:limit]

        results = []
        for fixture in fixtures:
            fid = fixture.get("id")
            stats: Dict[str, Any] = {}
            events: Dict[str, Any] = {}
            if fid:
                try:
                    stats = client.fixtures.statistics(fid)
                except Exception:  # noqa: BLE001 - stats optionnelles
                    stats = {}
                try:
                    events = client.fixtures.events(fid)
                except Exception:  # noqa: BLE001 - événements optionnels
                    events = {}
            results.append(_parse_fixture(fixture, stats, events))
        return results
    finally:
        client.close()
