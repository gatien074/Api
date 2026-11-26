"""Chargement des matchs depuis un fichier CSV."""

from datetime import date
from typing import Any, Dict, List

import pandas as pd


def load_teams(path: str) -> dict:
    """Charge l'annuaire des équipes (nom, championnat, Elo de départ)."""
    df = pd.read_csv(path)
    teams = {}
    for _, row in df.iterrows():
        name = str(row["team"])
        teams[name] = {
            "league": str(row.get("league") or "Inconnu"),
            "elo": float(row.get("elo") or 1500.0),
        }
    return teams


def load_matches(path: str) -> List[Dict[str, Any]]:
    """Charge un fichier CSV de matchs dans une liste de dictionnaires."""
    df = pd.read_csv(path, parse_dates=["date"])
    matches: List[Dict[str, Any]] = []
    for _, row in df.iterrows():
        d = row["date"]
        if hasattr(d, "date") and not isinstance(d, date):
            d = d.date()
        matches.append(
            {
                "date": d,
                "league": str(row.get("league") or "Inconnu"),
                "home_team": str(row["home_team"]),
                "away_team": str(row["away_team"]),
                "home_score": float(row["home_score"]),
                "away_score": float(row["away_score"]),
            }
        )
    return matches
