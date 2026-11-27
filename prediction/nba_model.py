"""Modèle NBA : scores et probabilité de victoire.

Entraîné sur les résultats historiques ESPN (sans clé). Contrairement au
football, il n'y a pas de match nul : on prédit un vainqueur, deux scores et
un écart. Les probabilités sont calibrées sur une période de test chronologique.

Usage :
    python -m prediction.nba_model --train
    python -c "from prediction.nba_model import predict_game; print(predict_game('Boston Celtics','New York Knicks'))"
"""

from __future__ import annotations

import argparse
import json
import math
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import log_loss, mean_absolute_error
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent.parent
MODEL_PATH = ROOT / "models" / "nba_model.joblib"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"


FEATURE_NAMES = [
    "Biais",
    "Buts marqués / match (format NBA)",
    "Points encaissés / match",
    "Adversaire : points marqués / match",
    "Adversaire : points encaissés / match",
    "Écart de points sur 5 matchs",
    "Adversaire : écart de points sur 5 matchs",
    "Différence Elo / 100",
    "Elo / 100",
    "Elo adverse / 100",
    "Points marqués dans le contexte du match",
    "Points encaissés dans le contexte du match",
    "Points marqués par l'adversaire dans son contexte",
    "Points encaissés par l'adversaire dans son contexte",
    "Jours de repos",
    "Jours de repos de l'adversaire",
    "Couverture des données",
    "Couverture des données (adversaire)",
    "Taux de points de la ligue",
]


def _get(url: str, timeout: int = 25) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def fetch_teams() -> Dict[str, str]:
    payload = _get(ESPN + "/teams")
    leagues = ((payload.get("sports") or [{}])[0].get("leagues") or [])
    teams = leagues[0].get("teams") or [] if leagues else []
    return {
        str(team["team"]["id"]): team["team"].get("displayName") or team["team"]["name"]
        for team in teams
    }


def fetch_history(seasons: List[int]) -> List[Dict[str, Any]]:
    """Résultats NBA terminés, dédupliqués, sur plusieurs saisons."""
    teams = fetch_teams()
    games: Dict[tuple, Dict[str, Any]] = {}
    for season in seasons:
        for team_id, name in teams.items():
            url = f"{ESPN}/teams/{team_id}/schedule?season={season}"
            try:
                payload = _get(url)
            except Exception:  # noqa: BLE001
                continue
            for event in payload.get("events") or []:
                comp = (event.get("competitions") or [{}])[0]
                status = comp.get("status") or {}
                if not (status.get("type") or {}).get("completed"):
                    continue
                competitors = comp.get("competitors") or []
                home = next((c for c in competitors if c.get("homeAway") == "home"), None)
                away = next((c for c in competitors if c.get("homeAway") == "away"), None)
                if not home or not away:
                    continue

                def points(team: dict) -> Optional[float]:
                    raw = (team.get("score") or {}).get("value")
                    try:
                        return float(raw)
                    except (TypeError, ValueError):
                        return None

                hs, as_ = points(home), points(away)
                if hs is None or as_ is None:
                    continue
                home_name = home["team"].get("displayName") or home["team"]["name"]
                away_name = away["team"].get("displayName") or away["team"]["name"]
                day = str(event.get("date") or "")[:10]
                games[(day, home_name, away_name)] = {
                    "date": day,
                    "league": "NBA",
                    "home_team": home_name,
                    "away_team": away_name,
                    "home_score": hs,
                    "away_score": as_,
                }
    return sorted(games.values(), key=lambda g: g["date"])


def new_state() -> Dict[str, Any]:
    return {
        "played": 0,
        "scored": 0.0,
        "allowed": 0.0,
        "home_scored": 0.0,
        "home_allowed": 0.0,
        "home_played": 0,
        "away_scored": 0.0,
        "away_allowed": 0.0,
        "away_played": 0,
        "form": [],
        "elo": 1500.0,
        "last_date": None,
    }


def team_features(
    team: str,
    opponent: str,
    is_home: bool,
    states: Dict[str, Dict[str, Any]],
    league_rate: float,
) -> np.ndarray:
    s = states.get(team) or new_state()
    o = states.get(opponent) or new_state()
    played = max(s["played"], 1)
    o_played = max(o["played"], 1)

    def avg(value: float, count: int, default: float) -> float:
        return value / count if count else default

    form = s["form"][-5:]
    o_form = o["form"][-5:]
    form_diff = sum(form) / len(form) if form else 0.0
    o_form_diff = sum(o_form) / len(o_form) if o_form else 0.0

    if is_home:
        venue_scored = avg(s["home_scored"], s["home_played"], s["scored"] / played)
        venue_allowed = avg(s["home_allowed"], s["home_played"], s["allowed"] / played)
        opp_scored = avg(o["away_scored"], o["away_played"], o["scored"] / o_played)
        opp_allowed = avg(o["away_allowed"], o["away_played"], o["allowed"] / o_played)
    else:
        venue_scored = avg(s["away_scored"], s["away_played"], s["scored"] / played)
        venue_allowed = avg(s["away_allowed"], s["away_played"], s["allowed"] / played)
        opp_scored = avg(o["home_scored"], o["home_played"], o["scored"] / o_played)
        opp_allowed = avg(o["home_allowed"], o["home_played"], o["allowed"] / o_played)

    last = datetime.strptime(s["last_date"], "%Y-%m-%d") if s["last_date"] else None
    o_last = datetime.strptime(o["last_date"], "%Y-%m-%d") if o["last_date"] else None
    day = datetime.strptime(league_rate["date"], "%Y-%m-%d") if league_rate.get("date") else None
    rest = (day - last).days if day and last else 2
    o_rest = (day - o_last).days if day and o_last else 2

    return np.array(
        [
            1.0,
            s["scored"] / played,
            s["allowed"] / played,
            o["scored"] / o_played,
            o["allowed"] / o_played,
            form_diff,
            o_form_diff,
            (s["elo"] - o["elo"]) / 100.0,
            s["elo"] / 100.0,
            o["elo"] / 100.0,
            venue_scored,
            venue_allowed,
            opp_scored,
            opp_allowed,
            min(rest, 7),
            min(o_rest, 7),
            min(s["played"] / 25.0, 1.0),
            min(o["played"] / 25.0, 1.0),
            league_rate["value"],
        ],
        dtype=float,
    )


def build_dataset(games: List[Dict[str, Any]]):
    states: Dict[str, Dict[str, Any]] = {}
    X_home, X_away, y_home, y_away, y_win = [], [], [], [], []
    league_points = 110.0
    league_count = 0

    for game in games:
        home, away = game["home_team"], game["away_team"]
        states.setdefault(home, new_state())
        states.setdefault(away, new_state())
        rate = {"value": league_points, "date": game["date"]}
        X_home.append(team_features(home, away, True, states, rate))
        X_away.append(team_features(away, home, False, states, rate))
        y_home.append(game["home_score"])
        y_away.append(game["away_score"])
        y_win.append(1 if game["home_score"] > game["away_score"] else 0)

        total = game["home_score"] + game["away_score"]
        league_points = (league_points * league_count + total) / (league_count + 1)
        league_count += 1

        margin = game["home_score"] - game["away_score"]
        expected = 1 / (1 + 10 ** (-margin / 400.0))
        shift = 20.0 * (expected - (0.5 if margin > 0 else 0.5))
        states[home]["elo"] += shift
        states[away]["elo"] -= shift

        for team, opp, scored, allowed, is_home in (
            (home, away, game["home_score"], game["away_score"], True),
            (away, home, game["away_score"], game["home_score"], False),
        ):
            st = states[team]
            st["played"] += 1
            st["scored"] += scored
            st["allowed"] += allowed
            st["form"].append(scored - allowed)
            st["last_date"] = game["date"]
            if is_home:
                st["home_played"] += 1
                st["home_scored"] += scored
                st["home_allowed"] += allowed
            else:
                st["away_played"] += 1
                st["away_scored"] += scored
                st["away_allowed"] += allowed

    return (
        np.array(X_home),
        np.array(X_away),
        np.array(y_home),
        np.array(y_away),
        np.array(y_win),
        states,
        league_points,
    )


def train(seasons: Optional[List[int]] = None) -> Dict[str, Any]:
    seasons = seasons or [2023, 2024, 2025]
    print(f"Récupération des saisons {seasons}…")
    games = fetch_history(seasons)
    print(f"{len(games)} matchs terminés")
    if len(games) < 500:
        raise RuntimeError("Historique NBA insuffisant pour entraîner le modèle.")

    Xh, Xa, yh, ya, yw, states, league_rate = build_dataset(games)
    split = int(len(games) * 0.8)
    Xh_tr, Xh_te = Xh[:split], Xh[split:]
    Xa_tr, Xa_te = Xa[:split], Xa[split:]
    yh_tr, yh_te = yh[:split], yh[split:]
    ya_tr, ya_te = ya[:split], ya[split:]
    yw_tr, yw_te = yw[:split], yw[split:]

    home_model = make_pipeline(StandardScaler(), Ridge(alpha=12.0)).fit(Xh_tr, yh_tr)
    away_model = make_pipeline(StandardScaler(), Ridge(alpha=12.0)).fit(Xa_tr, ya_tr)
    win_model = LogisticRegression(C=0.35, max_iter=2000).fit(np.vstack([Xh_tr, Xa_tr]), np.concatenate([yw_tr, 1 - yw_tr]))

    pred_h = home_model.predict(Xh_te)
    pred_a = away_model.predict(Xa_te)
    win_p = win_model.predict_proba(Xh_te)[:, 1]
    z = (0.5 - (pred_h - pred_a)) / (12.0 * math.sqrt(2))
    score_win = 1 - 0.5 * (1 + np.array([math.erf(float(value)) for value in z]))
    blended = 0.6 * win_p + 0.4 * score_win
    accuracy = float(np.mean((blended >= 0.5).astype(int) == yw_te))
    mae = float((mean_absolute_error(yh_te, pred_h) + mean_absolute_error(ya_te, pred_a)) / 2)
    loss = float(log_loss(yw_te, np.clip(blended, 0.01, 0.99)))
    print(f"Test chronologique ({len(yw_te)} matchs) : victoire {accuracy:.1%}, erreur points {mae:.2f}, log loss {loss:.3f}")

    bundle = {
        "version": "1.0",
        "home_model": home_model,
        "away_model": away_model,
        "win_model": win_model,
        "team_stats": states,
        "league_rate": league_rate,
        "feature_names": FEATURE_NAMES,
        "metadata": {
            "games": len(games),
            "seasons": seasons,
            "test_games": len(yw_te),
            "test_accuracy": accuracy,
            "test_mae_points": mae,
            "test_log_loss": loss,
            "trained_at": datetime.now().isoformat(timespec="seconds"),
        },
    }
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = MODEL_PATH.with_suffix(".joblib.tmp")
    joblib.dump(bundle, tmp)
    tmp.replace(MODEL_PATH)
    print(f"Modèle sauvegardé : {MODEL_PATH}")
    return bundle


_model = None


def get_model() -> Dict[str, Any]:
    global _model
    if _model is None:
        if not MODEL_PATH.exists():
            raise FileNotFoundError("Modèle NBA absent. Lance : python -m prediction.nba_model --train")
        _model = joblib.load(MODEL_PATH)
    return _model


def _stats_dict(name: str, model: Dict[str, Any]) -> Dict[str, Any]:
    st = model["team_stats"].get(name) or new_state()
    played = max(st["played"], 1)
    return {
        "team": name,
        "played": st["played"],
        "avg_scored": round(st["scored"] / played, 2),
        "avg_allowed": round(st["allowed"] / played, 2),
        "form": round(sum(st["form"][-5:]) / max(len(st["form"][-5:]), 1), 2),
        "elo": round(st["elo"], 1),
    }


def predict_game(home: str, away: str) -> Dict[str, Any]:
    """Prédiction NBA : scores, vainqueur, écart et total de points."""
    model = get_model()
    rate = {"value": model["league_rate"], "date": datetime.now().strftime("%Y-%m-%d")}
    xh = team_features(home, away, True, model["team_stats"], rate).reshape(1, -1)
    xa = team_features(away, home, False, model["team_stats"], rate).reshape(1, -1)
    ph = float(model["home_model"].predict(xh)[0])
    pa = float(model["away_model"].predict(xa)[0])
    clf = float(model["win_model"].predict_proba(xh)[0, 1])
    score_win = 1 - 0.5 * (1 + math.erf((0.5 - (ph - pa)) / (12.0 * math.sqrt(2))))
    win = 0.6 * clf + 0.4 * score_win
    win = float(min(max(win, 0.02), 0.98))
    margin = abs(ph - pa)
    coverage = min(
        min((model["team_stats"].get(home) or new_state())["played"],
            (model["team_stats"].get(away) or new_state())["played"]) / 25.0,
        1.0,
    )
    confidence = float(min(0.95, 0.55 * coverage + 0.45 * min(margin / 20.0, 1.0)))
    level = "élevée" if confidence >= 0.7 else ("modérée" if confidence >= 0.42 else "faible")

    return {
        "league": "NBA",
        "home_team": home,
        "away_team": away,
        "home_score": round(ph, 1),
        "away_score": round(pa, 1),
        "home_win": round(win, 4),
        "away_win": round(1 - win, 4),
        "predicted_winner": home if win >= 0.5 else away,
        "spread": round(ph - pa, 1),
        "total_points": round(ph + pa, 1),
        "confidence_score": round(confidence, 3),
        "confidence_level": level,
        "home_stats": _stats_dict(home, model),
        "away_stats": _stats_dict(away, model),
        "feature_names": FEATURE_NAMES,
        "features_home": xh[0].tolist(),
        "features_away": xa[0].tolist(),
    }


def update_live(prediction: Dict[str, Any], game: Dict[str, Any]) -> Dict[str, Any]:
    """Projette le score final d'un match NBA déjà commencé."""
    if not prediction:
        return prediction
    result = dict(prediction)
    try:
        period = int(game.get("period") or 1)
    except (TypeError, ValueError):
        period = 1
    clock = str(game.get("clock") or "")
    minutes = 0.0
    if ":" in clock:
        try:
            mm, ss = clock.split(":", 1)
            minutes = int(mm) + int(float(ss)) / 60.0
        except ValueError:
            minutes = 0.0
    remaining = max(0.1, (4 - max(1, min(period, 4))) * 12 + minutes)
    if game.get("status") == "FINISHED":
        remaining = 0.0
    scale = remaining / 48.0

    current_h = float(game.get("home_score") or 0)
    current_a = float(game.get("away_score") or 0)
    rest_h = float(prediction["home_score"]) * scale
    rest_a = float(prediction["away_score"]) * scale
    final_h, final_a = current_h + rest_h, current_a + rest_a
    diff = final_h - final_a
    win = 1 - 0.5 * (1 + math.erf((0.5 - diff) / (12.0 * math.sqrt(2))))
    win = float(min(max(win, 0.02), 0.98))

    result.update(
        {
            "home_score": round(final_h, 1),
            "away_score": round(final_a, 1),
            "home_win": round(win, 4),
            "away_win": round(1 - win, 4),
            "predicted_winner": prediction["home_team"] if win >= 0.5 else prediction["away_team"],
            "spread": round(diff, 1),
            "total_points": round(final_h + final_a, 1),
            "live": {
                "minute": round(48 - remaining, 1),
                "period": period,
                "score": [int(current_h), int(current_a)],
                "points_remaining": [round(rest_h, 1), round(rest_a, 1)],
            },
        }
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Entraînement du modèle NBA.")
    parser.add_argument("--train", action="store_true", help="Entraîne le modèle.")
    parser.add_argument("--seasons", default="2023,2024,2025", help="Saisons ESPN (année de début).")
    parser.add_argument("--predict", nargs=2, metavar=("DOMICILE", "EXTÉRIEUR"))
    args = parser.parse_args()
    if args.train:
        train([int(s) for s in args.seasons.split(",") if s.strip()])
    if args.predict:
        print(json.dumps(predict_game(*args.predict), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
