"""Flux NBA (ESPN, sans clé) : scores, statut, quart-temps et logos.

Le modèle de football ne s'applique pas au basketball : ce flux sert uniquement
à afficher les matchs NBA et leur état en direct.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"


def _fetch(day: Optional[str] = None) -> Dict[str, Any]:
    params = {}
    if day:
        params["dates"] = day.replace("-", "")
    url = BASE + ("?" + urllib.parse.urlencode(params) if params else "")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def _status(event: Dict[str, Any]) -> Dict[str, Any]:
    raw = (event.get("status") or {}).get("type") or {}
    name = str(raw.get("name") or "")
    state = str((event.get("status") or {}).get("type", {}).get("state") or "")
    completed = bool(raw.get("completed"))
    if completed or name in {"STATUS_FINAL", "STATUS_FINAL_OVERTIME"}:
        status = "FINISHED"
    elif state == "in" or name in {"STATUS_IN_PROGRESS", "STATUS_HALFTIME"}:
        status = "LIVE"
    else:
        status = "SCHEDULED"

    return {
        "status": status,
        "state": state,
        "period": (event.get("status") or {}).get("period"),
        "clock": (event.get("status") or {}).get("displayClock"),
        "detail": raw.get("detail") or raw.get("shortDetail") or raw.get("description") or "",
    }


def _team(competitor: Dict[str, Any]) -> Dict[str, Any]:
    team = competitor.get("team") or {}
    logos = team.get("logo") or ""
    if not logos and team.get("logos"):
        logos = team["logos"][0].get("href", "")
    return {
        "name": team.get("displayName") or team.get("name") or "Inconnu",
        "abbr": team.get("abbreviation") or "",
        "logo": logos,
        "score": int(float(competitor.get("score") or 0)),
        "winner": bool(competitor.get("winner")),
        "linescores": [int(float(x.get("displayValue") or x.get("value") or 0)) for x in (competitor.get("linescores") or [])],
        "record": ", ".join(
            summary.get("summary", "") for summary in (competitor.get("records") or []) if summary.get("summary")
        ),
    }


def parse_event(event: Dict[str, Any]) -> Dict[str, Any]:
    competition = (event.get("competitions") or [{}])[0]
    competitors = competition.get("competitors") or []
    home = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0] if competitors else {})
    away = next((c for c in competitors if c.get("homeAway") == "away"), competitors[-1] if competitors else {})
    info = _status(event)
    return {
        "game_id": str(event.get("id") or ""),
        "date": str(event.get("date") or "")[:10],
        "start_time": event.get("date"),
        "league": "NBA",
        "home_team": _team(home)["name"],
        "away_team": _team(away)["name"],
        "home_abbr": _team(home)["abbr"],
        "away_abbr": _team(away)["abbr"],
        "home_logo": _team(home)["logo"],
        "away_logo": _team(away)["logo"],
        "home_score": _team(home)["score"],
        "away_score": _team(away)["score"],
        "home_linescores": _team(home)["linescores"],
        "away_linescores": _team(away)["linescores"],
        "home_record": _team(home)["record"],
        "away_record": _team(away)["record"],
        "status": info["status"],
        "period": info["period"],
        "clock": info["clock"],
        "detail": info["detail"],
        "venue": (competition.get("venue") or {}).get("fullName"),
    }


def fetch_nba(days: int = 2) -> List[Dict[str, Any]]:
    """Matchs NBA du jour et des jours suivants."""
    today = date.today()
    games: List[Dict[str, Any]] = []
    for offset in range(max(1, days)):
        day = (today + timedelta(days=offset)).isoformat()
        try:
            payload = _fetch(day)
        except Exception:  # noqa: BLE001 - un jour ne doit pas bloquer les autres
            continue
        for event in payload.get("events") or []:
            games.append(parse_event(event))
    games.sort(key=lambda g: (g["date"], g.get("start_time") or ""))
    return games
