# ⚽ IA de Prédiction de Matchs de Football

Système d'intelligence artificielle en Python pour prédire les résultats des matchs de football à partir de statistiques détaillées (forme, attaque, défense, Elo, xG, etc.).

## Fonctionnement

1. **Collecte des données** :
   - Depuis une **source réelle** : l'API-Football (`prediction/api_client.py`) — clé via `--api-key` ou variable `FOOTBALL_API_KEY`
   - Ou depuis un **fichier CSV** local (`data/matches_sample.csv`)

2. **Calcul des statistiques** :
   - Classements **Elo** (avec avantage domicile) — `prediction/elo.py`
   - Statistiques globales : victoires, nuls, défaites, points, buts marqués/encaissés — `prediction/stats.py`
   - Forme récente sur les 5 derniers matchs — `prediction/stats.py`
   - Proxies de buts attendus (**xG**) — `prediction/features.py`

3. **Entraînement du modèle** :
   - **Régression de Poisson** pour les buts attendus (`prediction/model.py`, `prediction/features.py`)
   - **Random Forest** (classification) pour prédire victoire / nul / défaite — `prediction/model.py`

4. **Prédiction** : matrice de score (Poisson) + probabilités de résultat (classifieur) + score le plus probable.

## Installation

```bash
pip install -r requirements.txt
```

## Utilisation

### Entraîner le modèle (données locales / CSV)

```bash
python train.py
python train.py --evaluate
```

### Entraîner le modèle (données réelles via API-Football)

```bash
python train.py --api-key VOTRE_CLE_API --seasons 2024,2025
```

La clé API se trouve sur le site de l'API-Football (RapidAPI). Les matchs terminés sont
récupérés par saison (`/fixtures?season=XXXX`).

### Prédire un match

```bash
python predict.py "PSG" "Marseille"
python predict.py "Real Madrid" "Barcelona"
python predict.py --model models/model.joblib "Bayern Munich" "Dortmund"
```

## Format des données

CSV (`data/matches_sample.csv`) : `date,league,home_team,away_team,home_score,away_score`

Exemple :

```csv
date,league,home_team,away_team,home_score,away_score
2025-01-25,Ligue 1,Paris Saint-Germain,Olympique de Marseille,3,0
```

Annuaire des équipes (`data/teams_sample.csv`) : `team,league,elo`.

## Sortie d'exemple

```
⚽  Paris Saint-Germain  vs  Olympique de Marseille
Buts attendus : 1.43 - 0.82
Score le plus probable : 1 - 0
Probabilités :
  Victoire PSG : 57.8% | Match nul : 26.5% | Victoire OM : 15.7%
Top scores : 1-0 (15.1%), 1-1 (12.3%), 2-0 (10.8%)...
```

## Stack technique

- Python 3
- scikit-learn (régression de Poisson + Random Forest)
- numpy, scipy, pandas, joblib, requests
