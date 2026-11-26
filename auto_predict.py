"""Script d'automatisation : prédit tous les matchs à venir (week-end, semaine, etc.).

Exemples :
    python auto_predict.py                       # Prédit les matchs des 7 prochains jours
    python auto_predict.py --days 3              # Prédit les 3 prochains jours
    python auto_predict.py --league 61           # Prédit uniquement la Ligue 1
    python auto_predict.py --api-key CLE --days 7  # Avec clé API
    python auto_predict.py --simulate 2024-08-15 # Simule des matchs d'une date passée
"""

import argparse
import os
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from prediction.api_client import FootballAPIClient
from prediction.goal_api_client import GoalAPIClient
from prediction.model import FootballModel
from prediction.teams import resolve_team

# Championnats supportés (id API-Sports, nom)
CHAMPIONATS = {
    61: "Ligue 1",
    39: "Premier League",
    140: "La Liga",
    78: "Bundesliga",
    135: "Serie A",
}

# IDs GOAL API
GOAL_LEAGUES = {
    "Ligue 1": "cmr77dvqg007crx06q1kaceyo",
    "Premier League": "cmr77dvkr005nrx06lp7rvp49",
    "La Liga": "cmr77dvnt006nrx063v3w622e",
    "Bundesliga": "cmr77dvgm0002rx06rt2uqxii",
    "Serie A": "cmr77dvpd006yrx06zig7907g",
    "Champions League": "cmr77dw3900f5rx06j05wgzv4",
    "UEFA Europa League": None,
}


def get_upcoming_matches(
    client,
    league_id,
    from_date: str,
    to_date: str,
    season: Optional[int] = None,
    provider: str = "apisports",
) -> List[Dict[str, Any]]:
    """Récupère tous les matchs à venir sur la période."""
    if provider == "goal":
        league_names = [league_id] if league_id else list(GOAL_LEAGUES)
        all_matches = []
        for league_name in league_names:
            try:
                lg = GOAL_LEAGUES.get(league_name, league_name)
                if lg is None:
                    lg = client.find_league_id(league_name)
                matches = client.get_upcoming_fixtures(lg, from_date, to_date, season=season)
                all_matches.extend(matches)
                print(f"API : {len(matches)} matchs {league_name} du {from_date} au {to_date}")
            except Exception as e:
                print(f"Erreur championnat {league_name} : {e}")
        return all_matches
    else:
        leagues = [league_id] if league_id else list(CHAMPIONATS.keys())
        all_matches = []
        for lg in leagues:
            try:
                matches = client.get_upcoming_fixtures(lg, from_date, to_date, season=season)
                all_matches.extend(matches)
                print(f"API : {len(matches)} matchs {CHAMPIONATS.get(lg, lg)} du {from_date} au {to_date}")
            except Exception as e:
                print(f"Erreur championnat {lg} : {e}")
        return all_matches


def get_past_matches(
    client,
    league_id,
    from_date: str,
    to_date: str,
    season: int,
    provider: str = "apisports",
) -> List[Dict[str, Any]]:
    """Récupère les matchs passés (pour simulation)."""
    if provider == "goal":
        league_names = [league_id] if league_id else list(GOAL_LEAGUES)
        all_matches = []
        for league_name in league_names:
            try:
                lg = GOAL_LEAGUES.get(league_name, league_name)
                if lg is None:
                    lg = client.find_league_id(league_name)
                matches = client.get_league_fixtures(lg, season, status="FT")
                filtered = [m for m in matches if from_date <= m["date"] <= to_date]
                all_matches.extend(filtered)
                print(f"API : {len(filtered)} matchs {league_name} du {from_date} au {to_date}")
            except Exception as e:
                print(f"Erreur championnat {league_name} : {e}")
        return all_matches
    else:
        leagues = [league_id] if league_id else list(CHAMPIONATS.keys())
        all_matches = []
        for lg in leagues:
            try:
                matches = client.get_league_fixtures(lg, season, status="FT")
                filtered = [m for m in matches if from_date <= m["date"] <= to_date]
                all_matches.extend(filtered)
                print(f"API : {len(filtered)} matchs {CHAMPIONATS.get(lg, lg)} du {from_date} au {to_date}")
            except Exception as e:
                print(f"Erreur championnat {lg} : {e}")
        return all_matches


def print_prediction(result: Dict[str, Any]) -> None:
    """Affiche une prédiction formatée."""
    home = result["home_team"]
    away = result["away_team"]
    print(f"\n⚽  {home}  vs  {away}  ({result.get('date', '')})")
    print(f"   Compétition : {result.get('league', 'Inconnue')}")
    print(f"   Buts attendus : {result['expected_home_goals']:.2f} - {result['expected_away_goals']:.2f}")
    score = result["most_likely_score"]
    print(
        f"   Score le plus probable : {score[0]} - {score[1]} "
        f"({result['best_probability'] * 100:.1f}%)"
    )
    home_p = result["home_win"]
    draw_p = result["draw"]
    away_p = result["away_win"]
    print(f"   Probabilités : {home} {home_p*100:.1f}% | Nul {draw_p*100:.1f}% | {away} {away_p*100:.1f}%")
    outcome_labels = {
        "home_win": f"victoire {home}",
        "draw": "match nul",
        "away_win": f"victoire {away}",
    }
    conditional = result["conditional_score"]
    print(
        f"   Résultat prédit : {outcome_labels[result['predicted_outcome']]} "
        f"→ score le plus probable {conditional[0]} - {conditional[1]} "
        f"({result['conditional_score_probability'] * 100:.1f}%)"
    )
    print(
        f"   Confiance données : {result['confidence_level']} "
        f"({result['confidence_score'] * 100:.0f}/100)"
    )
    if result.get("estimated_home_team") or result.get("estimated_away_team"):
        estimated = []
        if result["estimated_home_team"]:
            estimated.append(home)
        if result["estimated_away_team"]:
            estimated.append(away)
        print(f"   ⚠️ Estimation prudente : statistiques moyennes utilisées pour {', '.join(estimated)}.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Prédit automatiquement les matchs à venir.")
    parser.add_argument("--api-key", default=None, help="Clé API (ou variable APISPORTS_API_KEY / GOAL_API_KEY).")
    parser.add_argument("--provider", default="apisports", choices=["apisports", "goal"], help="Fournisseur API (défaut: apisports).")
    parser.add_argument(
        "--days",
        type=int,
        default=8,
        help="Nombre de jours après aujourd'hui à couvrir (défaut : 8).",
    )
    parser.add_argument(
        "--league",
        default=None,
        help="Championnat : 'Ligue 1', 'Premier League', 'La Liga', 'Bundesliga' ou 'Serie A'. "
        "Les compétitions UEFA sont aussi disponibles : 'Champions League' et 'UEFA Europa League'. "
        "Avec API-Sports, un ID numérique est aussi accepté.",
    )
    parser.add_argument("--model", default="models/model.joblib", help="Chemin du modèle entraîné.")
    parser.add_argument("--output", default=None, help="Fichier de sortie pour les résultats (optionnel).")
    parser.add_argument("--simulate", default=None, help="Simule des matchs d'une date passée (YYYY-MM-DD).")
    parser.add_argument(
        "--estimate-new-teams",
        action="store_true",
        help="Prédit aussi les clubs absents du modèle avec des statistiques moyennes de leur championnat.",
    )
    args = parser.parse_args()

    # Charger le modèle
    if not os.path.exists(args.model):
        print(f"Erreur : modèle introuvable ({args.model}). Lance d'abord : python train.py")
        return
    model = FootballModel.load(args.model)
    print(f"Modèle chargé : {len(model.team_stats)} équipes")

    # Calculer la période
    today = date.today()
    if args.simulate:
        # Mode simulation : date passée
        sim_date = datetime.strptime(args.simulate, "%Y-%m-%d").date()
        from_str = sim_date.strftime("%Y-%m-%d")
        to_str = (sim_date + timedelta(days=args.days)).strftime("%Y-%m-%d")
        season = sim_date.year if sim_date.month >= 7 else sim_date.year - 1
        print(f"Mode simulation : {from_str} → {to_str} (saison {season})")
    else:
        to_date = today + timedelta(days=args.days)
        from_str = today.strftime("%Y-%m-%d")
        to_str = to_date.strftime("%Y-%m-%d")
        # Saison actuelle
        season = today.year if today.month >= 7 else today.year - 1
        print(f"Mode prédiction : {from_str} → {to_str} (saison {season})")

    # Récupérer les matchs
    api_key = args.api_key or os.environ.get("APISPORTS_API_KEY") or os.environ.get("GOAL_API_KEY") or os.environ.get("FOOTBALL_API_KEY") or ""
    if not api_key:
        print("Erreur : aucune clé API fournie.")
        print("Utilise : python auto_predict.py --api-key VOTRE_CLE")
        print("Ou définis la variable d'environnement APISPORTS_API_KEY / GOAL_API_KEY.")
        return

    if args.provider == "goal":
        client = GoalAPIClient(api_key)
        if args.league:
            league_aliases = {
                "ligue 1": "Ligue 1",
                "ligue1": "Ligue 1",
                "l1": "Ligue 1",
                "premier league": "Premier League",
                "pl": "Premier League",
                "la liga": "La Liga",
                "laliga": "La Liga",
                "bundesliga": "Bundesliga",
                "bl": "Bundesliga",
                "serie a": "Serie A",
                "seriea": "Serie A",
                "champions league": "Champions League",
                "ligue des champions": "Champions League",
                "ldc": "Champions League",
                "ucl": "Champions League",
                "europa league": "UEFA Europa League",
                "uefa europa league": "UEFA Europa League",
                "ligue europa": "UEFA Europa League",
                "uel": "UEFA Europa League",
            }
            requested = league_aliases.get(args.league.strip().lower(), args.league)
            if requested not in GOAL_LEAGUES:
                print(f"Erreur : championnat GOAL API inconnu : {args.league}")
                print(f"Choix possibles : {', '.join(GOAL_LEAGUES)}")
                return
            args.league = requested
    else:
        client = FootballAPIClient(api_key)
        if args.league:
            try:
                args.league = int(args.league)
            except ValueError:
                print("Erreur : avec API-Sports, --league doit être un ID numérique (ex. 61 pour Ligue 1).")
                return

    if args.simulate:
        matches = get_past_matches(client, args.league, from_str, to_str, season, provider=args.provider)
    else:
        matches = get_upcoming_matches(client, args.league, from_str, to_str, season=season, provider=args.provider)

    if not matches:
        print(f"Aucun match trouvé entre {from_str} et {to_str}.")
        if not args.simulate and args.provider == "apisports":
            print("\n💡 Note : Le plan gratuit API-Sports limite l'accès aux saisons 2022-2024.")
            print("   Pour prédire des matchs à venir, il faut un plan payant.")
            print("   Pour tester, utilise : python auto_predict.py --simulate 2024-08-15")
        return

    print(f"\n{'='*60}")
    print(f"PRÉDICTIONS AUTOMATIQUES - {len(matches)} matchs")
    print(f"Période : {from_str} → {to_str}")
    print(f"{'='*60}")

    results = []
    for m in matches:
        home = resolve_team(m["home_team"], list(model.team_stats.keys()))
        away = resolve_team(m["away_team"], list(model.team_stats.keys()))
        if (home not in model.team_stats or away not in model.team_stats) and not args.estimate_new_teams:
            print(f"\n⚠️  {m['home_team']} vs {m['away_team']} : équipe inconnue, ignoré.")
            continue
        try:
            result = model.predict_match(
                home,
                away,
                league=m["league"],
                allow_estimated_teams=args.estimate_new_teams,
            )
            result["date"] = m["date"]
            result["league"] = m["league"]
            if not args.simulate:
                result["actual_score"] = None
            else:
                result["actual_score"] = f"{int(m['home_score'])}-{int(m['away_score'])}"
            print_prediction(result)
            if args.simulate:
                print(f"   Score réel : {result['actual_score']}")
            results.append(result)
        except Exception as e:
            print(f"\n⚠️  Erreur prédiction {m['home_team']} vs {m['away_team']} : {e}")

    # Sauvegarde optionnelle
    if args.output and results:
        import json
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False, default=str)
        print(f"\nRésultats sauvegardés dans {args.output}")


if __name__ == "__main__":
    main()
