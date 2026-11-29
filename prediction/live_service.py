"""Mise à jour automatique des pronostics quand les données changent.

Le service interroge l'API GOAL, compare une empreinte des matchs programmés
avec celle de la dernière sauvegarde, et ne recalcule les prédictions que si
quelque chose a bougé (nouveau match, chang de date, équipe, championnat ou
nouveau modèle entraîné). Chaque modification est journalisée pour l'interface.

Usage :
    python -m prediction.live_service --once          # une vérification
    python -m prediction.live_service --status        # état sans appel API
    python -m prediction.live_service --loop          # toutes les 60 minutes
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import threading
import time
from datetime import date, datetime, timedelta, timezone, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
LIVE_PATH = ROOT / "predictions_live.json"
TODAY_PATH = ROOT / "predictions_today.json"
MODEL_PATH = ROOT / "models" / "model.joblib"

LEAGUES = [
    "Ligue 1",
    "Premier League",
    "La Liga",
    "Bundesliga",
    "Serie A",
    "Champions League",
    "UEFA Europa League",
]

DEFAULT_DAYS = 14
MAX_ARCHIVED = 250
MAX_HISTORY = 400

_LOCK = threading.Lock()


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def api_key() -> str:
    """Lit la clé depuis l'environnement, puis du registre Windows utilisateur.

    La clé n'est jamais écrite dans un fichier du projet.
    """
    key = os.environ.get("GOAL_API_KEY", "").strip()
    if key:
        return key
    if os.name == "nt":
        try:
            result = subprocess.run(
                ["reg", "query", r"HKCU\Environment", "/v", "GOAL_API_KEY"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            for line in result.stdout.splitlines():
                if "GOAL_API_KEY" in line:
                    parts = line.strip().split()
                    if len(parts) >= 3:
                        return parts[-1].strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return ""


def model_signature() -> str:
    """Empreinte légère du modèle : un réentraînement la fait changer."""
    if not MODEL_PATH.exists():
        return "missing"
    stat = MODEL_PATH.stat()
    return f"{stat.st_mtime_ns}:{stat.st_size}"


def empty_store() -> Dict[str, Any]:
    return {
        "schema": 1,
        "generated_at": None,
        "last_check_at": None,
        "revision": 0,
        "window": {"days": DEFAULT_DAYS, "from": None, "to": None},
        "signature": None,
        "model_signature": None,
        "matches": [],
        "history": [],
        "last_report": None,
        "live": [],
        "live_signature": None,
        "live_updated_at": None,
        "live_check_at": None,
        "live_error": None,
        "nba": [],
        "nba_signature": None,
        "nba_updated_at": None,
        "nba_error": None,
    }


def load_store() -> Dict[str, Any]:
    if not LIVE_PATH.exists():
        store = empty_store()
        # Compatibilité : ancienne interface / ancienne automatisation.
        if TODAY_PATH.exists():
            try:
                legacy = json.loads(TODAY_PATH.read_text(encoding="utf-8"))
                matches = legacy if isinstance(legacy, list) else legacy.get("matches", [])
                if matches:
                    store["matches"] = matches
                    store["generated_at"] = "importé"
            except (OSError, ValueError):
                pass
        return store

    try:
        payload = json.loads(LIVE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty_store()

    store = empty_store()
    store.update({k: v for k, v in payload.items() if k in store})
    if not isinstance(store.get("matches"), list):
        store["matches"] = []
    if not isinstance(store.get("history"), list):
        store["history"] = []
    return store


def save_store(store: Dict[str, Any], write_today: bool = True) -> None:
    LIVE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = LIVE_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, LIVE_PATH)

    if not write_today:
        return
    # Le fichier historique reste valable pour les anciens scripts.
    today = date.today().isoformat()
    todays = [m for m in store["matches"] if m.get("date") == today and not m.get("archived")]
    if todays:
        tmp_today = TODAY_PATH.with_suffix(".json.tmp")
        tmp_today.write_text(json.dumps(todays, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_today, TODAY_PATH)


def fetch_fixtures(days: int) -> List[Dict[str, Any]]:
    """Récupère les matchs programmés sur les 7 compétitions."""
    from prediction.goal_api_client import GoalAPIClient

    key = api_key()
    if not key:
        raise RuntimeError(
            "Clé GOAL_API_KEY absente. Configure-la avec "
            "[Environment]::SetEnvironmentVariable('GOAL_API_KEY', 'TA_CLE', 'User')"
        )

    client = GoalAPIClient(key)
    today = date.today()
    from_str = today.strftime("%Y-%m-%d")
    to_str = (today + timedelta(days=days)).strftime("%Y-%m-%d")
    fixtures: List[Dict[str, Any]] = []
    try:
        for name in LEAGUES:
            league_id = GOAL_IDS.get(name)
            if not league_id:
                league_id = client.find_league_id(name)
                GOAL_IDS[name] = league_id
            try:
                found = client.get_upcoming_fixtures(league_id, from_str, to_str)
            except Exception as exc:  # une compétition ne doit pas bloquer les autres
                print(f"[live] {name} : {exc}")
                continue
            fixtures.extend(found)
    finally:
        client.close()
    return fixtures


# Identifiants stables ; l'Europa League est résolue dynamiquement au premier appel.
GOAL_IDS: Dict[str, Optional[str]] = {
    "Ligue 1": "cmr77dvqg007crx06q1kaceyo",
    "Premier League": "cmr77dvkr005nrx06lp7rvp49",
    "La Liga": "cmr77dvnt006nrx063v3w622e",
    "Bundesliga": "cmr77dvgm0002rx06rt2uqxii",
    "Serie A": "cmr77dvpd006yrx06zig7907g",
    "Champions League": "cmr77dw3900f5rx06j05wgzv4",
    "UEFA Europa League": None,
}


def match_key(match: Dict[str, Any]) -> Tuple[str, str, str]:
    return (
        str(match.get("date") or ""),
        str(match.get("home_team") or ""),
        str(match.get("away_team") or ""),
    )


def signature(fixtures: List[Dict[str, Any]], model_sig: str, days: int) -> str:
    """Empreinte déterministe de tout ce qui peut changer une prédiction."""
    payload = {
        "model": model_sig,
        "days": days,
        "fixtures": sorted(
            (
                str(f.get("date") or ""),
                str(f.get("league") or ""),
                str(f.get("home_team") or ""),
                str(f.get("away_team") or ""),
            )
            for f in fixtures
        ),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:20]


def _round(value: Any, digits: int = 4) -> Any:
    return round(float(value), digits) if isinstance(value, (int, float)) else value


def compare_predictions(before: Dict[str, Any], after: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Liste des champs qui ont réellement changé entre deux révisions."""
    fields = [
        ("expected_home_goals", "Buts attendus domicile"),
        ("expected_away_goals", "Buts attendus extérieur"),
        ("home_win", "Probabilité victoire domicile"),
        ("draw", "Probabilité match nul"),
        ("away_win", "Probabilité victoire extérieur"),
        ("predicted_outcome", "Résultat prédit"),
        ("conditional_score", "Score conditionnel"),
        ("confidence_score", "Confiance des données"),
        ("data_coverage", "Couverture des données"),
    ]
    changes = []
    for field, label in fields:
        old = before.get(field)
        new = after.get(field)
        old, new = _round(old), _round(new)
        if old != new:
            changes.append(
                {
                    "field": field,
                    "label": label,
                    "before": old,
                    "after": new,
                }
            )

    for side in ("home_stats", "away_stats"):
        old_stats = before.get(side) or {}
        new_stats = after.get(side) or {}
        for field, label in (
            ("elo", "Classement Elo"),
            ("played", "Matchs joués"),
            ("avg_scored", "Buts marqués / match"),
            ("avg_conceded", "Buts encaissés / match"),
        ):
            old, new = _round(old_stats.get(field)), _round(new_stats.get(field))
            if old != new:
                changes.append(
                    {
                        "field": f"{side}.{field}",
                        "label": f"{'Domicile' if side == 'home_stats' else 'Extérieur'} — {label}",
                        "before": old,
                        "after": new,
                    }
                )
    return changes


def compute(fixtures: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    from prediction.model import FootballModel
    from prediction.teams import resolve_team

    if not MODEL_PATH.exists():
        raise FileNotFoundError(
            "Modèle introuvable. Lance d'abord : python train_goal.py --seasons auto"
        )
    from prediction import data_scout

    model = FootballModel.load(str(MODEL_PATH))
    data_scout.apply_overlay(model)
    names = list(model.team_stats)
    results: List[Dict[str, Any]] = []

    for fixture in fixtures:
        home = resolve_team(fixture["home_team"], names)
        away = resolve_team(fixture["away_team"], names)
        try:
            prediction = model.predict_match(
                home,
                away,
                league=fixture["league"],
                allow_estimated_teams=True,
            )
        except Exception as exc:
            print(f"[live] prédiction ignorée {home} vs {away} : {exc}")
            continue
        prediction["date"] = fixture["date"]
        prediction["league"] = fixture["league"]
        prediction["actual_score"] = None
        prediction["updated_at"] = now_iso()
        results.append(prediction)
    return results


def refresh(days: int = DEFAULT_DAYS) -> Dict[str, Any]:
    """Vérifie l'API et ne réécrit les pronostics que si les données ont changé."""
    with _LOCK:
        store = load_store()
        checked_at = now_iso()
        try:
            fixtures = fetch_fixtures(days)
        except Exception as exc:  # noqa: BLE001 - on conserve la dernière version
            report = {
                "ok": False,
                "checked_at": checked_at,
                "changed": False,
                "error": str(exc),
                "count": len(store["matches"]),
            }
            store["last_check_at"] = checked_at
            store["last_report"] = report
            save_store(store)
            return report

        model_sig = model_signature()
        new_signature = signature(fixtures, model_sig, days)
        changed = new_signature != store.get("signature")

        if not changed:
            report = {
                "ok": True,
                "checked_at": checked_at,
                "changed": False,
                "reason": "aucun changement détecté",
                "count": len(store["matches"]),
                "generated_at": store.get("generated_at"),
                "revision": store.get("revision", 0),
            }
            # Rien n'a changé : on ne réécrit pas le fichier, pour éviter
            # d'écraser une mise à jour faite par un autre processus.
            return report

        try:
            predictions = compute(fixtures)
        except Exception as exc:  # noqa: BLE001
            report = {
                "ok": False,
                "checked_at": checked_at,
                "changed": False,
                "error": str(exc),
                "count": len(store["matches"]),
            }
            store["last_check_at"] = checked_at
            store["last_report"] = report
            save_store(store)
            return report

        previous = {match_key(m): m for m in store["matches"]}
        current = {match_key(p): p for p in predictions}
        now = now_iso()
        events: List[Dict[str, Any]] = []

        for key, match in current.items():
            old = previous.get(key)
            if old is None:
                match["revision"] = 1
                events.append(
                    {
                        "at": now,
                        "date": match["date"],
                        "home": match["home_team"],
                        "away": match["away_team"],
                        "league": match.get("league"),
                        "type": "nouveau",
                        "changes": [],
                    }
                )
            else:
                match["revision"] = int(old.get("revision") or 1) + 1
                diff = compare_predictions(old, match)
                if diff:
                    events.append(
                        {
                            "at": now,
                            "date": match["date"],
                            "home": match["home_team"],
                            "away": match["away_team"],
                            "league": match.get("league"),
                            "type": "révision",
                            "changes": diff,
                        }
                    )

        # Les matchs qui ne sont plus programmés restent consultables,
        # marqués comme archivés (ils gardent leur dernière prédiction).
        archived: List[Dict[str, Any]] = []
        for key, match in previous.items():
            if key in current:
                continue
            copy = dict(match)
            copy["archived"] = True
            archived.append(copy)
        archived.sort(key=lambda m: str(m.get("date") or ""), reverse=True)
        archived = archived[:MAX_ARCHIVED]

        today = date.today()
        store["matches"] = predictions + archived
        # Les matchs terminés du jour même ne doivent pas rester affichés comme actifs.
        for match in store["matches"]:
            day = str(match.get("date") or "")
            if match.get("archived") or not day:
                continue
            try:
                if datetime.strptime(day, "%Y-%m-%d").date() < today:
                    match["archived"] = True
            except ValueError:
                pass

        history = events + list(store.get("history") or [])
        store["history"] = history[:MAX_HISTORY]
        store["revision"] = int(store.get("revision") or 0) + 1
        store["generated_at"] = now
        store["last_check_at"] = now
        store["signature"] = new_signature
        store["model_signature"] = model_sig
        store["window"] = {
            "days": days,
            "from": today.strftime("%Y-%m-%d"),
            "to": (today + timedelta(days=days)).strftime("%Y-%m-%d"),
        }
        report = {
            "ok": True,
            "checked_at": now,
            "changed": True,
            "reason": "données ou modèle modifiés",
            "count": len(predictions),
            "new_matches": sum(1 for e in events if e["type"] == "nouveau"),
            "revised_matches": sum(1 for e in events if e["type"] == "révision"),
            "generated_at": now,
            "revision": store["revision"],
        }
        store["last_report"] = report
        save_store(store)
        return report


def live_signature(fixtures: List[Dict[str, Any]]) -> str:
    payload = [
        (
            str(f.get("fixture_id") or ""),
            int(f.get("minute") or 0),
            int(f.get("home_score") or 0),
            int(f.get("away_score") or 0),
            str(f.get("status") or ""),
            len(f.get("events") or []),
        )
        for f in fixtures
    ]
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:20]


LIVE_MAX_AGE_MINUTES = 5


def expire_live(store: Dict[str, Any], minutes: int = LIVE_MAX_AGE_MINUTES) -> int:
    """Retire les matchs dont le flux n'a plus donné de nouvelles depuis trop longtemps.

    Quand l'API est momentanément indisponible, on ne peut pas savoir si un
    match est terminé : après 5 minutes sans mise à jour, on le sort du direct
    plutôt que d'afficher un score figé.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    kept, expired = [], []
    for match in list(store.get("live") or []):
        stamp = (match.get("live") or {}).get("updated_at")
        try:
            moment = datetime.fromisoformat(str(stamp)).astimezone(timezone.utc)
        except (TypeError, ValueError):
            moment = None
        if moment is not None and moment < cutoff:
            expired.append(match)
        else:
            kept.append(match)
    if expired:
        store["live"] = kept
        store["live_signature"] = None
        store["history"] = [
            {
                "at": now_iso(),
                "date": match.get("date"),
                "home": match.get("home_team"),
                "away": match.get("away_team"),
                "league": match.get("league"),
                "type": "flux direct expiré",
                "changes": [],
            }
            for match in expired
        ] + list(store.get("history") or [])
        store["history"] = store["history"][:MAX_HISTORY]
    return len(expired)


def refresh_live() -> Dict[str, Any]:
    """Met à jour les matchs en direct et leurs probabilités recalculées."""
    from prediction import inplay, live_feed

    with _LOCK:
        store = load_store()
        expire_live(store)
        checked_at = now_iso()
        try:
            fixtures = live_feed.fetch_live()
        except Exception as exc:  # noqa: BLE001
            store["live_check_at"] = checked_at
            store["live_error"] = str(exc)
            save_store(store, write_today=False)
            return {"ok": False, "checked_at": checked_at, "error": str(exc), "count": 0}

        new_signature = live_signature(fixtures)
        previous_list = list(store.get("live") or [])
        previous = {
            str(p.get("fixture_id") or ""): p for p in previous_list if p.get("fixture_id")
        }
        current_ids = {str(f.get("fixture_id") or "") for f in fixtures}

        if new_signature == store.get("live_signature") and previous_list:
            # Score inchangé : on horodate seulement la présence du match pour
            # qu'il ne soit pas considéré comme un flux figé. On relit le
            # fichier juste avant d'écrire pour ne pas écraser une autre maj.
            fresh = load_store()
            fresh["live_check_at"] = checked_at
            fresh["live_error"] = None
            for item in fresh.get("live") or []:
                live = item.get("live") or {}
                live["updated_at"] = checked_at
            save_store(fresh, write_today=False)
            return {
                "ok": True,
                "checked_at": checked_at,
                "changed": False,
                "count": len(previous_list),
                "reason": "aucun changement en direct",
            }

        try:
            predictions = inplay.build_live_predictions(fixtures, previous)
        except Exception as exc:  # noqa: BLE001
            store["live_check_at"] = checked_at
            store["live_error"] = str(exc)
            save_store(store, write_today=False)
            return {"ok": False, "checked_at": checked_at, "error": str(exc), "count": 0}

        events = []
        for fid, old in previous.items():
            if fid in current_ids:
                continue
            live_old = old.get("live") or {}
            score = live_old.get("score") or []
            for stored in store["matches"]:
                if (
                    stored.get("date") == old.get("date")
                    and stored.get("home_team") == old.get("home_team")
                    and stored.get("away_team") == old.get("away_team")
                ):
                    stored["finished"] = True
                    if len(score) == 2:
                        stored["actual_score"] = f"{int(score[0])}-{int(score[1])}"
            events.append(
                {
                    "at": now_iso(),
                    "date": old.get("date"),
                    "home": old.get("home_team"),
                    "away": old.get("away_team"),
                    "league": old.get("league"),
                    "type": "match terminé",
                    "changes": [
                        {
                            "label": "Score final",
                            "before": "-",
                            "after": "-".join(str(v) for v in score),
                        }
                    ],
                }
            )

        for prediction in predictions:
            live = prediction.get("live") or {}
            fid = str(prediction.get("fixture_id") or "")
            old = previous.get(fid)
            if not old:
                events.append(
                    {
                        "at": now_iso(),
                        "date": prediction.get("date"),
                        "home": prediction.get("home_team"),
                        "away": prediction.get("away_team"),
                        "league": prediction.get("league"),
                        "type": "entrée en direct",
                        "changes": [],
                    }
                )
                continue
            old_live = old.get("live") or {}
            old_score = old_live.get("score")
            new_score = live.get("score")
            if old_score != new_score and new_score:
                events.append(
                    {
                        "at": now_iso(),
                        "date": prediction.get("date"),
                        "home": prediction.get("home_team"),
                        "away": prediction.get("away_team"),
                        "league": prediction.get("league"),
                        "type": "but en direct",
                        "changes": [
                            {
                                "label": "Score",
                                "before": "-".join(str(v) for v in old_score or [0, 0]),
                                "after": "-".join(str(v) for v in new_score),
                            }
                        ],
                    }
                )

        store["live"] = predictions
        store["live_signature"] = new_signature
        store["live_updated_at"] = now_iso()
        store["live_check_at"] = checked_at
        store["live_error"] = None
        if events:
            store["history"] = (events + list(store.get("history") or []))[:MAX_HISTORY]
        save_store(store, write_today=False)
        return {
            "ok": True,
            "checked_at": checked_at,
            "changed": True,
            "count": len(predictions),
            "events": len(events),
            "live_updated_at": store["live_updated_at"],
        }


def live_matches() -> List[Dict[str, Any]]:
    return list(load_store().get("live") or [])


def refresh_nba(days: int = 2) -> Dict[str, Any]:
    """Met à jour les matchs NBA (ESPN, sans lien avec le modèle football)."""
    from prediction import nba_feed

    with _LOCK:
        store = load_store()
        checked_at = now_iso()
        try:
            games = nba_feed.fetch_nba(days)
        except Exception as exc:  # noqa: BLE001
            store["nba_error"] = str(exc)
            save_store(store, write_today=False)
            return {"ok": False, "checked_at": checked_at, "error": str(exc), "count": 0}

        from prediction import nba_model

        try:
            for game in games:
                prediction = nba_model.predict_game(game["home_team"], game["away_team"])
                game["prediction"] = (
                    nba_model.update_live(prediction, game)
                    if game.get("status") == "LIVE"
                    else prediction
                )
        except Exception as exc:  # noqa: BLE001 - prédictions optionnelles
            for game in games:
                game["prediction"] = None
            print(f"[nba] prédictions indisponibles : {exc}")

        model_stamp = nba_model.MODEL_PATH.stat().st_mtime_ns if nba_model.MODEL_PATH.exists() else 0
        signature_payload = [
            (
                g.get("game_id"),
                g.get("status"),
                g.get("home_score"),
                g.get("away_score"),
                g.get("period"),
                g.get("clock"),
            )
            for g in games
        ] + [["modèle", model_stamp]]
        new_signature = hashlib.sha256(
            json.dumps(signature_payload, sort_keys=True).encode("utf-8")
        ).hexdigest()[:20]

        if new_signature == store.get("nba_signature") and store.get("nba"):
            return {
                "ok": True,
                "checked_at": checked_at,
                "changed": False,
                "count": len(store["nba"]),
                "reason": "aucun changement NBA",
            }

        store["nba"] = games
        store["nba_signature"] = new_signature
        store["nba_updated_at"] = now_iso()
        store["nba_error"] = None
        save_store(store, write_today=False)
        return {
            "ok": True,
            "checked_at": checked_at,
            "changed": True,
            "count": len(games),
            "live": sum(1 for g in games if g.get("status") == "LIVE"),
        }


def nba_games() -> List[Dict[str, Any]]:
    return list(load_store().get("nba") or [])


def is_stale(stamp: Optional[str], minutes: int = LIVE_MAX_AGE_MINUTES) -> bool:
    if not stamp:
        return True
    try:
        moment = datetime.fromisoformat(str(stamp)).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return True
    return moment < datetime.now(timezone.utc) - timedelta(minutes=minutes)


def status() -> Dict[str, Any]:
    """État local, sans appel réseau ni chargement du modèle."""
    store = load_store()
    today_iso = date.today().isoformat()
    matches = [
        m
        for m in store["matches"]
        if not m.get("finished") and str(m.get("date") or "") >= today_iso
    ]
    dates = sorted({str(m.get("date")) for m in store["matches"] if m.get("date")})
    return {
        "available": bool(store["matches"]),
        "generated_at": store.get("generated_at"),
        "last_check_at": store.get("last_check_at"),
        "revision": store.get("revision", 0),
        "count": len(matches),
        "dates": dates,
        "history_count": len(store.get("history") or []),
        "window": store.get("window"),
        "last_report": store.get("last_report"),
        "api_configured": bool(api_key()),
        "live_count": len(store.get("live") or []),
        "live_updated_at": store.get("live_updated_at"),
        "live_check_at": store.get("live_check_at"),
        "live_error": None
        if (store.get("live") and not is_stale(store.get("live_updated_at")))
        else store.get("live_error"),
        "live_stale": bool(store.get("live")) and is_stale(store.get("live_updated_at")),
        "nba_count": len(store.get("nba") or []),
        "nba_updated_at": store.get("nba_updated_at"),
        "nba_error": store.get("nba_error"),
    }


def dates() -> List[Dict[str, Any]]:
    store = load_store()
    buckets: Dict[str, Dict[str, Any]] = {}
    for match in store["matches"]:
        day = str(match.get("date") or "")
        if not day:
            continue
        bucket = buckets.setdefault(day, {"date": day, "count": 0, "upcoming": 0})
        bucket["count"] += 1
        if not match.get("archived"):
            bucket["upcoming"] += 1
    return [buckets[key] for key in sorted(buckets)]


def matches_for(
    day: Optional[str] = None,
    league: Optional[str] = None,
    query: Optional[str] = None,
) -> List[Dict[str, Any]]:
    store = load_store()
    result = list(store["matches"])
    if day:
        result = [m for m in result if str(m.get("date") or "") == day]
    if league:
        result = [m for m in result if league.lower() in str(m.get("league") or "").lower()]
    if query:
        needle = query.casefold()
        result = [
            m
            for m in result
            if needle in str(m.get("home_team") or "").casefold()
            or needle in str(m.get("away_team") or "").casefold()
        ]
    result.sort(key=lambda m: (str(m.get("date") or ""), str(m.get("home_team") or "")))
    return result


def changes(limit: int = 20) -> List[Dict[str, Any]]:
    return list(load_store()["history"])[: max(0, min(limit, MAX_HISTORY))]


def match_history(home: str, away: str, limit: int = 30) -> List[Dict[str, Any]]:
    needle_home = home.casefold().strip()
    needle_away = away.casefold().strip()
    found = []
    for event in load_store()["history"]:
        if (
            needle_home in str(event.get("home") or "").casefold()
            and needle_away in str(event.get("away") or "").casefold()
        ):
            found.append(event)
        if len(found) >= limit:
            break
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description="Mise à jour automatique des pronostics.")
    parser.add_argument("--once", action="store_true", help="Une seule vérification.")
    parser.add_argument("--status", action="store_true", help="État local sans appel API.")
    parser.add_argument("--live", action="store_true", help="Une vérification des matchs en direct.")
    parser.add_argument("--nba", action="store_true", help="Une vérification des matchs NBA.")
    parser.add_argument("--loop", action="store_true", help="Vérification périodique.")
    parser.add_argument("--minutes", type=float, default=60, help="Intervalle en minutes (défaut : 60).")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS, help="Jours à couvrir (défaut : 14).")
    args = parser.parse_args()

    if args.status:
        print(json.dumps(status(), ensure_ascii=False, indent=2))
        return
    if args.live:
        print(json.dumps(refresh_live(), ensure_ascii=False, indent=2))
        return
    if args.nba:
        print(json.dumps(refresh_nba(), ensure_ascii=False, indent=2))
        return
    if args.loop:
        print(f"Surveillance démarrée : toutes les {args.minutes:g} minutes. Ctrl+C pour arrêter.")
        try:
            while True:
                report = refresh(args.days)
                print(f"[{now_iso()}] " + json.dumps(report, ensure_ascii=False))
                time.sleep(max(1, args.minutes) * 60)
        except KeyboardInterrupt:
            print("\nSurveillance arrêtée.")
        return

    report = refresh(args.days)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
