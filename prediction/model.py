"""Modèle de prédiction : régression de Poisson pour les buts + calcul des probabilités."""

import os
import pickle
from typing import Any, Dict, List, Optional

import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import PoissonRegressor
from sklearn.model_selection import TimeSeriesSplit

from .elo import DEFAULT_K, DEFAULT_RATING, DEFAULT_HOME_ADVANTAGE, update_ratings
from .features import FEATURE_NAMES, build_team_features
from .scoring import compute_outcomes
from .stats import FormStats, TeamStats, compute_team_stats

MODEL_VERSION = "2.0"
FEATURE_VERSION = 2


class FootballModel:
    """Modèle de prédiction de buts et de résultats de matchs de football."""

    def __init__(
        self,
        home_regressor: PoissonRegressor,
        away_regressor: PoissonRegressor,
        classifier: RandomForestClassifier,
        team_stats: Dict[str, TeamStats],
        team_leagues: Dict[str, str],
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.home_regressor = home_regressor
        self.away_regressor = away_regressor
        self.classifier = classifier
        self.team_stats = team_stats
        self.team_leagues = team_leagues
        self.metadata = metadata or {}

    # ------------------------------------------------------------------ Entraînement
    @classmethod
    def train(
        cls,
        matches: List[Dict[str, Any]],
        initial_ratings: dict = None,
        k: float = DEFAULT_K,
        home_advantage: float = DEFAULT_HOME_ADVANTAGE,
        alpha: float = 1.0,
        max_iter: int = 300,
    ) -> "FootballModel":
        """Entraîne les modèles de régression de Poisson sur l'historique des matchs."""
        sorted_matches = sorted(matches, key=lambda m: m["date"])

        ratings: Dict[str, float] = dict(initial_ratings or {})
        by_team: Dict[str, List[Any]] = {}
        for m in sorted_matches:
            by_team.setdefault(m["home_team"], []).append((m["date"], m))
            by_team.setdefault(m["away_team"], []).append((m["date"], m))
        for team in by_team:
            by_team[team].sort(key=lambda x: x[0])

        def matches_before(team: str, before_date):
            return [m for (d, m) in by_team.get(team, []) if d < before_date]

        home_X: List[Any] = []
        home_y: List[float] = []
        away_X: List[Any] = []
        away_y: List[float] = []
        league_goal_totals: Dict[str, float] = {}
        league_match_counts: Dict[str, int] = {}
        total_goals = 0.0
        total_matches = 0

        for m in sorted_matches:
            home_before = matches_before(m["home_team"], m["date"])
            away_before = matches_before(m["away_team"], m["date"])
            home_stats = compute_team_stats(
                m["home_team"], home_before, m["league"], ratings.get(m["home_team"], DEFAULT_RATING)
            )
            away_stats = compute_team_stats(
                m["away_team"], away_before, m["league"], ratings.get(m["away_team"], DEFAULT_RATING)
            )
            league = m["league"]
            if league_match_counts.get(league, 0):
                league_goal_rate = league_goal_totals[league] / (2.0 * league_match_counts[league])
            elif total_matches:
                league_goal_rate = total_goals / (2.0 * total_matches)
            else:
                league_goal_rate = 1.25

            home_X.append(
                build_team_features(
                    home_stats,
                    away_stats,
                    league,
                    is_home=True,
                    league_goals_per_team=league_goal_rate,
                    feature_version=FEATURE_VERSION,
                )
            )
            home_y.append(m["home_score"])
            away_X.append(
                build_team_features(
                    away_stats,
                    home_stats,
                    league,
                    is_home=False,
                    league_goals_per_team=league_goal_rate,
                    feature_version=FEATURE_VERSION,
                )
            )
            away_y.append(m["away_score"])
            update_ratings(ratings, m["home_team"], m["away_team"], m["home_score"], m["away_score"])
            match_goals = m["home_score"] + m["away_score"]
            league_goal_totals[league] = league_goal_totals.get(league, 0.0) + match_goals
            league_match_counts[league] = league_match_counts.get(league, 0) + 1
            total_goals += match_goals
            total_matches += 1

        home_regressor = PoissonRegressor(alpha=alpha, max_iter=max_iter)
        away_regressor = PoissonRegressor(alpha=alpha, max_iter=max_iter)
        home_regressor.fit(np.array(home_X), np.array(home_y))
        away_regressor.fit(np.array(away_X), np.array(away_y))

        # Classification du résultat du match : Victoire / Nul / Défaite
        # 0 = victoire équipe à domicile, 1 = nul, 2 = victoire extérieur
        outcomes = []
        for i in range(len(home_y)):
            if home_y[i] > away_y[i]:
                outcomes.append(0)
            elif home_y[i] == away_y[i]:
                outcomes.append(1)
            else:
                outcomes.append(2)
        X = np.array(home_X)
        y = np.array(outcomes)
        base_classifier = RandomForestClassifier(
            n_estimators=500,
            max_depth=8,
            min_samples_leaf=3,
            class_weight="balanced_subsample",
            random_state=42,
            n_jobs=-1,
        )
        classifier: Any = base_classifier
        classifier_calibrated = False

        # La calibration ne mélange pas le futur dans le passé : on emploie
        # uniquement des folds chronologiques lorsqu'ils contiennent les trois
        # classes (domicile, nul, extérieur).
        if len(y) >= 120 and len(set(y)) == 3:
            time_splits = list(TimeSeriesSplit(n_splits=3).split(X))
            classes = set(y.tolist())
            calibration_possible = all(
                set(y[train_idx].tolist()) == classes and set(y[test_idx].tolist()) == classes
                for train_idx, test_idx in time_splits
            )
            if calibration_possible:
                classifier = CalibratedClassifierCV(
                    estimator=base_classifier,
                    method="sigmoid",
                    cv=time_splits,
                    ensemble=True,
                )
                classifier_calibrated = True
        classifier.fit(X, y)

        team_stats: Dict[str, TeamStats] = {}
        team_leagues: Dict[str, str] = {}
        for team, entries in by_team.items():
            all_matches = [m for (d, m) in entries]
            league = all_matches[-1]["league"] if all_matches else "Inconnu"
            team_stats[team] = compute_team_stats(team, all_matches, league, ratings.get(team, DEFAULT_RATING))
            team_leagues[team] = league

        league_goals_per_team = {
            league: league_goal_totals[league] / (2.0 * league_match_counts[league])
            for league in league_match_counts
            if league_match_counts[league]
        }
        global_goals_per_team = total_goals / (2.0 * total_matches) if total_matches else 1.25

        return cls(
            home_regressor=home_regressor,
            away_regressor=away_regressor,
            classifier=classifier,
            team_stats=team_stats,
            team_leagues=team_leagues,
            metadata={
                "version": MODEL_VERSION,
                "feature_version": FEATURE_VERSION,
                "matches_used": len(sorted_matches),
                "home_advantage": home_advantage,
                "league_goals_per_team": league_goals_per_team,
                "global_goals_per_team": global_goals_per_team,
                "classifier_calibrated": classifier_calibrated,
                # Le modèle de buts et le classifieur sont combinés pour des
                # probabilités moins extrêmes et mieux calibrées.
                "classifier_weight": 0.45,
            },
        )

    # ------------------------------------------------------------------ Prédiction
    def _estimated_team_stats(self, team: str, league: str) -> TeamStats:
        """Construit un profil moyen lorsque l'équipe n'est pas dans le modèle.

        Cette estimation est destinée aux clubs promus ou nouvellement ajoutés
        par une API. Elle doit être interprétée avec prudence.
        """
        comparable = [stats for stats in self.team_stats.values() if stats.league == league]
        if not comparable:
            comparable = list(self.team_stats.values())
        if not comparable:
            raise ValueError("Aucune statistique disponible pour créer une estimation.")

        def average(attribute: str) -> float:
            return float(np.mean([getattr(stats, attribute) for stats in comparable]))

        recent_points = float(
            np.mean([stats.form.points for stats in comparable if stats.form is not None])
        )
        recent_scored = float(
            np.mean([stats.form.goals_scored for stats in comparable if stats.form is not None])
        )
        recent_conceded = float(
            np.mean([stats.form.goals_conceded for stats in comparable if stats.form is not None])
        )
        return TeamStats(
            team=team,
            league=league,
            avg_scored=average("avg_scored"),
            avg_conceded=average("avg_conceded"),
            elo=average("elo"),
            form=FormStats(
                results=[],
                points=recent_points,
                goals_scored=recent_scored,
                goals_conceded=recent_conceded,
            ),
        )

    def predict_match(
        self,
        home_team: str,
        away_team: str,
        league: Optional[str] = None,
        allow_estimated_teams: bool = False,
    ) -> Dict[str, Any]:
        """Prédit les buts attendus et les probabilités pour un match donné."""
        home_stats = self.team_stats.get(home_team)
        away_stats = self.team_stats.get(away_team)
        league = league or (home_stats.league if home_stats is not None else None) or (
            away_stats.league if away_stats is not None else None
        ) or "Inconnu"

        if home_stats is None or away_stats is None:
            if not allow_estimated_teams:
                raise KeyError(
                    f"Équipe inconnue. Équipes disponibles : {sorted(self.team_stats.keys())}"
                )
            if home_stats is None:
                home_stats = self._estimated_team_stats(home_team, league)
            if away_stats is None:
                away_stats = self._estimated_team_stats(away_team, league)

        feature_version = int(self.metadata.get("feature_version", 1))
        league_rates = self.metadata.get("league_goals_per_team", {})
        league_goal_rate = float(
            league_rates.get(league, self.metadata.get("global_goals_per_team", 1.25))
        )
        x_home = build_team_features(
            home_stats,
            away_stats,
            league,
            is_home=True,
            league_goals_per_team=league_goal_rate,
            feature_version=feature_version,
        ).reshape(1, -1)
        x_away = build_team_features(
            away_stats,
            home_stats,
            league,
            is_home=False,
            league_goals_per_team=league_goal_rate,
            feature_version=feature_version,
        ).reshape(1, -1)
        lambda_home = float(self.home_regressor.predict(x_home)[0])
        lambda_away = float(self.away_regressor.predict(x_away)[0])

        outcome = compute_outcomes(lambda_home, lambda_away)

        # Probabilités de résultat issues du classifieur (victoire / nul / défaite)
        proba = self.classifier.predict_proba(x_home)[0]
        classes = list(self.classifier.classes_)
        home_p_clf = float(proba[classes.index(0)]) if 0 in classes else 0.0
        draw_p_clf = float(proba[classes.index(1)]) if 1 in classes else 0.0
        away_p_clf = float(proba[classes.index(2)]) if 2 in classes else 0.0

        classifier_weight = float(self.metadata.get("classifier_weight", 1.0))
        home_probability = (
            classifier_weight * home_p_clf + (1.0 - classifier_weight) * outcome["home_win"]
        )
        draw_probability = classifier_weight * draw_p_clf + (1.0 - classifier_weight) * outcome["draw"]
        away_probability = (
            classifier_weight * away_p_clf + (1.0 - classifier_weight) * outcome["away_win"]
        )
        data_coverage = min(min(home_stats.played, away_stats.played) / 12.0, 1.0)
        outcome_margin = max(home_probability, draw_probability, away_probability) - sorted(
            [home_probability, draw_probability, away_probability]
        )[-2]
        confidence_score = 0.65 * data_coverage + 0.35 * outcome_margin
        confidence_level = "élevée" if confidence_score >= 0.70 else (
            "modérée" if confidence_score >= 0.42 else "faible"
        )

        blended = {
            "home_win": home_probability,
            "draw": draw_probability,
            "away_win": away_probability,
        }
        predicted_outcome = max(blended, key=lambda key: blended[key])
        conditional_score = outcome["most_likely_score_by_outcome"][predicted_outcome]

        return {
            "home_team": home_team,
            "away_team": away_team,
            "league": league,
            "lambda_home": lambda_home,
            "lambda_away": lambda_away,
            "expected_home_goals": lambda_home,
            "expected_away_goals": lambda_away,
            "home_win": home_probability,
            "draw": draw_probability,
            "away_win": away_probability,
            "classifier_home_win": home_p_clf,
            "classifier_draw": draw_p_clf,
            "classifier_away_win": away_p_clf,
            "poisson_home_win": outcome["home_win"],
            "poisson_draw": outcome["draw"],
            "poisson_away_win": outcome["away_win"],
            "most_likely_score": outcome["most_likely_score"],
            "best_probability": outcome["best_probability"],
            "sorted_scores": outcome["sorted_scores"],
            "predicted_outcome": predicted_outcome,
            "most_likely_score_by_outcome": outcome["most_likely_score_by_outcome"],
            "conditional_score": conditional_score["score"],
            "conditional_score_probability": conditional_score["probability"],
            "confidence_score": confidence_score,
            "confidence_level": confidence_level,
            "data_coverage": data_coverage,
            "feature_names": FEATURE_NAMES if feature_version == 2 else None,
            "features_home": x_home[0].tolist(),
            "features_away": x_away[0].tolist(),
            "home_stats": self._stats_dict(home_stats),
            "away_stats": self._stats_dict(away_stats),
            "estimated_home_team": home_team not in self.team_stats,
            "estimated_away_team": away_team not in self.team_stats,
        }

    @staticmethod
    def _stats_dict(stats: TeamStats) -> Dict[str, Any]:
        return {
            "team": stats.team,
            "league": stats.league,
            "played": stats.played,
            "wins": stats.wins,
            "draws": stats.draws,
            "losses": stats.losses,
            "points": stats.points,
            "goals_for": stats.goals_for,
            "goals_against": stats.goals_against,
            "avg_scored": stats.avg_scored,
            "avg_conceded": stats.avg_conceded,
            "home_avg_scored": getattr(stats, "home_avg_scored", stats.avg_scored),
            "home_avg_conceded": getattr(stats, "home_avg_conceded", stats.avg_conceded),
            "away_avg_scored": getattr(stats, "away_avg_scored", stats.avg_scored),
            "away_avg_conceded": getattr(stats, "away_avg_conceded", stats.avg_conceded),
            "elo": stats.elo,
            "form": {
                "points": stats.form.points if stats.form is not None else 0.0,
                "goals_scored": stats.form.goals_scored if stats.form is not None else 0.0,
                "goals_conceded": stats.form.goals_conceded if stats.form is not None else 0.0,
            }
            if stats.form is not None
            else None,
        }

    # ------------------------------------------------------------------ Persistance
    def save(self, path: str) -> None:
        with open(path, "wb") as f:
            pickle.dump(
                {
                    "home_regressor": self.home_regressor,
                    "away_regressor": self.away_regressor,
                    "classifier": self.classifier,
                    "team_stats": self.team_stats,
                    "team_leagues": self.team_leagues,
                    "metadata": self.metadata,
                },
                f,
                protocol=pickle.HIGHEST_PROTOCOL,
            )

    @classmethod
    def load(cls, path: str) -> "FootballModel":
        with open(path, "rb") as f:
            state = pickle.load(f)
        return cls(
            home_regressor=state["home_regressor"],
            away_regressor=state["away_regressor"],
            classifier=state["classifier"],
            team_stats=state["team_stats"],
            team_leagues=state["team_leagues"],
            metadata=state.get("metadata") or {},
        )
