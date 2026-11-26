"""Diagnostic de la connexion a l API Football."""

import argparse
import os

import requests

BASE_URL = "https://v3.football.api-sports.io"
TIMEOUT = 30


def main() -> None:
    parser = argparse.ArgumentParser(description="Diagnostique la connexion a l API Football.")
    parser.add_argument("--api-key", default=None, help="Cle API (ou variable APISPORTS_API_KEY).")
    args = parser.parse_args()

    api_key = args.api_key or os.environ.get("APISPORTS_API_KEY") or os.environ.get("FOOTBALL_API_KEY") or ""
    headers = {
        "x-apisports-key": api_key,
        "Accept": "application/json",
    }

    print(f"Cle API : {api_key[:12]}... (defaut vers domaine officiel v3.football.api-sports.io)")

    tests = [
        ("statut du compte", f"{BASE_URL}/status", {}),
        ("ligues disponibles", f"{BASE_URL}/leagues", {}),
        ("fixtures saison 2025", f"{BASE_URL}/fixtures", {"season": 2025}),
        ("fixtures championnat 39 (Premier League)", f"{BASE_URL}/fixtures", {"league": 39, "season": 2025}),
        ("fixtures championnat 61 (Ligue 1)", f"{BASE_URL}/fixtures", {"league": 61, "season": 2025}),
        ("equipe 33 (Arsenal)", f"{BASE_URL}/teams/33", {}),
        ("classement championnat 39", f"{BASE_URL}/standings/39", {}),
    ]

    for name, url, params in tests:
        try:
            r = requests.get(url, headers=headers, params=params, timeout=TIMEOUT)
            data = r.json()
            if r.status_code == 200 and data.get("errors", {}).get("token"):
                print(f"[ER ] {name} -> {data['errors']['token']}")
            else:
                print(f"[OK ] {name} -> HTTP {r.status_code} ({data.get('results', '?')} resultats)")
        except Exception as e:
            print(f"[ER ] {name} -> Erreur : {e}")


if __name__ == "__main__":
    main()