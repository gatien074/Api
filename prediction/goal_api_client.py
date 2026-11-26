"""Client GOAL API pour les résultats et calendriers de football.

Le package ``goal-api`` doit être installé et la clé doit être fournie via
la variable d'environnement ``GOAL_API_KEY`` ou l'argument ``api_key``.
"""

import os
import re
import unicodedata
from typing import Any, Dict, List, Optional

from goal_api import GoalAPI

FINISHED_STATUSES = {"FINISHED", "FT", "AET", "PEN"}


class GoalAPIClient:
    """Adaptateur GOAL API qui retourne le format de match du projet."""

    def __init__(self, api_key: Optional[str] = None) -> None:
        self.api_key = api_key or os.environ.get("GOAL_API_KEY") or ""
        self._client: Optional[GoalAPI] = None

    def is_configured(self) -> bool:
        return bool(self.api_key.strip())

    def _get_client(self) -> GoalAPI:
        if self._client is None:
            if not self.is_configured():
                raise ValueError("Clé GOAL API manquante. Utilise --api-key ou GOAL_API_KEY.")
            self._client = GoalAPI(api_key=self.api_key)
        return self._client

    def _list_all_fixtures(self, params: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Charge toutes les pages de l'endpoint /fixtures."""
        client = self._get_client()
        return list(
            client.paginate(
                lambda **page: client.fixtures.list(**params, **page),
                page_size=100,
            )
        )

    def get_leagues(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Liste les championnats disponibles."""
        return self._get_client().leagues.list(limit=limit).get("data", [])

    @staticmethod
    def _name_key(value: str) -> str:
        normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^a-z0-9]", "", normalized.lower())

    def find_league_id(self, league_name: str) -> str:
        """Recherche l'identifiant GOAL API exact d'un championnat.

        Utile pour les compétitions UEFA, dont les identifiants internes ne
        sont pas numériques et peuvent évoluer.
        """
        target = self._name_key(league_name)
        client = self._get_client()
        for league in client.paginate(lambda **page: client.leagues.list(**page), page_size=100):
            if self._name_key(str(league.get("name") or "")) == target:
                return str(league["id"])
        raise LookupError(f"Championnat GOAL API introuvable : {league_name}")

    def get_league_fixtures(
        self,
        league_id: str,
        season: int,
        status: str = "FINISHED",
    ) -> List[Dict[str, Any]]:
        """Récupère les matchs d'une saison, terminés par défaut.

        La saison est exprimée par son année de début : ``2026`` représente
        la saison 2026/2027.
        """
        raw = self._list_all_fixtures(
            {
                "leagueId": league_id,
                "from": f"{season}-08-01",
                "to": f"{season + 1}-07-31",
                "status": "FINISHED" if status in {"FT", "FINISHED"} else status,
            }
        )
        return self._parse_fixtures(raw)

    def get_upcoming_fixtures(
        self,
        league_id: str,
        from_date: str,
        to_date: str,
        season: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Récupère les matchs programmés dans l'intervalle demandé."""
        raw = self._list_all_fixtures(
            {
                "leagueId": league_id,
                "from": from_date,
                "to": to_date,
                "status": "SCHEDULED",
            }
        )
        return self._parse_upcoming(raw)

    def get_fixtures_by_date(self, date_str: str) -> List[Dict[str, Any]]:
        """Récupère les matchs programmés pour une date donnée."""
        response = self._get_client().fixtures.by_date(date_str)
        return self._parse_upcoming(response.get("data", []))

    @staticmethod
    def _parse_fixtures(raw_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Convertit les matchs terminés de GOAL API au format interne."""
        matches = []
        for raw in raw_list:
            if raw.get("matchStatus", "") not in FINISHED_STATUSES:
                continue
            matches.append(
                {
                    "date": str(raw.get("matchDate") or "")[:10],
                    "league": raw.get("leagueName") or "Inconnu",
                    "home_team": raw.get("homeTeamName") or "Inconnu",
                    "away_team": raw.get("awayTeamName") or "Inconnu",
                    "home_score": float(raw.get("homeTeamScore") or raw.get("homeTeamFtScore") or 0),
                    "away_score": float(raw.get("awayTeamScore") or raw.get("awayTeamFtScore") or 0),
                }
            )
        return matches

    @staticmethod
    def _parse_upcoming(raw_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Convertit les matchs programmés de GOAL API au format interne."""
        return [
            {
                "date": str(raw.get("matchDate") or "")[:10],
                "league": raw.get("leagueName") or "Inconnu",
                "home_team": raw.get("homeTeamName") or "Inconnu",
                "away_team": raw.get("awayTeamName") or "Inconnu",
                "home_score": None,
                "away_score": None,
            }
            for raw in raw_list
        ]

    def close(self) -> None:
        """Ferme le client HTTP."""
        if self._client is not None:
            self._client.close()
            self._client = None
