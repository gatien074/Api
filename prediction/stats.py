"""Calcul des statistiques d'équipe (forme, moyennes, Elo) à partir des matchs."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .elo import DEFAULT_RATING

FORM_LIMIT = 5


@dataclass
class FormStats:
    """Statistiques de forme : les N derniers matchs d'un joueur d'équipe."""

    results: List[Dict[str, Any]] = field(default_factory=list)
    points: float = 0.0
    goals_scored: float = 0.0
    goals_conceded: float = 0.0

    @classmethod
    def empty(cls) -> "FormStats":
        return cls(results=[])

    def finalize(self) -> "FormStats":
        n = len(self.results)
        if n > 0:
            self.points = sum(r["points"] for r in self.results) / n
            self.goals_scored = sum(r["scored"] for r in self.results) / n
            self.goals_conceded = sum(r["conceded"] for r in self.results) / n
        else:
            self.points = 0.0
            self.goals_scored = 0.0
            self.goals_conceded = 0.0
        return self


@dataclass
class TeamStats:
    """Toutes les statistiques pertinentes pour un match donné."""

    team: str
    league: str
    played: int = 0
    wins: int = 0
    draws: int = 0
    losses: int = 0
    points: float = 0.0
    goals_for: float = 0.0
    goals_against: float = 0.0
    avg_scored: float = 0.0
    avg_conceded: float = 0.0
    home_played: int = 0
    home_avg_scored: float = 0.0
    home_avg_conceded: float = 0.0
    away_played: int = 0
    away_avg_scored: float = 0.0
    away_avg_conceded: float = 0.0
    elo: float = DEFAULT_RATING
    form: Optional[FormStats] = None


def compute_aggregates(team: str, matches_before: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Calcule les statistiques globales d'une équipe sur une liste de matchs."""
    played = wins = draws = losses = 0
    goals_for = 0
    goals_against = 0
    league = "Inconnu"

    for m in matches_before:
        if team != m["home_team"] and team != m["away_team"]:
            continue
        league = m["league"]
        if m["home_team"] == team:
            scored, conceded = m["home_score"], m["away_score"]
        else:
            scored, conceded = m["away_score"], m["home_score"]
        played += 1
        goals_for += scored
        goals_against += conceded
        if scored > conceded:
            wins += 1
        elif scored == conceded:
            draws += 1
        else:
            losses += 1

    return {
        "played": played,
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "points": float(wins * 3 + draws),
        "goals_for": float(goals_for),
        "goals_against": float(goals_against),
        "avg_scored": float(goals_for / played) if played > 0 else 0.0,
        "avg_conceded": float(goals_against / played) if played > 0 else 0.0,
        "league": league,
    }


def compute_form(team: str, matches_before: List[Dict[str, Any]], limit: int = FORM_LIMIT) -> FormStats:
    """Forme de l'équipe : les `limit` derniers matchs (les plus récents en premier)."""
    team_matches = []
    for m in matches_before:
        if team != m["home_team"] and team != m["away_team"]:
            continue
        is_home = m["home_team"] == team
        scored = m["home_score"] if is_home else m["away_score"]
        conceded = m["away_score"] if is_home else m["home_score"]
        points = 3 if scored > conceded else (1 if scored == conceded else 0)
        team_matches.append(
            {
                "date": m["date"],
                "opponent": m["away_team"] if is_home else m["home_team"],
                "scored": scored,
                "conceded": conceded,
                "points": points,
                "home": is_home,
            }
        )

    team_matches.sort(key=lambda x: x["date"], reverse=True)
    recent = team_matches[:limit]
    form = FormStats(results=recent)
    form.finalize()
    return form


def compute_venue_aggregates(team: str, matches_before: List[Dict[str, Any]]) -> Dict[str, float]:
    """Calcule les moyennes séparées à domicile et à l'extérieur."""
    home_played = away_played = 0
    home_scored = home_conceded = 0.0
    away_scored = away_conceded = 0.0

    for match in matches_before:
        if match["home_team"] == team:
            home_played += 1
            home_scored += match["home_score"]
            home_conceded += match["away_score"]
        elif match["away_team"] == team:
            away_played += 1
            away_scored += match["away_score"]
            away_conceded += match["home_score"]

    return {
        "home_played": home_played,
        "home_avg_scored": home_scored / home_played if home_played else 0.0,
        "home_avg_conceded": home_conceded / home_played if home_played else 0.0,
        "away_played": away_played,
        "away_avg_scored": away_scored / away_played if away_played else 0.0,
        "away_avg_conceded": away_conceded / away_played if away_played else 0.0,
    }


def compute_team_stats(
    team: str,
    matches_before: List[Dict[str, Any]],
    league: str = "Inconnu",
    elo: float = DEFAULT_RATING,
) -> TeamStats:
    """Statistiques complètes d'une équipe sur une période donnée."""
    agg = compute_aggregates(team, matches_before)
    venue = compute_venue_aggregates(team, matches_before)
    stats = TeamStats(
        team=team,
        league=agg.get("league") or league,
        played=agg["played"],
        wins=agg["wins"],
        draws=agg["draws"],
        losses=agg["losses"],
        points=agg["points"],
        goals_for=agg["goals_for"],
        goals_against=agg["goals_against"],
        avg_scored=agg["avg_scored"],
        avg_conceded=agg["avg_conceded"],
        home_played=venue["home_played"],
        home_avg_scored=venue["home_avg_scored"],
        home_avg_conceded=venue["home_avg_conceded"],
        away_played=venue["away_played"],
        away_avg_scored=venue["away_avg_scored"],
        away_avg_conceded=venue["away_avg_conceded"],
        elo=float(elo),
        form=compute_form(team, matches_before),
    )
    if stats.form is None:
        stats.form = FormStats.empty()
    return stats
