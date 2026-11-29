"""API REST locale de l'IA football — autonome, sans API externe.

Lancement :
    python api/server.py
Puis : http://127.0.0.1:8001/docs

Toutes les données viennent du projet : base locale, modèle entraîné et
éclaireur. Aucun fournisseur externe n'est appelé par cette API.
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prediction import betting, data_scout, live_service, local_db, match_report  # noqa: E402
from prediction.model import FootballModel  # noqa: E402
from prediction.teams import resolve_team  # noqa: E402


FLAGS_PATH = ROOT / "data" / "team_countries.json"
BADGES_PATH = ROOT / "data" / "team_badges.json"
LEAGUES = [
    "Ligue 1",
    "Premier League",
    "La Liga",
    "Bundesliga",
    "Serie A",
    "Champions League",
    "UEFA Europa League",
]

_model = None
_flags_cache = None
_badges_cache = None


def model():
    global _model
    if _model is None:
        _model = FootballModel.load(str(local_db.live_service.MODEL_PATH))
    data_scout.apply_overlay(_model)
    return _model


def flags_map() -> dict:
    global _flags_cache
    if _flags_cache is None:
        try:
            _flags_cache = json.loads(FLAGS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _flags_cache = {}
    return _flags_cache


def badges_map() -> dict:
    global _badges_cache
    if _badges_cache is None:
        try:
            _badges_cache = json.loads(BADGES_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _badges_cache = {}
    return _badges_cache


def resolve(name: str, names: List[str]) -> Optional[str]:
    return resolve_team(name, names)


def _edge(home: float, away: float, tolerance: float = 0.02) -> str:
    if home > away + tolerance:
        return "home"
    if away > home + tolerance:
        return "away"
    return "equal"


def analyze(home: str, away: str, league: Optional[str] = None) -> Dict[str, Any]:
    """Analyse complète : statistiques, facteurs, contexte et pronostic."""
    names = list(model().team_stats)
    home = resolve(home, names) or home
    away = resolve(away, names) or away
    missing = [name for name in (home, away) if name not in names]
    if missing:
        raise KeyError("Équipes inconnues : " + ", ".join(missing))

    prediction = model().predict_match(home, away, league=league)
    home_s = prediction["home_stats"]
    away_s = prediction["away_stats"]
    h2h = local_db.h2h_summary(home, away)

    comparison = [
        {
            "metric": "Classement Elo",
            "home": round(home_s["elo"], 1),
            "away": round(away_s["elo"], 1),
            "edge": _edge(home_s["elo"], away_s["elo"], 5),
        },
        {
            "metric": "Attaque (buts/match)",
            "home": round(home_s["avg_scored"], 2),
            "away": round(away_s["avg_scored"], 2),
            "edge": _edge(home_s["avg_scored"], away_s["avg_scored"]),
        },
        {
            "metric": "Défense (buts encaissés/match)",
            "home": round(home_s["avg_conceded"], 2),
            "away": round(away_s["avg_conceded"], 2),
            "edge": _edge(away_s["avg_conceded"], home_s["avg_conceded"]),
        },
        {
            "metric": "Forme (points/match)",
            "home": round(home_s["form"]["points"], 2),
            "away": round(away_s["form"]["points"], 2),
            "edge": _edge(home_s["form"]["points"], away_s["form"]["points"]),
        },
        {
            "metric": "Domicile / extérieur (buts marqués)",
            "home": round(home_s["home_avg_scored"], 2),
            "away": round(away_s["away_avg_scored"], 2),
            "edge": _edge(home_s["home_avg_scored"], away_s["away_avg_scored"]),
        },
        {
            "metric": "Couverture des données",
            "home": round(home_s.get("played", 0), 0),
            "away": round(away_s.get("played", 0), 0),
            "edge": _edge(home_s.get("played", 0), away_s.get("played", 0), 1),
        },
    ]

    insights: List[str] = []
    elo_gap = home_s["elo"] - away_s["elo"]
    if abs(elo_gap) >= 80:
        insights.append(f"Élo : avantage net pour {home if elo_gap > 0 else away} ({abs(elo_gap):.0f} points).")
    elif abs(elo_gap) >= 25:
        insights.append(f"Élo : léger avantage pour {home if elo_gap > 0 else away}.")
    else:
        insights.append("Élo : équipes proches.")

    if home_s["avg_scored"] > away_s["avg_scored"] * 1.15:
        insights.append(f"Attaque plus productive pour {home}.")
    elif away_s["avg_scored"] > home_s["avg_scored"] * 1.15:
        insights.append(f"Attaque plus productive pour {away}.")

    if home_s["avg_conceded"] < away_s["avg_conceded"] * 0.85:
        insights.append(f"Meilleure défense : {home}.")
    elif away_s["avg_conceded"] < home_s["avg_conceded"] * 0.85:
        insights.append(f"Meilleure défense : {away}.")

    if home_s["form"]["points"] > away_s["form"]["points"] + 0.35:
        insights.append(f"Forme récente en faveur de {home}.")
    elif away_s["form"]["points"] > home_s["form"]["points"] + 0.35:
        insights.append(f"Forme récente en faveur de {away}.")

    if h2h["played"]:
        leader = max(
            ((h2h["home_wins"], home), (h2h["draws"], "nuls"), (h2h["away_wins"], away))
        )
        insights.append(
            f"Confrontations : {h2h['played']} matchs, {h2h['home_wins']} victoires {home}, "
            f"{h2h['draws']} nuls, {h2h['away_wins']} victoires {away}."
        )
        if leader[0] >= 3:
            insights.append(f"Tendance historique : {leader[1]}.")

    if prediction["confidence_level"] == "faible":
        insights.append("Confiance faible : peu d'historique ou pronostic serré, prudence.")

    outcome = prediction["predicted_outcome"]
    verdict_score = prediction["conditional_score"]
    return {
        "home_team": home,
        "away_team": away,
        "league": prediction["league"],
        "analyzed_at": local_db.live_service.now_iso(),
        "prediction": prediction,
        "head_to_head": h2h,
        "comparison": comparison,
        "insights": insights,
        "verdict": {
            "outcome": outcome,
            "probability": max(prediction["home_win"], prediction["draw"], prediction["away_win"]),
            "score": verdict_score,
            "expected_goals": [prediction["expected_home_goals"], prediction["expected_away_goals"]],
            "confidence": prediction["confidence_level"],
            "note": "Score exact très incertain : privilégier le résultat et les buts attendus.",
        },
        "source": "base locale + modèle entraîné (aucune API externe)",
        "betting": {
            "markets": betting.markets(prediction),
            "reasoning": betting.reasoning(prediction, h2h=h2h),
            "note": "Aide à l'analyse uniquement : aucune garantie, aucun pari placé.",
        },
        "report": match_report.build_report(
            prediction,
            h2h=h2h,
            history=live_service.match_history(home, away),
        ),
    }


DOCS = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><title>API IA Football</title>
<style>body{font:15px/1.5 system-ui,sans-serif;max-width:820px;margin:40px auto;padding:0 20px;color:#0d1512}
code{background:#eef1ec;padding:2px 6px;border-radius:3px}li{margin:8px 0}h1{letter-spacing:-.03em}</style>
</head><body>
<h1>API de l'IA football</h1>
<p>Serveur local autonome : données stockées dans le projet, modèle entraîné, aucune API externe.</p>
<h2>Endpoints</h2><ul>
<li><code>GET /health</code> — état du serveur et du modèle</li>
<li><code>GET /status</code> — contenu de la base locale</li>
<li><code>GET /model</code> — métadonnées du modèle (version, matchs, précision)</li>
<li><code>GET /teams</code> — équipes du modèle</li>
<li><code>GET /teams/{nom}</code> — statistiques détaillées d'une équipe</li>
<li><code>GET /leagues</code> — compétitions de la base locale</li>
<li><code>GET /matches?upcoming=1&amp;date=...&amp;league=...&amp;team=...&amp;limit=...</code> — matchs</li>
<li><code>GET /predict?home=...&amp;away=...&amp;league=...</code> — pronostic complet</li>
<li><code>POST /predict</code> — même chose, corps JSON <code>{\"home\":...,\"away\":...}</code></li>
<li><code>GET /analyze?home=...&amp;away=...</code> — analyse + pronostic + conseils</li>
<li><code>GET /h2h?home=...&amp;away=...</code> — confrontations passées</li>
<li><code>GET /ui/analyze?home=...&amp;away=...</code> — analyse complète utilisée par l'interface</li>
<li><code>GET /ui/betting?home=...&amp;away=...&amp;odds_1=...&amp;odds_X=...&amp;odds_2=...</code> — cotes équitables, valeur, mise Kelly et raisonnement</li>
<li><code>GET /ui/report?home=...&amp;away=...</code> — analyse complète Events IA (récit, momentum, événements, scénarios)</li>
<li><code>POST /learn</code> — ajoute un résultat à la base locale</li>
<li><code>GET /openapi.json</code> — description machine</li>
</ul>
<p>Exemple : <code>/analyze?home=PSG&amp;away=Marseille&amp;league=Ligue%201</code></p>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "FootballAI/1.0"
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        try:
            self.route(parsed.path, query, None)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return
        except KeyError as exc:
            self.json({"error": str(exc).strip("'")}, 404)
        except Exception as exc:  # noqa: BLE001
            self.json({"error": str(exc)}, 500)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(body.decode("utf-8")) if body else {}
        except ValueError:
            self.json({"error": "JSON invalide."}, 400)
            return
        try:
            self.route(parsed.path, parse_qs(parsed.query), payload)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return
        except KeyError as exc:
            self.json({"error": str(exc).strip("'")}, 404)
        except Exception as exc:  # noqa: BLE001
            self.json({"error": str(exc)}, 500)

    def route(self, path: str, query: dict, body: Optional[dict]) -> None:
        if path in ("/health", "/healthz"):
            return self.json(
                {
                    "status": "ok",
                    "model": local_db.live_service.MODEL_PATH.exists(),
                    "database": local_db.MATCHES_PATH.exists(),
                    "external_api_required": False,
                }
            )
        if path == "/docs":
            return self.html(DOCS)
        if path == "/openapi.json":
            return self.json(self.openapi())
        if path == "/status":
            return self.json(local_db.status())
        if path == "/model":
            return self.json(model().metadata | {"teams": len(model().team_stats)})
        if path == "/teams":
            return self.json({"teams": local_db.teams(), "count": len(local_db.teams())})
        if path.startswith("/teams/"):
            name = unquote(path[len("/teams/") :])
            detail = local_db.team_detail(name)
            if detail is None:
                raise KeyError(f"Équipe inconnue : {name}")
            return self.json(detail)
        if path == "/leagues":
            return self.json({"leagues": local_db.leagues()})
        if path == "/matches":
            return self.json(self.get_matches(query))
        if path == "/predict":
            home = _first(query, "home") or (body or {}).get("home", "")
            away = _first(query, "away") or (body or {}).get("away", "")
            league = _first(query, "league") or (body or {}).get("league") or None
            return self.json(self.predict(home, away, league))
        if path == "/analyze":
            home, away = _first(query, "home"), _first(query, "away")
            return self.json(analyze(home, away, _first(query, "league") or None))
        if path == "/h2h":
            home, away = _first(query, "home"), _first(query, "away")
            names = list(model().team_stats)
            return self.json(
                {
                    "home": resolve(home, names) or home,
                    "away": resolve(away, names) or away,
                    "matches": local_db.h2h(resolve(home, names) or home, resolve(away, names) or away),
                    "summary": local_db.h2h_summary(resolve(home, names) or home, resolve(away, names) or away),
                }
            )
        if path.startswith("/ui/"):
            return self.ui_route(path[4:], query, body or {})

        if path == "/learn":
            if not body:
                raise KeyError("Corps JSON requis.")
            result = local_db.add_result(
                str(body.get("date") or local_db.live_service.date.today().isoformat()),
                str(body.get("league") or "Ligue 1"),
                str(body.get("home") or ""),
                str(body.get("away") or ""),
                float(body.get("home_score")),
                float(body.get("away_score")),
            )
            return self.json({"saved": result, "database": local_db.status()}, 201)
        self.json({"error": "Route inconnue.", "see": "/docs"}, 404)

    # ------------------------------------------------------------------
    # Endpoints consommés par l'interface web : les données viennent
    # exclusivement de cette API, jamais des fichiers du navigateur.
    # ------------------------------------------------------------------
    def ui_route(self, path: str, query: dict, body: dict) -> None:
        if path == "status":
            return self.json(self.ui_status())
        if path == "matches":
            return self.json(self.ui_matches(query))
        if path == "dates":
            return self.json({"dates": live_service.dates()})
        if path == "changes":
            try:
                limit = int(_first(query, "limit") or 20)
            except ValueError:
                limit = 20
            return self.json({"changes": live_service.changes(limit)})
        if path == "history":
            home, away = _first(query, "home"), _first(query, "away")
            if not home or not away:
                raise KeyError("Deux équipes sont nécessaires.")
            return self.json(
                {"home": home, "away": away, "events": live_service.match_history(home, away)}
            )
        if path == "live":
            return self.json(
                {
                    "matches": live_service.live_matches(),
                    "updated_at": live_service.status().get("live_updated_at"),
                }
            )
        if path == "nba":
            return self.json(
                {
                    "games": live_service.nba_games(),
                    "updated_at": live_service.status().get("nba_updated_at"),
                }
            )
        if path == "flags":
            return self.json({"flags": flags_map()})
        if path == "badges":
            return self.json({"badges": badges_map()})
        if path == "meta":
            meta = dict(model().metadata)
            meta.pop("league_goals_per_team", None)
            return self.json(
                {
                    "version": meta.get("version", "?"),
                    "matches_used": meta.get("matches_used"),
                    "teams": len(model().team_stats),
                    "calibrated": bool(meta.get("classifier_calibrated")),
                    "leagues": LEAGUES,
                }
            )
        if path == "teams":
            return self.json({"teams": sorted(model().team_stats)})
        if path == "predict":
            home = _first(query, "home") or body.get("home", "")
            away = _first(query, "away") or body.get("away", "")
            league = _first(query, "league") or body.get("league") or None
            return self.json(self.predict(home, away, league))
        if path == "report":
            home = _first(query, "home") or body.get("home", "")
            away = _first(query, "away") or body.get("away", "")
            league = _first(query, "league") or body.get("league") or None
            if not home or not away:
                raise KeyError("Les paramètres home et away sont obligatoires.")
            names = list(model().team_stats)
            home = resolve(home, names) or home
            away = resolve(away, names) or away
            prediction = None
            for live in live_service.live_matches():
                if live.get("home_team") == home and live.get("away_team") == away:
                    prediction = live
                    break
            if prediction is None:
                prediction = self.predict(home, away, league)
            return self.json(
                match_report.build_report(
                    prediction,
                    h2h=local_db.h2h_summary(home, away),
                    history=live_service.match_history(home, away),
                )
            )
        if path == "betting":
            home = _first(query, "home") or body.get("home", "")
            away = _first(query, "away") or body.get("away", "")
            league = _first(query, "league") or body.get("league") or None
            if not home or not away:
                raise KeyError("Les paramètres home et away sont obligatoires.")
            names = list(model().team_stats)
            home = resolve(home, names) or home
            away = resolve(away, names) or away

            prediction = None
            for live in live_service.live_matches():
                if live.get("home_team") == home and live.get("away_team") == away:
                    prediction = live
                    break
            if prediction is None:
                prediction = self.predict(home, away, league)

            offered = {
                key: (value or body.get(f"odds_{key}"))
                for key, value in query.items()
                if key.startswith("odds_") and value
            }
            for key in ("1", "X", "2", "1X", "X2", "12", "btts_yes", "btts_no", "over_2_5", "under_2_5"):
                if body.get(f"odds_{key}") and key not in offered:
                    offered[key] = body[f"odds_{key}"]
            offered = {k.replace("odds_", ""): v[0] if isinstance(v, list) else v for k, v in offered.items()}

            markets = betting.markets(prediction)
            odds_list = [offered[k] for k in ("1", "X", "2") if k in offered]
            return self.json(
                {
                    "home_team": home,
                    "away_team": away,
                    "live": bool(prediction.get("live")),
                    "markets": markets,
                    "evaluated": betting.evaluate_offers(markets, offered),
                    "reasoning": betting.reasoning(
                        prediction,
                        live=prediction.get("live"),
                        h2h=local_db.h2h_summary(home, away),
                    ),
                    "bookmaker_margin": betting.overround(odds_list),
                    "verdict": {
                        "outcome": prediction.get("predicted_outcome"),
                        "probability": max(
                            prediction.get("home_win", 0),
                            prediction.get("draw", 0),
                            prediction.get("away_win", 0),
                        ),
                        "score": prediction.get("conditional_score"),
                    },
                    "disclaimer": "Aide à l'analyse statistique, pas une garantie de gain. "
                    "Aucun pari n'est placé. Ne misez que ce que vous pouvez perdre.",
                }
            )
        if path == "refresh":
            report = {"scheduled": live_service.refresh(14)}
            report["live"] = live_service.refresh_live()
            report["nba"] = live_service.refresh_nba()
            report["ok"] = all(
                value.get("ok", True) for value in report.values() if isinstance(value, dict)
            )
            return self.json(report, 200 if report["ok"] else 502)
        raise KeyError(f"Route UI inconnue : /ui/{path}")

    def ui_status(self) -> Dict[str, Any]:
        status = live_service.status()
        scout = data_scout.state()
        meta = dict(model().metadata)
        last_check = status.get("last_check_at")
        next_run = None
        if last_check:
            try:
                next_run = (datetime.fromisoformat(last_check) + timedelta(minutes=60)).isoformat()
            except ValueError:
                pass
        return {
            **status,
            "meta": {
                "version": meta.get("version"),
                "matches_used": meta.get("matches_used"),
            },
            "scout": {
                "teams_discovered": scout["teams_discovered"],
                "learned_teams": scout["learned_teams"],
                "learned_games": scout["learned_games"],
                "learned_at": scout["learned_at"],
                "last_run_at": scout["last_run_at"],
                "last_report": scout["last_report"],
            },
            "refresh": {
                "enabled": True,
                "interval_minutes": 60,
                "days": 14,
                "last_run_at": last_check,
                "next_run_at": next_run,
                "last_report": status.get("last_report"),
            },
            "live_refresh": {
                "enabled": True,
                "interval_seconds": 30,
                "last_run_at": status.get("live_check_at"),
                "last_report": {
                    "ok": not bool(status.get("live_error")),
                    "error": status.get("live_error"),
                },
            },
        }

    def ui_matches(self, query: dict) -> Dict[str, Any]:
        requested = _first(query, "date")
        all_days = requested in ("all", "*")
        available = live_service.dates()
        default_day = next((d["date"] for d in available if d["upcoming"] > 0), None)
        day = None if all_days else (requested or default_day)
        matches = live_service.matches_for(
            day,
            _first(query, "league") or None,
            _first(query, "q") or None,
        )
        return {
            "date": day or default_day or datetime.now().strftime("%Y-%m-%d"),
            "selected_date": day,
            "dates": available,
            "count": len(matches),
            "matches": matches,
            "leagues": LEAGUES,
            "generated_at": live_service.status().get("generated_at"),
            "revision": live_service.status().get("revision", 0),
        }

    def get_matches(self, query: dict) -> Dict[str, Any]:
        limit = _first_int(query, "limit", 100)
        if _first(query, "upcoming") == "1":
            items = local_db.upcoming()
        else:
            items = list(local_db.matches())[::-1]
        day = _first(query, "date")
        league = _first(query, "league")
        team = _first(query, "team")
        if day:
            items = [m for m in items if str(m.get("date") or "").startswith(day)]
        if league:
            needle = league.casefold()
            items = [m for m in items if needle in str(m.get("league") or "").casefold()]
        if team:
            needle = team.casefold()
            items = [m for m in items if needle in str(m.get("home_team") or "").casefold() or needle in str(m.get("away_team") or "").casefold()]
        return {"count": len(items[:limit]), "total": len(items), "matches": items[:limit]}

    def predict(self, home: str, away: str, league: Optional[str]) -> Dict[str, Any]:
        if not home or not away:
            raise KeyError("Les paramètres home et away sont obligatoires.")
        names = list(model().team_stats)
        home = resolve(home, names) or home
        away = resolve(away, names) or away
        missing = [name for name in (home, away) if name not in names]
        if missing:
            raise KeyError("Équipe inconnue : " + ", ".join(missing))
        return model().predict_match(home, away, league=league)

    def openapi(self) -> Dict[str, Any]:
        return {
            "openapi": "3.0.0",
            "info": {"title": "API IA Football", "version": "1.0", "description": "API locale autonome de prédiction football."},
            "paths": {
                "/predict": {"get": {"parameters": [
                    {"name": n, "in": "query", "required": n in ("home", "away"), "schema": {"type": "string"}}
                    for n in ("home", "away", "league")
                ]}},
                "/analyze": {"get": {"parameters": [
                    {"name": n, "in": "query", "required": n in ("home", "away"), "schema": {"type": "string"}}
                    for n in ("home", "away", "league")
                ]}},
                "/learn": {"post": {"description": "Ajoute un résultat à la base locale."}},
            },
            "servers": [{"url": "http://127.0.0.1:8001"}],
        }

    def json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def html(self, body: str) -> None:
        raw = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def handle_error(self, request, client_address) -> None:  # noqa: ANN001
        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)

    def log_message(self, fmt: str, *args) -> None:
        print(f"[api] {self.address_string()} {fmt % args}")


def _first(query: dict, key: str) -> str:
    return (query.get(key) or [""])[0].strip()


def _first_int(query: dict, key: str, default: int) -> int:
    try:
        return int(_first(query, key)) or default
    except ValueError:
        return default


def main() -> None:
    parser = argparse.ArgumentParser(description="API locale de l'IA football.")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"API IA prête : http://{args.host}:{args.port}/docs")
    print("Données locales uniquement — aucune API externe. Ctrl+C pour arrêter.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nAPI arrêtée.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
