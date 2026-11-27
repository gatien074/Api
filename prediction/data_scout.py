"""Éclaireur de données : l'IA cherche et apprend toute seule.

Trois rôles :
1. **Découvrir** les compétitions et équipes depuis des sources publiques
   (GOAL API quand elle répond, ESPN en repli), sans clé supplémentaire.
2. **Reconnaître** un nom d'équipe inconnu par correspondance approximative
   dans l'annuaire découvert (plus besoin de connaître tous les alias à la main).
3. **Apprendre** des résultats récents : un incrément de statistiques (Elo,
   forme, moyennes) est appliqué aux prédictions entre deux réentraînements.

Usage :
    python -m prediction.data_scout --run
    python -m prediction.data_scout --status
"""

from __future__ import annotations

import argparse
import difflib
import json
import math
import re
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import live_service
from .stats import FormStats

ROOT = Path(__file__).resolve().parent.parent
DISCOVERED_PATH = ROOT / "data" / "discovered_teams.json"
OVERLAY_PATH = ROOT / "data" / "live_team_stats.json"
STATE_PATH = ROOT / "data" / "scout_state.json"

ESPN = "https://site.api.espn.com/apis/site/v2/sports"
SOCCER_LEAGUES = {
    "eng.1": "Premier League",
    "esp.1": "La Liga",
    "ita.1": "Serie A",
    "ger.1": "Bundesliga",
    "fra.1": "Ligue 1",
    "ned.1": "Eredivisie",
    "bel.1": "Pro League",
    "por.1": "Primeira Liga",
    "tur.1": "Süper Lig",
    "den.1": "Superliga",
    "swe.1": "Allsvenskan",
    "nor.1": "Eliteserien",
    "aut.1": "Bundesliga",
    "cze.1": "Chance Liga",
    "gre.1": "Super League",
    "cro.1": "HNL",
    "srb.1": "SuperLiga",
    "pol.1": "Ekstraklasa",
    "rou.1": "Liga I",
    "hun.1": "NB I",
    "slo.1": "PrvaLiga",
    "svk.1": "Niké liga",
    "bul.1": "efbet League",
    "uka.1": "Premier League",
    "isr.1": "Ligat ha'Al",
    "kaz.1": "Premier League",
    "aze.1": "Premier League",
    "arm.1": "Premier League",
    "geo.1": "Erovnuli Liga",
    "mlt.1": "Premier League",
    "isl.1": "Besta deild",
    "fin.1": "Veikkausliiga",
    "ltu.1": "A Lyga",
    "lva.1": "Virslīga",
    "est.1": "Meistriliiga",
    "blr.1": "Premier League",
    "mdova.1": "Super Liga",
    "lux.1": "Nationaldivision",
    "mne.1": "Prva liga",
    "bih.1": "Premier League",
    "mkd.1": "Prva liga",
    "alb.1": "Kategoria Superiore",
    "san.1": "Campionato",
    "gib.1": "Football League",
    "and.1": "Primera Divisió",
    "fro.1": "Betrideildin",
    "sco.1": "Premiership",
    "irl.1": "Premier Division",
    "uefa.champions": "Champions League",
    "uefa.europa": "Europa League",
    "uefa.conference": "Conference League",
}

_SHORTCUTS = {
    "parissantgermain": "PSG",
    "parissaintgermain": "PSG",
    "olympiquelyonnais": "Lyon",
    "olympiedemarseille": "Marseille",
    "staderennais": "Rennes",
    "stadebrestois29": "Brest",
    "losclille": "Lille",
}

_TRACKED = [
    "Ligue 1", "Premier League", "La Liga", "Bundesliga", "Serie A",
    "Champions League", "Europa League", "UEFA Europa League",
]


def norm(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", text.casefold())


def _json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _get(url: str, timeout: int = 15) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


# ---------------------------------------------------------------------------
# 1. Découverte des sources et des équipes
# ---------------------------------------------------------------------------

def discover() -> Dict[str, Any]:
    registry: Dict[str, Dict[str, Any]] = {}
    sources: Dict[str, Any] = {}

    # Source GOAL (quand le quota le permet).
    try:
        from prediction.goal_api_client import GoalAPIClient

        client = GoalAPIClient(live_service.api_key())
        leagues = client.get_leagues(limit=100)
        client.close()
        sources["goal"] = {"ok": True, "leagues": len(leagues)}
        for league in leagues:
            name = str(league.get("name") or "")
            if any(term.casefold() in name.casefold() for term in _TRACKED):
                registry.setdefault(norm(name), {"name": name, "league": name, "source": "goal"})
    except Exception as exc:  # noqa: BLE001
        sources["goal"] = {"ok": False, "error": str(exc)[:160]}

    # Source ESPN : leagues et clubs, y compris compétitions UEFA.
    found = 0
    errors = 0
    for slug, league_name in SOCCER_LEAGUES.items():
        try:
            payload = _get(f"{ESPN}/soccer/{slug}/teams")
            tiers = ((payload.get("sports") or [{}])[0].get("leagues") or [])
            teams = tiers[0].get("teams") or [] if tiers else []
        except Exception:  # noqa: BLE001
            errors += 1
            continue
        for item in teams:
            team = item.get("team") or {}
            name = team.get("displayName") or team.get("name")
            if not name:
                continue
            for alias in (name, team.get("shortDisplayName"), team.get("name")):
                if alias:
                    registry.setdefault(
                        norm(alias),
                        {
                            "name": name,
                            "league": league_name,
                            "source": "espn",
                            "logo": (team.get("logos") or [{}])[0].get("href"),
                        },
                    )
            found += 1
    sources["espn_soccer"] = {"ok": found > 0, "teams": found, "leagues_failed": errors}

    try:
        payload = _get(f"{ESPN}/basketball/nba/teams")
        tiers = ((payload.get("sports") or [{}])[0].get("leagues") or [])
        teams = tiers[0].get("teams") or [] if tiers else []
        for item in teams:
            team = item.get("team") or {}
            name = team.get("displayName")
            if name:
                registry.setdefault(norm(name), {"name": name, "league": "NBA", "source": "espn"})
        sources["espn_nba"] = {"ok": bool(teams), "teams": len(teams)}
    except Exception as exc:  # noqa: BLE001
        sources["espn_nba"] = {"ok": False, "error": str(exc)[:160]}

    # L'annuaire découvert est relié aux noms réels du modèle : c'est ce qui
    # permet de reconnaître un club jamais vu (ex. « Paris Saint Germain » → PSG).
    try:
        from .model import FootballModel
        from .teams import ALIASES

        model_names = list(FootballModel.load(str(live_service.MODEL_PATH)).team_stats)
        known_keys = {norm(team): team for team in model_names}
        for alias, canonical in ALIASES.items():
            if canonical in known_keys.values():
                entry = registry.setdefault(
                    norm(alias), {"name": canonical, "source": "alias"}
                )
                entry["canonical"] = canonical
        for entry in registry.values():
            name = entry.get("name") or ""
            if name in model_names:
                entry["canonical"] = name
                continue
            close = difflib.get_close_matches(norm(name), list(known_keys), n=1, cutoff=0.72)
            if close:
                entry["canonical"] = known_keys[close[0]]
    except Exception as exc:  # noqa: BLE001
        sources["model"] = {"ok": False, "error": str(exc)[:120]}

    _save(DISCOVERED_PATH, {"updated_at": live_service.now_iso(), "teams": registry, "sources": sources})
    return {
        "sources": sources,
        "teams_discovered": len(registry),
        "active_sources": sum(1 for value in sources.values() if value.get("ok")),
    }


# ---------------------------------------------------------------------------
# 2. Résolution autonome d'un nom inconnu
# ---------------------------------------------------------------------------

_discovered_cache: Optional[Dict[str, Any]] = None
_discovered_mtime: Optional[float] = None


def discovered() -> Dict[str, Any]:
    global _discovered_cache, _discovered_mtime
    mtime = DISCOVERED_PATH.stat().st_mtime if DISCOVERED_PATH.exists() else 0
    if _discovered_cache is None or mtime != _discovered_mtime:
        _discovered_cache = _json(DISCOVERED_PATH, {})
        _discovered_mtime = mtime
    return _discovered_cache


def resolve(name: str, available: List[str]) -> Optional[str]:
    """Trouve une équipe du modèle à partir d'un nom jamais vu."""
    if not available:
        return None
    available_set = set(available)
    shortcut = _SHORTCUTS.get(norm(name))
    if shortcut in available_set:
        return shortcut
    raw = str(name).strip()
    if raw in available_set:
        return raw
    key = norm(raw)
    registry = discovered().get("teams") or {}
    entry = registry.get(key)
    if entry:
        canonical = entry.get("canonical") or entry.get("name")
        if canonical in available_set:
            return canonical

    keys = {norm(team): team for team in available}
    if key in keys:
        return keys[key]

    candidates = list(keys) + [k for k in registry if registry[k].get("name") in available_set]
    close = difflib.get_close_matches(key, candidates, n=1, cutoff=0.78)
    if close:
        team = keys.get(close[0])
        if team:
            return team
        entry = registry.get(close[0]) or {}
        canonical = entry.get("canonical") or entry.get("name")
        if canonical in available_set:
            return canonical
    return None


# ---------------------------------------------------------------------------
# 3. Apprentissage des résultats récents
# ---------------------------------------------------------------------------

def _espn_results(days: int) -> List[Dict[str, Any]]:
    today = date.today()
    games: Dict[tuple, Dict[str, Any]] = {}
    # Les 7 compétitions suivies : 7 appels par jour maximum.
    for slug in ("eng.1", "esp.1", "ita.1", "ger.1", "fra.1", "uefa.champions", "uefa.europa"):
        for offset in range(max(1, min(days, 5))):
            day = (today - timedelta(days=offset)).strftime("%Y%m%d")
            try:
                payload = _get(f"{ESPN}/soccer/{slug}/scoreboard?dates={day}", timeout=10)
            except Exception:  # noqa: BLE001
                continue
            for event in payload.get("events") or []:
                comp = (event.get("competitions") or [{}])[0]
                if not (comp.get("status") or {}).get("type", {}).get("completed"):
                    continue
                competitors = comp.get("competitors") or []
                home = next((c for c in competitors if c.get("homeAway") == "home"), None)
                away = next((c for c in competitors if c.get("homeAway") == "away"), None)
                if not home or not away:
                    continue
                def score_value(team: dict) -> Optional[float]:
                    raw = team.get("score")
                    if isinstance(raw, dict):
                        raw = raw.get("value") if raw.get("value") is not None else raw.get("displayValue")
                    try:
                        return float(raw)
                    except (TypeError, ValueError):
                        return None

                hs, as_ = score_value(home), score_value(away)
                if hs is None or as_ is None:
                    continue
                home_name = home["team"].get("displayName") or home["team"]["name"]
                away_name = away["team"].get("displayName") or away["team"]["name"]
                key = (str(event.get("date") or "")[:10], home_name, away_name)
                games[key] = {
                    "date": key[0],
                    "league": SOCCER_LEAGUES[slug],
                    "home_team": home_name,
                    "away_team": away_name,
                    "home_score": hs,
                    "away_score": as_,
                }
    return sorted(games.values(), key=lambda g: g["date"])


def _goal_results(days: int) -> List[Dict[str, Any]]:
    try:
        from auto_predict import GOAL_LEAGUES
        from prediction.goal_api_client import GoalAPIClient

        key = live_service.api_key()
        if not key:
            return []
        client = GoalAPIClient(key)
        today = date.today()
        season = today.year if today.month >= 7 else today.year - 1
        results = []
        for name, league_id in GOAL_LEAGUES.items():
            if not league_id:
                continue
            try:
                fixtures = client.get_league_fixtures(league_id, season, status="FT")
            except Exception:  # noqa: BLE001
                continue
            cutoff = (today - timedelta(days=days)).isoformat()
            results.extend(f for f in fixtures if f["date"] >= cutoff)
        client.close()
        return results
    except Exception:  # noqa: BLE001
        return []


def learn(days: int = 10) -> Dict[str, Any]:
    """Met à jour l'incrément de statistiques à partir des derniers résultats."""
    from prediction.model import FootballModel

    if not live_service.MODEL_PATH.exists():
        raise FileNotFoundError("Modèle football absent.")
    base = FootballModel.load(str(live_service.MODEL_PATH))
    known = list(base.team_stats)
    names = {norm(team): team for team in known}

    games = _goal_results(days)
    source = "goal"
    if len(games) < 20:
        espn_games = _espn_results(days)
        source = "espn" if len(espn_games) > len(games) else source
        games = espn_games if len(espn_games) > len(games) else games

    seen: Dict[tuple, Dict[str, Any]] = {}
    for game in games:
        home = resolve(game["home_team"], known) or game["home_team"]
        away = resolve(game["away_team"], known) or game["away_team"]
        if home not in base.team_stats or away not in base.team_stats:
            continue
        seen[(game["date"], home, away)] = game | {"home_team": home, "away_team": away}

    games = sorted(seen.values(), key=lambda g: g["date"])
    per_team: Dict[str, List[Tuple[Dict[str, Any], bool]]] = {}
    for game in games:
        per_team.setdefault(game["home_team"], []).append((game, True))
        per_team.setdefault(game["away_team"], []).append((game, False))

    overlay: Dict[str, Any] = {}
    for team, played_games in per_team.items():
        stats = base.team_stats[team]
        scored, allowed = [], []
        form_points = []
        home_scored, home_allowed, away_scored, away_allowed = [], [], [], []
        elo = float(stats.elo)
        for game, is_home in played_games:
            own = game["home_score"] if is_home else game["away_score"]
            opp = game["away_score"] if is_home else game["home_score"]
            scored.append(own)
            allowed.append(opp)
            form_points.append(3 if own > opp else (1 if own == opp else 0))
            bucket_s, bucket_a = (home_scored, home_allowed) if is_home else (away_scored, away_allowed)
            bucket_s.append(own)
            bucket_a.append(opp)
            opponent = game["away_team"] if is_home else game["home_team"]
            opponent_elo = float(base.team_stats[opponent].elo)
            expected = 1 / (1 + 10 ** (-(elo - opponent_elo) / 400.0))
            actual = 1.0 if own > opp else (0.5 if own == opp else 0.0)
            elo += 20.0 * (actual - expected)

        n = len(scored)
        weight = min(n / max(stats.played, 1) * 4.0, 0.40)
        blend = lambda base_value, recent: (1 - weight) * base_value + weight * recent

        def mean(values, default):
            return sum(values) / len(values) if values else default

        overlay[team] = {
            "played": stats.played + n,
            "avg_scored": round(blend(stats.avg_scored, mean(scored, stats.avg_scored)), 3),
            "avg_conceded": round(blend(stats.avg_conceded, mean(allowed, stats.avg_conceded)), 3),
            "home_avg_scored": round(blend(stats.home_avg_scored, mean(home_scored, stats.home_avg_scored)), 3),
            "home_avg_conceded": round(blend(stats.home_avg_conceded, mean(home_allowed, stats.home_avg_conceded)), 3),
            "away_avg_scored": round(blend(stats.away_avg_scored, mean(away_scored, stats.away_avg_scored)), 3),
            "away_avg_conceded": round(blend(stats.away_avg_conceded, mean(away_allowed, stats.away_avg_conceded)), 3),
            "elo": round(elo, 2),
            "form": {
                "points": round(mean(form_points[-5:], stats.form.points if stats.form else 0), 3),
                "goals_scored": round(mean(scored[-5:], stats.form.goals_scored if stats.form else 0), 3),
                "goals_conceded": round(mean(allowed[-5:], stats.form.goals_conceded if stats.form else 0), 3),
            },
            "learned": n,
            "updated_at": live_service.now_iso(),
        }

    payload = {
        "updated_at": live_service.now_iso(),
        "source": source,
        "games": len(games),
        "teams": overlay,
    }
    _save(OVERLAY_PATH, payload)
    return {"games": len(games), "teams": len(overlay), "source": source}


# ---------------------------------------------------------------------------
# 4. Application de l'incrément au modèle
# ---------------------------------------------------------------------------

_overlay_cache: Optional[Dict[str, Any]] = None
_overlay_mtime: Optional[float] = None


def current_overlay() -> Dict[str, Any]:
    global _overlay_cache, _overlay_mtime
    mtime = OVERLAY_PATH.stat().st_mtime if OVERLAY_PATH.exists() else 0
    if _overlay_cache is None or mtime != _overlay_mtime:
        _overlay_cache = _json(OVERLAY_PATH, {})
        _overlay_mtime = mtime
    return _overlay_cache


def apply_overlay(model) -> int:
    """Injecte les statistiques apprises dans le modèle en mémoire."""
    overlay = current_overlay().get("teams") or {}
    applied = 0
    for team, values in overlay.items():
        stats = model.team_stats.get(team)
        if stats is None:
            continue
        form = FormStats(
            results=list(stats.form.results) if stats.form else [],
            points=float(values["form"]["points"]),
            goals_scored=float(values["form"]["goals_scored"]),
            goals_conceded=float(values["form"]["goals_conceded"]),
        )
        model.team_stats[team] = replace(
            stats,
            played=int(values["played"]),
            avg_scored=float(values["avg_scored"]),
            avg_conceded=float(values["avg_conceded"]),
            home_avg_scored=float(values["home_avg_scored"]),
            home_avg_conceded=float(values["home_avg_conceded"]),
            away_avg_scored=float(values["away_avg_scored"]),
            away_avg_conceded=float(values["away_avg_conceded"]),
            elo=float(values["elo"]),
            form=form,
        )
        applied += 1
    return applied


def state() -> Dict[str, Any]:
    saved = _json(STATE_PATH, {})
    overlay = current_overlay()
    discovered_data = discovered()
    return {
        "last_run_at": saved.get("last_run_at"),
        "last_report": saved.get("last_report"),
        "teams_discovered": len(discovered_data.get("teams") or {}),
        "sources": discovered_data.get("sources") or {},
        "learned_games": overlay.get("games", 0),
        "learned_teams": len(overlay.get("teams") or {}),
        "learned_at": overlay.get("updated_at"),
    }


def run(days: int = 10) -> Dict[str, Any]:
    report = {"ok": True, "discovery": discover(), "learning": learn(days)}
    report["ok"] = report["discovery"]["active_sources"] > 0
    _save(
        STATE_PATH,
        {"last_run_at": live_service.now_iso(), "last_report": report},
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Éclaireur de données autonome.")
    parser.add_argument("--run", action="store_true", help="Découvre et apprend.")
    parser.add_argument("--discover", action="store_true", help="Découvre seulement.")
    parser.add_argument("--status", action="store_true", help="État local.")
    parser.add_argument("--days", type=int, default=10)
    args = parser.parse_args()
    if args.status:
        print(json.dumps(state(), ensure_ascii=False, indent=2))
    elif args.discover:
        print(json.dumps(discover(), ensure_ascii=False, indent=2))
    elif args.run:
        print(json.dumps(run(args.days), ensure_ascii=False, indent=2))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
