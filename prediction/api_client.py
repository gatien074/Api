"""Client API pour récupérer les données de matchs de football.

L'API nécessite une clé API. La clé peut être passée via l'argument
`api_key` ou via la variable d'environnement `FOOTBALL_API_KEY` /
`APISPORTS_API_KEY`.

Deux méthodes d'authentification sont supportées :
- En-tête `x-apisports-key` (clé API-Sports, recommandé)
- En-tête `x-rapidapi-key` (legacy RapidAPI, obsolète)

Exemple d'usage :
    client = FootballAPIClient(api_key="VOTRE_CLE")
    matchs = client.get_finished_fixtures(seasons=[2025])
"""

import os
from typing import Any, Dict, List, Optional

import requests

BASE_URL = "https://v3.football.api-sports.io"
TIMEOUT = 30


class FootballAPIClient:
    def __init__(self, api_key: Optional[str] = None, base_url: str = BASE_URL) -> None:
        self.api_key = api_key or os.environ.get("APISPORTS_API_KEY") or os.environ.get("FOOTBALL_API_KEY") or ""
        self.base_url = base_url

    def is_configured(self) -> bool:
        return bool(self.api_key.strip())

    def _headers(self) -> Dict[str, str]:
        return {
            "x-apisports-key": self.api_key,
            "Accept": "application/json",
        }

    def get_fixtures_by_season(self, season: int, status: str = "FT", league_id: int = None) -> List[Dict[str, Any]]:
        """Récupère tous les matchs terminés d'une saison (par championnat)."""
        if league_id is None:
            # Par defaut : Ligue 1 (61) pour la France
            league_id = 61
        return self.get_league_fixtures(league_id, season, status=status)

    def get_league_fixtures(self, league_id: int, season: int, status: str = "FT") -> List[Dict[str, Any]]:
        """Récupère les matchs terminés d'une ligue pour une saison donnée."""
        url = f"{self.base_url}/fixtures"
        params = {"league": int(league_id), "season": int(season)}
        if status:
            params["status"] = status
        response = requests.get(url, headers=self._headers(), params=params, timeout=TIMEOUT)
        response.raise_for_status()
        data = response.json()
        results = data.get("response") or []
        return [fx for fx in (self._parse_fixture(r) for r in results) if fx is not None]

    def get_upcoming_fixtures(self, league_id: int, from_date: str, to_date: str, season: int = None) -> List[Dict[str, Any]]:
        """Récupère les matchs à venir d'une ligue entre deux dates (YYYY-MM-DD)."""
        url = f"{self.base_url}/fixtures"
        params = {
            "league": int(league_id),
            "from": from_date,
            "to": to_date,
            "status": "NS",  # Not Started
        }
        if season:
            params["season"] = int(season)
        response = requests.get(url, headers=self._headers(), params=params, timeout=TIMEOUT)
        response.raise_for_status()
        data = response.json()
        results = data.get("response") or []
        return [fx for fx in (self._parse_upcoming(r) for r in results) if fx is not None]

    @staticmethod
    def _parse_upcoming(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Parse un match à venir (sans score)."""
        fixture = raw.get("fixture") or {}
        home_team_info = raw.get("teams") or {}
        home = (home_team_info.get("home") or {}).get("name") or "Inconnu"
        away = (home_team_info.get("away") or {}).get("name") or "Inconnu"
        date = fixture.get("date") or ""
        return {
            "date": str(date)[:10],
            "league": (raw.get("league") or {}).get("name") or "Inconnu",
            "home_team": home,
            "away_team": away,
            "home_score": None,
            "away_score": None,
        }

    @staticmethod
    def _parse_fixture(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        fixture = raw.get("fixture") or {}
        status = fixture.get("status") or {}
        short = status.get("short")
        if short != "FT":
            if short is None:
                pass
            else:
                return None
        score = raw.get("score") or {}
        fulltime = score.get("fulltime") or {}
        home_team_info = raw.get("teams") or {}
        home = (home_team_info.get("home") or {}).get("name") or "Inconnu"
        away = (home_team_info.get("away") or {}).get("name") or "Inconnu"
        date = fixture.get("date") or ""
        return {
            "date": str(date)[:10],
            "league": (raw.get("league") or {}).get("name") or "Inconnu",
            "home_team": home,
            "away_team": away,
            "home_score": float(fulltime.get("home") or 0),
            "away_score": float(fulltime.get("away") or 0),
        }
