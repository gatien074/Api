"""Interface web locale pour l'IA de prédiction de matchs.

Lancement :
    python web/server.py
Puis ouvre http://127.0.0.1:8000

Le serveur n'écoute que sur la machine locale (127.0.0.1) et ne sert que les
fichiers statiques : l'interface appelle l'API locale de l'IA sur le port 8001
(voir ``api/server.py``). Les routes /api/... restent disponibles pour les
anciens appels mais ne sont plus utilisées par l'interface.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

WEB_DIR = Path(__file__).resolve().parent
ROOT = WEB_DIR.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prediction import live_service  # noqa: E402
from prediction.teams import resolve_team  # noqa: E402

MODEL_PATH = ROOT / "models" / "model.joblib"
PREDICTIONS_PATH = ROOT / "predictions_today.json"
FLAGS_PATH = ROOT / "data" / "team_countries.json"
BADGES_PATH = ROOT / "data" / "team_badges.json"
_flags_cache = None
_badges_cache = None

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}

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
_api_host = "127.0.0.1"
_auto = {
    "enabled": True,
    "interval_minutes": 60,
    "days": 14,
    "last_run_at": None,
    "next_run_at": None,
    "last_report": None,
}
_live_auto = {
    "enabled": True,
    "interval_seconds": 30,
    "last_run_at": None,
    "last_report": None,
}
_scout_auto = {
    "enabled": True,
    "interval_minutes": 15,
    "last_run_at": None,
    "last_report": None,
}


def get_model():
    """Charge le modèle une seule fois, à la première prédiction.

    L'import de scikit-learn est volontairement différé : le serveur démarre
    instantanément et reste réactif pour les vérifications de santé.
    """
    global _model
    if _model is None:
        from prediction.model import FootballModel

        if not MODEL_PATH.exists():
            raise FileNotFoundError(
                "Modèle introuvable. Lance d'abord : python train_goal.py --seasons auto"
            )
        _model = FootballModel.load(str(MODEL_PATH))
    try:
        from prediction import data_scout

        data_scout.apply_overlay(_model)
    except Exception:  # noqa: BLE001 - l'apprentissage reste optionnel
        pass
    return _model


def flags_map() -> dict:
    """Association équipe → pays, générée hors ligne et mise en cache."""
    global _flags_cache
    if _flags_cache is None:
        try:
            _flags_cache = json.loads(FLAGS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _flags_cache = {}
    return _flags_cache


def badges_map() -> dict:
    """Blasons des clubs (et logos NBA), téléchargés une fois dans le projet."""
    global _badges_cache
    if _badges_cache is None:
        try:
            _badges_cache = json.loads(BADGES_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _badges_cache = {}
    return _badges_cache


def ensure_api(port: int = 8001, host: str = "127.0.0.1") -> bool:
    """Démarre l'API locale si elle n'est pas déjà en écoute.

    Ainsi, lancer seulement l'interface (même avec un ancien raccourci)
    suffit : l'IA est joignable sur 127.0.0.1:8001.
    """
    def listening() -> bool:
        probe = socket.socket()
        probe.settimeout(0.3)
        try:
            return probe.connect_ex(("127.0.0.1", port)) == 0
        finally:
            probe.close()

    if listening():
        return True

    script = ROOT / "api" / "server.py"
    if not script.exists():
        return False
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) if os.name == "nt" else 0
    try:
        subprocess.Popen(
            [sys.executable, str(script), "--host", host],
            cwd=str(ROOT),
            creationflags=flags,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False

    for _ in range(40):
        time.sleep(0.25)
        if listening():
            return True
    return False


def stamp(minutes: float) -> str:
    return (datetime.now(timezone.utc).astimezone() + timedelta(minutes=minutes)).isoformat(
        timespec="seconds"
    )


def auto_refresh_loop(stop: threading.Event) -> None:
    """Boucle de mise à jour : une heure par défaut, sans recalcul inutile."""
    interval = _auto["interval_minutes"]
    _auto["next_run_at"] = stamp(interval)
    if not live_service.LIVE_PATH.exists():
        _auto["last_run_at"] = live_service.now_iso()
        try:
            _auto["last_report"] = live_service.refresh(_auto["days"])
        except Exception as exc:  # noqa: BLE001
            _auto["last_report"] = {"ok": False, "error": str(exc)}
        _auto["next_run_at"] = stamp(interval)

    while not stop.wait(max(1, interval) * 60):
        _auto["last_run_at"] = live_service.now_iso()
        try:
            _auto["last_report"] = live_service.refresh(_auto["days"])
        except Exception as exc:  # noqa: BLE001
            _auto["last_report"] = {"ok": False, "error": str(exc)}
        _auto["next_run_at"] = stamp(interval)


def live_refresh_loop(stop: threading.Event) -> None:
    """Boucle rapide : score, minute, statistiques et événements en direct."""
    interval = max(5, _live_auto["interval_seconds"])
    first = True
    while True:
        if not first and stop.wait(interval):
            break
        first = False
        _live_auto["last_run_at"] = live_service.now_iso()
        try:
            nba_report = live_service.refresh_nba()
            report = live_service.refresh_live()
            report["nba"] = nba_report
            _live_auto["last_report"] = report
        except Exception as exc:  # noqa: BLE001
            _live_auto["last_report"] = {"ok": False, "error": str(exc)}


def api_watchdog(stop: threading.Event) -> None:
    """Relance l'API si elle tombe pendant que l'interface est ouverte."""
    while not stop.wait(30):
        try:
            ensure_api(host=_api_host)
        except Exception:  # noqa: BLE001
            pass


def scout_loop(stop: threading.Event) -> None:
    """L'IA cherche de nouvelles sources et apprend des résultats récents."""
    from prediction import data_scout

    interval = max(1, _scout_auto["interval_minutes"])
    first = True
    while True:
        if not first and stop.wait(interval * 60):
            break
        first = False
        _scout_auto["last_run_at"] = live_service.now_iso()
        try:
            _scout_auto["last_report"] = data_scout.run()
        except Exception as exc:  # noqa: BLE001
            _scout_auto["last_report"] = {"ok": False, "error": str(exc)}


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        """Ignore les déconnexions normales d'un navigateur qui ferme l'onglet."""
        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    server_version = "PronosticUI/1.0"
    protocol_version = "HTTP/1.1"

    # -------------------------
    # Routage
    # -------------------------
    def do_GET(self) -> None:  # noqa: N802 (API imposée par http.server)
        parsed = urlparse(self.path)
        try:
            if parsed.path in ("/health", "/healthz", "/api/health"):
                self.api_health()
            elif parsed.path.startswith("/api/"):
                self.handle_api(parsed)
            else:
                self.serve_static(parsed.path)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return
        except Exception as exc:  # noqa: BLE001 - on renvoie l'erreur au client
            self._safe_error(exc)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/api/refresh":
                self.api_refresh()
            else:
                self.send_json({"error": "Route inconnue."}, 404)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return
        except Exception as exc:  # noqa: BLE001
            self._safe_error(exc)

    def _safe_error(self, exc: Exception) -> None:
        try:
            self.send_json({"error": str(exc), "fix": "Vérifie le journal du serveur."}, 500)
        except OSError:
            pass

    def handle_api(self, parsed) -> None:
        query = parse_qs(parsed.query)
        if parsed.path == "/api/matches":
            return self.api_matches(query)
        if parsed.path == "/api/dates":
            return self.send_json({"dates": live_service.dates()})
        if parsed.path == "/api/live":
            return self.send_json(
                {
                    "matches": live_service.live_matches(),
                    "updated_at": live_service.status().get("live_updated_at"),
                }
            )
        if parsed.path == "/api/status":
            return self.api_status()
        if parsed.path == "/api/changes":
            limit = _first_int(query, "limit", 20)
            return self.send_json({"changes": live_service.changes(limit)})
        if parsed.path == "/api/history":
            home = _first(query, "home")
            away = _first(query, "away")
            if not home or not away:
                return self.send_json({"error": "Deux équipes sont nécessaires."}, 400)
            return self.send_json(
                {"home": home, "away": away, "events": live_service.match_history(home, away)}
            )
        if parsed.path == "/api/meta":
            return self.api_meta()
        if parsed.path == "/api/scout":
            from prediction import data_scout

            payload = data_scout.state()
            payload["schedule"] = _scout_auto
            return self.send_json(payload)
        if parsed.path == "/api/teams":
            return self.api_teams()
        if parsed.path == "/api/flags":
            return self.send_json({"flags": flags_map()})
        if parsed.path == "/api/badges":
            return self.send_json({"badges": badges_map()})
        if parsed.path == "/api/nba":
            return self.send_json(
                {
                    "games": live_service.nba_games(),
                    "updated_at": live_service.status().get("nba_updated_at"),
                }
            )
        if parsed.path == "/api/predict":
            return self.api_predict(query)
        self.send_json({"error": "Route inconnue."}, 404)

    # -------------------------
    # Endpoints
    # -------------------------
    def api_health(self) -> None:
        """État du serveur, du modèle et des pronostics, sans charger le modèle."""
        store_status = live_service.status()
        model_ready = MODEL_PATH.exists()
        self.send_json(
            {
                "status": "ok" if model_ready else "degraded",
                "model": {
                    "available": model_ready,
                    "loaded": _model is not None,
                    "file": MODEL_PATH.name,
                },
                "predictions": {
                    "date": default_day_for(store_status["dates"]),
                    "count": store_status["count"],
                    "generated_at": store_status["generated_at"],
                    "live_count": store_status["live_count"],
                    "nba_count": store_status["nba_count"],
                },
            },
            200 if model_ready else 503,
        )

    def api_status(self) -> None:
        payload = live_service.status()
        payload["refresh"] = {
            "enabled": _auto["enabled"],
            "interval_minutes": _auto["interval_minutes"],
            "days": _auto["days"],
            "last_run_at": _auto["last_run_at"],
            "next_run_at": _auto["next_run_at"],
            "last_report": _auto["last_report"],
        }
        payload["nba"] = {
            "count": payload["nba_count"],
            "updated_at": payload["nba_updated_at"],
            "error": payload["nba_error"],
        }
        from prediction import data_scout

        scout = data_scout.state()
        payload["scout"] = {
            "teams_discovered": scout["teams_discovered"],
            "learned_teams": scout["learned_teams"],
            "learned_games": scout["learned_games"],
            "learned_at": scout["learned_at"],
            "last_run_at": scout["last_run_at"],
            "last_report": scout["last_report"],
        }
        payload["live_refresh"] = {
            "enabled": _live_auto["enabled"],
            "interval_seconds": _live_auto["interval_seconds"],
            "last_run_at": _live_auto["last_run_at"],
            "last_report": _live_auto["last_report"],
        }
        self.send_json(payload)

    def api_refresh(self) -> None:
        """Rafraîchissement manuel, lancé par le bouton de l'interface."""
        report = live_service.refresh(_auto["days"])
        _auto["last_run_at"] = live_service.now_iso()
        _auto["last_report"] = report
        _auto["next_run_at"] = stamp(_auto["interval_minutes"])
        try:
            live_report = live_service.refresh_live()
            live_report["nba"] = live_service.refresh_nba()
            _live_auto["last_run_at"] = live_service.now_iso()
            _live_auto["last_report"] = live_report
        except Exception as exc:  # noqa: BLE001
            _live_auto["last_report"] = {"ok": False, "error": str(exc)}
        report["live"] = _live_auto["last_report"]
        self.send_json(report, 200 if report.get("ok") else 502)

    def api_matches(self, query: dict) -> None:
        requested = _first(query, "date")
        all_days = requested in ("all", "*")
        league = _first(query, "league") or None
        search = _first(query, "q") or None

        available = live_service.dates()
        default_day = next((d["date"] for d in available if d["upcoming"] > 0), None)
        day = None if all_days else (requested or default_day)

        if live_service.LIVE_PATH.exists():
            matches = live_service.matches_for(day, league, search)
            available = live_service.dates()
            store = live_service.load_store()
            generated_at = store.get("generated_at")
            revision = store.get("revision", 0)
        elif PREDICTIONS_PATH.exists():
            payload = json.loads(PREDICTIONS_PATH.read_text(encoding="utf-8"))
            matches = payload if isinstance(payload, list) else payload.get("matches", [])
            matches = list(matches)
            if day:
                matches = [m for m in matches if str(m.get("date") or "") == day]
            if league:
                matches = [
                    m for m in matches if league.lower() in str(m.get("league") or "").lower()
                ]
            if search:
                needle = search.casefold()
                matches = [
                    m
                    for m in matches
                    if needle in str(m.get("home_team") or "").casefold()
                    or needle in str(m.get("away_team") or "").casefold()
                ]
            available = live_service.dates()
            generated_at = "importé"
            revision = 0
        else:
            self.send_json(
                {
                    "error": "Aucun pronostic disponible.",
                    "fix": "Lance auto_today.bat ou le rafraîchissement de l'interface.",
                },
                404,
            )
            return

        self.send_json(
            {
                "date": day or default_day or date_fallback(),
                "selected_date": day,
                "dates": available,
                "count": len(matches),
                "matches": matches,
                "leagues": LEAGUES,
                "generated_at": generated_at,
                "revision": revision,
            }
        )

    def api_meta(self) -> None:
        model = get_model()
        meta = dict(model.metadata)
        meta.pop("league_goals_per_team", None)
        self.send_json(
            {
                "version": meta.get("version", "?"),
                "matches_used": meta.get("matches_used"),
                "teams": len(model.team_stats),
                "calibrated": bool(meta.get("classifier_calibrated")),
                "leagues": LEAGUES,
            }
        )

    def api_teams(self) -> None:
        model = get_model()
        self.send_json({"teams": sorted(model.team_stats)})

    def api_predict(self, query: dict) -> None:
        home_input = _first(query, "home")
        away_input = _first(query, "away")
        league = _first(query, "league") or None

        if not home_input or not away_input:
            self.send_json(
                {
                    "error": "Deux équipes sont nécessaires.",
                    "fix": "Renseigne l'équipe à domicile et l'équipe à l'extérieur.",
                },
                400,
            )
            return

        model = get_model()
        names = list(model.team_stats)
        home = resolve_team(home_input, names)
        away = resolve_team(away_input, names)

        missing = [
            original
            for original, resolved in ((home_input, home), (away_input, away))
            if resolved not in model.team_stats
        ]
        if missing:
            suggestions = {
                name: difflib.get_close_matches(name, names, n=5, cutoff=0.45) for name in missing
            }
            self.send_json(
                {
                    "error": "Équipe inconnue du modèle : " + ", ".join(missing) + ".",
                    "fix": "Corrige l'orthographe ou réentraîne le modèle avec retrain_weekly.bat.",
                    "suggestions": suggestions,
                },
                404,
            )
            return

        result = model.predict_match(home, away, league=league)
        result["simulated"] = True
        self.send_json(result)

    # -------------------------
    # Fichiers statiques
    # -------------------------
    def serve_static(self, path: str) -> None:
        relative = "index.html" if path in ("", "/") else path.lstrip("/")
        target = (WEB_DIR / relative).resolve()

        if not target.is_relative_to(WEB_DIR):
            self.send_error(403, "Accès refusé")
            return
        if target.is_dir():
            target = target / "index.html"
        if not target.exists():
            self.send_error(404, "Fichier introuvable")
            return

        body = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    # -------------------------
    # Utilitaires
    # -------------------------
    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args) -> None:
        print(f"[web] {self.address_string()} {fmt % args}")


def _first(query: dict, key: str) -> str:
    return (query.get(key) or [""])[0].strip()


def _first_int(query: dict, key: str, default: int) -> int:
    try:
        return int(_first(query, key)) or default
    except ValueError:
        return default


def date_fallback() -> str:
    from datetime import date

    return date.today().isoformat()


def default_day_for(days: list) -> str | None:
    """Jour courant s'il existe, sinon premier jour disponible."""
    if not days:
        return None
    today = date_fallback()
    return today if today in days else days[0]


def main() -> None:
    parser = argparse.ArgumentParser(description="Interface web locale de prédiction.")
    parser.add_argument("--port", type=int, default=8000, help="Port d'écoute (défaut : 8000).")
    parser.add_argument("--host", default="127.0.0.1", help="Adresse d'écoute (défaut : 127.0.0.1).")
    parser.add_argument(
        "--refresh-minutes",
        type=float,
        default=60,
        help="Intervalle de vérification automatique en minutes (défaut : 60).",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=14,
        help="Nombre de jours à couvrir lors du rafraîchissement (défaut : 14).",
    )
    parser.add_argument(
        "--no-auto-refresh",
        action="store_true",
        help="Désactive la vérification automatique (rafraîchissement manuel uniquement).",
    )
    parser.add_argument(
        "--live-seconds",
        type=float,
        default=30,
        help="Intervalle de mise à jour des matchs en direct (défaut : 30 s).",
    )
    parser.add_argument(
        "--no-live-refresh",
        action="store_true",
        help="Désactive la mise à jour en direct.",
    )
    parser.add_argument(
        "--scout-minutes",
        type=float,
        default=15,
        help="Intervalle de découverte et d'apprentissage en minutes (défaut : 15).",
    )
    parser.add_argument(
        "--no-scout",
        action="store_true",
        help="Désactive l'éclaireur de données autonome.",
    )
    args = parser.parse_args()

    _api_host = args.host
    api_ready = ensure_api(host=args.host)
    if not api_ready:
        print("Attention : API IA injoignable sur le port 8001.")
        print("Lance aussi : python api/server.py  (ou lancer_api.bat)")

    try:
        server = Server((args.host, args.port), Handler)
    except OSError as exc:
        print(f"Impossible de démarrer sur le port {args.port} : {exc}")
        print("Essaie un autre port : python web/server.py --port 8080")
        return

    _auto["enabled"] = not args.no_auto_refresh
    _auto["interval_minutes"] = max(1, args.refresh_minutes)
    _auto["days"] = max(0, args.days)
    _live_auto["enabled"] = not args.no_live_refresh
    _live_auto["interval_seconds"] = max(5, args.live_seconds)
    _scout_auto["enabled"] = not args.no_scout
    _scout_auto["interval_minutes"] = max(1, args.scout_minutes)
    stop = threading.Event()
    if _auto["enabled"]:
        threading.Thread(
            target=auto_refresh_loop, args=(stop,), daemon=True, name="auto-refresh"
        ).start()
    if _live_auto["enabled"]:
        threading.Thread(
            target=live_refresh_loop, args=(stop,), daemon=True, name="live-refresh"
        ).start()
    if _scout_auto["enabled"]:
        threading.Thread(target=scout_loop, args=(stop,), daemon=True, name="data-scout").start()
    threading.Thread(target=api_watchdog, args=(stop,), daemon=True, name="api-watchdog").start()

    print(f"Interface prête : http://{args.host}:{args.port}")
    if _auto["enabled"]:
        print(f"Vérification automatique toutes les {args.refresh_minutes:g} min.")
    else:
        print("Vérification automatique désactivée.")
    if _live_auto["enabled"]:
        print(f"Matchs en direct : mise à jour toutes les {_live_auto['interval_seconds']:g} s.")
    if _scout_auto["enabled"]:
        print(f"Éclaireur de données : toutes les {_scout_auto['interval_minutes']:g} min.")
    print("Ctrl+C pour arrêter.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServeur arrêté.")
    finally:
        stop.set()
        server.server_close()


if __name__ == "__main__":
    main()
