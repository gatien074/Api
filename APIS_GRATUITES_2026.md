# 🆓 APIs Football Gratuites pour 2026 - Comparatif

## Problème avec API-Sports (ta clé actuelle)

| Limite | Détail |
|---|---|
| Saisons accessibles | **2022-2024 uniquement** (plan gratuit) |
| Matchs à venir 2026 | ❌ Non accessible |
| Quota | 100 requêtes/jour |

## ✅ Alternatives gratuites pour 2026

### 1. GOAL API (goal-api.com) ⭐ Recommandé
- **Package Python** : `pip install goal-api` ✅ (déjà installé)
- **Free tier permanent** : sans carte bancaire
- **1000+ compétitions** : Ligue 1, PL, Liga, Bundesliga, Serie A, Champions League...
- **Matchs à venir 2026** : ✅ Oui
- **Inscription** : [goal-api.com](https://goal-api.com)

```bash
# Utilisation
python auto_predict.py --provider goal --api-key TA_CLE --days 7
```

### 2. football-data.org
- **Gratuit** : 10 requêtes/minute
- **12 championnats majeurs**
- **Matchs à venir 2026** : ✅ Oui
- **Inscription** : [football-data.org](https://www.football-data.org/)

### 3. TheSportsDB
- **Gratuit** : sans clé (limitée)
- **1000+ ligues** : presque tous les championnats du monde
- **Matchs à venir 2026** : ✅ Oui
- **Inscription** : [thesportsdb.com](https://www.thesportsdb.com/)

### 4. worldcup26.ir
- **Gratuit** : sans clé
- **Premier League, LaLiga** uniquement
- **Inscription** : aucune

## 🚀 Configuration GOAL API (recommandé)

### Étape 1 : Créer un compte
1. Va sur [goal-api.com](https://goal-api.com)
2. Inscris-toi (gratuit)
3. Copie ta clé API

### Étape 2 : Utiliser
```bash
# Prédictions automatiques
python auto_predict.py --provider goal --api-key TA_CLE --days 7

# Simulation sur matchs passés
python auto_predict.py --provider goal --api-key TA_CLE --simulate 2024-08-15

# Planificateur
python scheduler.py --api-key TA_CLE
```

## 📊 Comparatif final

| Critère | API-Sports | GOAL API | football-data.org |
|---|---|---|---|
| Gratuit | ⚠️ Limité | ✅ Permanent | ✅ Oui |
| 2026 | ❌ Non | ✅ Oui | ✅ Oui |
| Championnats | 1200+ | 1000+ | 12 |
| Python SDK | ❌ | ✅ `goal-api` | ❌ |
| Matchs à venir | ❌ | ✅ | ✅ |

## 💡 Ma recommandation

**GOAL API** est le meilleur choix car :
1. Package Python officiel (`pip install goal-api`)
2. Free tier permanent
3. Couverture 2026 complète
4. Intégration déjà faite dans ton projet

**Prochaine étape** : Crée ton compte sur [goal-api.com](https://goal-api.com) et récupère ta clé API !