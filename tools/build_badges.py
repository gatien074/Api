"""Télécharge les blasons de clubs et logos NBA depuis les API publiques ESPN.

Aucune clé requise. Les images sont stockées dans web/badges/ pour que
l'interface fonctionne hors ligne et sans dépendance externe.

Usage : python tools/build_badges.py
"""

from __future__ import annotations

import difflib
import json
import re
import sys
import unicodedata
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BADGE_DIR = ROOT / "web" / "badges"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/"

LEAGUES = [
    "soccer/eng.1", "soccer/esp.1", "soccer/ita.1", "soccer/ger.1", "soccer/fra.1",
    "soccer/ned.1", "soccer/bel.1", "soccer/por.1", "soccer/tur.1", "soccer/den.1",
    "soccer/swe.1", "soccer/nor.1", "soccer/aut.1", "soccer/cze.1", "soccer/gre.1",
    "soccer/cro.1", "soccer/srb.1", "soccer/pol.1", "soccer/rou.1", "soccer/hun.1",
    "soccer/slk.1", "soccer/slo.1", "soccer/bul.1", "soccer/uka.1", "soccer/isr.1",
    "soccer/kaz.1", "soccer/aze.1", "soccer/arm.1", "soccer/geo.1", "soccer/mlt.1",
    "soccer/isL.1", "soccer/fin.1", "soccer/ltu.1", "soccer/lva.1", "soccer/est.1",
    "soccer/blr.1", "soccer/mdova.1", "soccer/lux.1", "soccer/mne.1", "soccer/bih.1",
    "soccer/mkd.1", "soccer/alb.1", "soccer/san.1", "soccer/gib.1", "soccer/and.1",
    "soccer/fro.1", "soccer/sco.1", "soccer/irl.1", "soccer/uefa.champions",
    "soccer/uefa.europa", "soccer/uefa.conference", "basketball/nba",
]


def norm(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", text.casefold())


def fetch_json(url: str, timeout: int = 20) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def download(url: str, target: Path) -> bool:
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        data = urllib.request.urlopen(request, timeout=20).read()
        if len(data) < 150:
            return False
        target.write_bytes(data)
        return True
    except Exception:  # noqa: BLE001
        return False


def collect() -> tuple[dict, dict]:
    football_logos: dict[str, str] = {}
    nba_logos: dict[str, str] = {}
    for slug in LEAGUES:
        try:
            payload = fetch_json(ESPN + slug + "/teams")
        except Exception:  # noqa: BLE001 - ligue indisponible, on continue
            continue
        leagues = ((payload.get("sports") or [{}])[0].get("leagues") or [])
        teams = leagues[0].get("teams") or [] if leagues else []
        for item in teams:
            team = item.get("team") or {}
            name = team.get("displayName") or team.get("name")
            logo = (team.get("logos") or [{}])[0].get("href")
            if not name or not logo:
                continue
            target = nba_logos if slug == "basketball/nba" else football_logos
            target.setdefault(norm(name), logo)
            for alias in (team.get("shortDisplayName"), team.get("name"), team.get("abbreviation")):
                if alias:
                    target.setdefault(norm(alias), logo)
    return football_logos, nba_logos


def save_logos(logos: dict, names: list[str], prefix: str, fallback: dict | None = None) -> dict:
    BADGE_DIR.mkdir(parents=True, exist_ok=True)
    result: dict[str, dict] = {}
    keys = sorted(logos)
    for team in names:
        key = norm(team)
        url = logos.get(key)
        match = key
        if not url and keys:
            close = difflib.get_close_matches(key, keys, n=1, cutoff=0.72)
            if close:
                url, match = logos[close[0]], close[0]
        if not url:
            continue
        filename = f"{prefix}-{match[:40]}.png"
        target = BADGE_DIR / filename
        if target.exists() or download(url, target):
            result[team] = {"file": f"badges/{filename}", "source": "espn"}
    return result


def main() -> None:
    import joblib

    football_logos, nba_logos = collect()
    print("logos collectes :", len(football_logos), "football,", len(nba_logos), "NBA", flush=True)

    clubs = sorted(joblib.load(ROOT / "models" / "model.joblib")["team_stats"])
    badges = {
        "football": save_logos(football_logos, clubs, "club"),
        "nba": save_logos(
            nba_logos,
            ["Atlanta Hawks", "Boston Celtics", "Brooklyn Nets", "Charlotte Hornets", "Chicago Bulls",
             "Cleveland Cavaliers", "Dallas Mavericks", "Denver Nuggets", "Detroit Pistons",
             "Golden State Warriors", "Houston Rockets", "Indiana Pacers", "LA Clippers",
             "Los Angeles Lakers", "Memphis Grizzlies", "Miami Heat", "Milwaukee Bucks",
             "Minnesota Timberwolves", "New Orleans Pelicans", "New York Knicks",
             "Oklahoma City Thunder", "Orlando Magic", "Philadelphia 76ers", "Phoenix Suns",
             "Portland Trail Blazers", "Sacramento Kings", "San Antonio Spurs", "Toronto Raptors",
             "Utah Jazz", "Washington Wizards"],
            "nba",
        ),
    }
    (ROOT / "data" / "team_badges.json").write_text(
        json.dumps(badges, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )
    print("terminé :", len(badges["football"]), "clubs,", len(badges["nba"]), "équipes NBA")


if __name__ == "__main__":
    main()
