"""Interface web locale pour l'IA de prédiction de matchs.

Lancement :
    python web/server.py
Puis ouvre http://127.0.0.1:8000

Le serveur n'écoute que sur la machine locale (127.0.0.1).
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

WEB_DIR = Path(__file__).resolve().parent
ROOT = WEB_DIR.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prediction.model import FootballModel  # noqa: E402
from prediction.teams import resolve_team  # noqa: E402

MODEL_PATH = ROOT / "models" / "model.joblib"
PREDICTIONS_PATH = ROOT / "predictions_today.json"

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

_model: FootballModel | None = None


def get_model() -> FootballModel:
    """Charge le modèle une seule fois, à la première prédiction."""
    global _model
    if _model is None:
        if not MODEL_PATH.exists():
            raise FileNotFoundError(
                "Modèle introuvable. Lance d'abord : python train_goal.py --seasons auto"
            )
        _model = FootballModel.load(str(MODEL_PATH))
    return _model


class Handler(BaseHTTPRequestHandler):
    server_version = "PronosticUI/1.0"
    protocol_version = "HTTP/1.1"

    # -------------------------
    # Routage
    # -------------------------
    def do_GET(self) -> None:  # noqa: N802 (API imposée par http.server)
        parsed = urlparse(self.path)
        try:
            if parsed.path.startswith("/api/"):
                self.handle_api(parsed)
            else:
                self.serve_static(parsed.path)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # Le navigateur a fermé la connexion : inutile de répondre.
            return
        except Exception as exc:  # noqa: BLE001 - on renvoie l'erreur au client
            try:
                self.send_json({"error": str(exc), "fix": "Vérifie le journal du serveur."}, 500)
            except OSError:
                return

    def handle_api(self, parsed) -> None:
        query = parse_qs(parsed.query)
        if parsed.path == "/api/matches":
            return self.api_matches()
        if parsed.path == "/api/meta":
            return self.api_meta()
        if parsed.path == "/api/teams":
            return self.api_teams()
        if parsed.path == "/api/predict":
            return self.api_predict(query)
        self.send_json({"error": "Route inconnue."}, 404)

    # -------------------------
    # Endpoints
    # -------------------------
    def api_matches(self) -> None:
        if not PREDICTIONS_PATH.exists():
            self.send_json(
                {
                    "error": "Aucun pronostic disponible.",
                    "fix": "Lance auto_today.bat pour générer les matchs du jour.",
                },
                404,
            )
            return

        payload = json.loads(PREDICTIONS_PATH.read_text(encoding="utf-8"))
        matches = payload if isinstance(payload, list) else payload.get("matches", [])
        day = next((m.get("date") for m in matches if m.get("date")), None) or date.today().isoformat()

        self.send_json(
            {
                "date": day,
                "count": len(matches),
                "matches": matches,
                "leagues": LEAGUES,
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
        home_input = (query.get("home") or [""])[0].strip()
        away_input = (query.get("away") or [""])[0].strip()
        league = (query.get("league") or [""])[0].strip() or None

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

        content_type = CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream")
        body = target.read_bytes()

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    # -------------------------
    # Utilitaires
    # -------------------------
    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args) -> None:
        print(f"[web] {self.address_string()} {fmt % args}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Interface web locale de prédiction.")
    parser.add_argument("--port", type=int, default=8000, help="Port d'écoute (défaut : 8000).")
    parser.add_argument("--host", default="127.0.0.1", help="Adresse d'écoute (défaut : 127.0.0.1).")
    args = parser.parse_args()

    try:
        server = ThreadingHTTPServer((args.host, args.port), Handler)
    except OSError as exc:
        print(f"Impossible de démarrer sur le port {args.port} : {exc}")
        print("Essaie un autre port : python web/server.py --port 8080")
        return

    print(f"Interface prête : http://{args.host}:{args.port}")
    print("Ctrl+C pour arrêter.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServeur arrêté.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
