# ⚽ IA de Prédiction de Matchs de Football - Guide d'utilisation

## 🚀 Démarrage rapide

### Utiliser l'IA sur son téléphone

**Sur le même Wi-Fi (le plus simple).** Double-clique sur
`lancer_telephone.bat`. Il affiche l'adresse du PC (ex. `http://192.168.1.74:8000`)
et démarre les deux services sur toutes les interfaces. Ouvre cette adresse sur
le téléphone. Si Windows demande, autorise Python dans le pare-feu. L'interface
détecte automatiquement l'API sur la même adresse, port 8001.

**Depuis l'extérieur (4G/5G).** Installe **Tailscale** sur le PC et le téléphone,
puis ouvre `http://<ip-tailscale-du-PC>:8000` — pas de port forwarding, pas
d'exposition publique, et le même raccourci fonctionne partout.

**Hébergement public (Vercel).** Possible, mais demande une migration :
fonctions serverless au lieu des deux serveurs, base hébergée au lieu des
fichiers JSON/CSV, cron à la place des boucles, et variable `GOAL_API_KEY`
dans l'environnement. Le direct 30 s nécessite un plan Pro (cron Hobby :
1 fois/jour). Le modèle fait 22,5 Mo, à mettre en cache au démarrage.

L'interface est responsive (vérifiée en 390 px) : aucun débordement horizontal.

### API de l'IA (autonome, sans API externe)

Double-clique sur **`lancer_api.bat`** : l'API de ton IA démarre sur
`http://127.0.0.1:8001` et la documentation s'ouvre sur `/docs`.

Elle analyse les matchs et renvoie les pronostics à partir de **tes propres
données** : base locale `data/goal_matches.csv` (2 751 matchs), modèle entraîné
`models/model.joblib` et apprentissage incrémental de l'éclaireur. Aucun
fournisseur externe n'est appelé.

Endpoints principaux :

| Route | Rôle |
|---|---|
| `GET /health` | État de l'API et du modèle |
| `GET /status` | Contenu de la base locale |
| `GET /model` | Métadonnées du modèle |
| `GET /teams`, `GET /teams/{nom}` | Équipes et statistiques détaillées |
| `GET /leagues` | Compétitions de la base |
| `GET /matches?upcoming=1&league=...` | Matchs locaux / à venir |
| `GET /predict?home=...&away=...&league=...` | Pronostic complet |
| `POST /predict` | Identique, corps JSON |
| `GET /analyze?home=...&away=...` | **Analyse complète** : comparaison, contexte H2H, facteurs, conseils et pronostic |
| `GET /h2h?home=...&away=...` | Confrontations passées |
| `POST /learn` | Ajoute un résultat à la base locale (apprentissage sans API) |

Exemple :

```bash
curl "http://127.0.0.1:8001/analyze?home=PSG&away=Marseille&league=Ligue%201"
```

`GET /openapi.json` fournit la description machine de l'API.

### 0. Interface web (le plus simple)
Double-cliquez sur `lancer_interface.bat`. Le script démarre l'**API locale de
l'IA** (port 8001) si elle n'est pas déjà active, puis l'interface sur
`http://127.0.0.1:8000`. L'interface ne lit aucun fichier directement : toutes
ses données (matchs, pronostics, drapeaux, NBA, statistiques) passent par
l'API `/ui/...`. Tout reste local à votre machine.

Elle permet de :

- choisir l'onglet **Football** ou **NBA** : les deux listes sont totalement
  séparées, chacune avec ses propres matchs et son détail ;
- repérer les équipes avec leur **blason de club** (219 clubs couverts), avec
  le drapeau national en repli pour les autres, le tout stocké localement dans
  `web/badges/` et `web/flags/` — aucune clé API ni service en ligne ;
- parcourir **tous les jours disponibles** (aujourd’hui et les 13 suivants),
  avec un sélecteur de date, des raccourcis « Aujourd’hui / Demain » et un
  filtre par compétition ou par équipe ;
- voir les probabilités 1X2, les buts attendus et la grille de tous les scores ;
- comparer **plusieurs matchs à la fois** : bouton *Sélectionner*, coches sur
  les matchs voulus, puis *Comparer* ;
- afficher **toutes les variables du modèle** (27 valeurs par équipe), la
  décomposition Poisson / forêt calibrée / probabilité finale, et
  l’historique des révisions du match ;
- simuler n'importe quel match entre deux équipes du modèle.

### Mise à jour automatique (toutes les heures)

Tant que le serveur tourne, une vérification est lancée **toutes les 60 minutes**
(Le bouton *Actualiser maintenant* permet de la forcer). Le service compare
l’empreinte des matchs programmés et du modèle : **si rien n’a changé, aucun
recalcul n’est effectué**. Si un match est ajouté, déplacé, retiré, ou si le
modèle est réentraîné, les prédictions sont recalculées et chaque évolution est
journalisée (ancienne valeur → nouvelle valeur, avec l’heure).

La bande en haut de page affiche l’état du service, la dernière vérification,
la révision courante et le compte à rebours avant le prochain contrôle.
L’interface interroge le serveur chaque minute : les pronostics se rafraîchissent
seuls dès qu’une nouvelle révision apparaît.

Réglages du serveur :

```bash
python web/server.py                        # 60 min, 14 jours
python web/server.py --refresh-minutes 30   # toutes les 30 minutes
python web/server.py --days 21              # 3 semaines de matchs
python web/server.py --no-auto-refresh      # vérification manuelle seulement
```

Lancer uniquement le serveur web suffit : il **démarre l'API IA sur le port
8001 automatiquement** si elle n'est pas déjà active. Si l'API est momentanément
injoignable, l'interface l'indique clairement et se reconnecte seule dès qu'elle
répond.

### Analyse « Events IA »

Chaque fiche de match contient un panneau **Analyse Events IA** qui réunit :

- un **récit** du match en français (probabilités, signaux dominants, état en cours) ;
- les **points clés** classés par poids (Elo, attaque, défense, forme, domicile/extérieur, H2H, fiabilité) ;
- les **forces et faiblesses** des deux équipes ;
- le **momentum** en direct : possession, tirs, attaques dangereuses, corners ;
- la **timeline des événements** : buts, changements de score et fin de match ;
- des **scénarios chiffrés** : prochain but, aucun autre but, scénario principal et alternatif.

Tout est calculé à partir des données du modèle et du flux en direct — aucun LLM n'est appelé, chaque affirmation est traçable.

```bash
curl "http://127.0.0.1:8001/ui/report?home=PSG&away=Marseille"
```

### Lecture « paris » et raisonnement de l'IA

La fiche de chaque match contient un panneau **Lecture paris & raisonnement**,
disponible **avant** le coup d'envoi **et pendant** le match :

- marchés dérivés du modèle : 1X2, double chance, buts des deux équipes,
  over/under 2,5 buts, scores exacts — chacun avec sa probabilité et sa
  **cote équitable** (`1 / probabilité`) ;
- saisie des cotes affichées par ton bookmaker (1 / X / 2) : l'API calcule
  l'**écart** par rapport au modèle, la **mise Kelly plafonnée à 5 %** et la
  **marge du bookmaker** sur le 1X2 ;
- **raisonnement structuré** : Elo, attaque, défense, forme, domicile/extérieur,
  confrontations, fiabilité des données et scénario en cours, avec le poids de
  chaque facteur.

L'IA ne se connecte à aucun site de paris et ne place aucun pari. Le but est de
comparer des probabilités, pas de garantir un gain. Ne mise que ce que tu peux
perdre.

```bash
curl "http://127.0.0.1:8001/ui/betting?home=PSG&away=Marseille&odds_1=1.80&odds_X=3.50&odds_2=4.20"
```

### Éclaireur de données (l'IA cherche toute seule)

Le serveur lance toutes les **15 minutes** un module autonome
`prediction/data_scout.py` qui :

- **découvre** les compétitions et les équipes depuis la GOAL API (quand elle
  répond) et les flux publics ESPN (football + NBA), avec repli automatique ;
- **reconnaît** les noms d'équipes jamais vus par correspondance approximative
  dans cet annuaire, relié aux 319 noms du modèle — un club promu ou une
  nouvelle appellation (« Paris Saint Germain » → PSG) est résolu sans modifier
  le code ;
- **apprend** des résultats récents : Elo, forme et moyennes sont mis à jour
  incrémentalement et appliqués aux pronostics **sans attendre le
  réentraînement hebdomadaire** ;
- **enrichit** les blasons/drapeaux des équipes découvertes.

Son état s'affiche dans la bande du haut (équipes découvertes, résultats appris)
et via `http://127.0.0.1:8000/api/scout`.

```bash
python -m prediction.data_scout --run     # découverte + apprentissage immédiats
python -m prediction.data_scout --status
python web/server.py --scout-minutes 30 --no-scout  # réglage / désactivation
```

### Matchs NBA

Un panneau **NBA** affiche les matchs du jour et des jours suivants : logos des
franchises, score, quart-temps en cours ou heure de coup d'envoi, salle. Un clic
ouvre le détail avec l'évolution par quart-temps et les bilans.

Chaque match NBA dispose aussi d'un **pronostic** : score projeté, vainqueur,
écart, total de points, probabilités de victoire et confiance. Pour un match en
cours, la projection est réactualisée avec le score et le temps restant.

Ce pronostic vient d'un **modèle distinct**, entraîné sur 3 692 résultats NBA
(2023-2025) avec une validation chronologique : les statistiques des équipes,
la forme, le repos, le domicile/extérieur et un Elo. Il est mesuré sur les
matchs les plus récents jamais vus à l'entraînement.

```bash
python -m prediction.nba_model --train                  # réentraînement
python -m prediction.nba_model --predict "Boston Celtics" "New York Knicks"
python -m prediction.live_service --nba                 # vérification ponctuelle
```

Les matchs de football terminés **disparaissent automatiquement** du panneau
« En direct » dès que l'API ne les marque plus comme en cours ; le créneau est
repris par les matchs réellement en cours, et la boucle tourne en continu
(30 s côté serveur, 15 s côté navigateur quand il y a du direct). Si le flux
API tombe, une entrée non actualisée depuis plus de 5 minutes est retirée
plutôt que d'afficher un score figé ; le score final connu reste dans
l'historique et sur la fiche du match.

### Suivi en direct pendant les matchs

En plus du rythme horaire, le serveur interroge séparément les matchs **en cours**
toutes les **30 secondes** : score, minute, possession, tirs, attaques
dangereuses, corners et événements (buts, cartons). Le score est synchronisé avec
le dernier but connu quand le champ du calendrier prend du retard.

Le panneau **En direct** du rail affiche toutes les affiches en cours avec leur
score et leurs probabilités recalculées. Un clic ouvre le détail : probabilités
en direct comparées à l'avant-match, score projeté, buts restants attendus,
statistiques du match, grille du score final et liste des événements.

Méthode (transparente) : les buts attendus d'avant-coup d'envoi sont ramenés au
temps restant, ajustés prudemment par les tirs / attaques dangereuses / possession
observés, puis le score actuel est intégré. Ce n'est **pas** un modèle entraîné sur
du live : c'est une mise à jour simple, explicitement signalée comme telle dans
l'interface. Les compétitions suivies sont les 7 configurées ; les matchs en direct
d'autres championnats ne sont pas affichés.

Si le quota GOAL est dépassé, le flux football **bascule automatiquement sur le
flux public ESPN** (sans clé) : les scores, minutes et probabilités continuent
d'être mis à jour. L'ancien message « vérification en échec » n'apparaît plus
quand aucun match n'est en direct et qu'aucune source ne répond.

```bash
python web/server.py --live-seconds 15      # toutes les 15 secondes
python web/server.py --no-live-refresh      # désactive le suivi en direct
python -m prediction.live_service --live    # une vérification ponctuelle
```

Pour vérifier qu'il répond : `http://127.0.0.1:8000/health` renvoie l'état du
modèle et le nombre de pronostics disponibles. `http://127.0.0.1:8000/api/status`
donne les détails de la mise à jour automatique.


### 1. Prédire un match spécifique
```bash
python predict.py "Paris Saint Germain" "Marseille" --league "Ligue 1"
```

Le championnat est affiché dans le résultat. Après chaque réentraînement, le
rapport indique aussi un niveau de **confiance des données** : il reflète le
volume d'historique disponible et la netteté de la probabilité, ce n'est pas
une garantie de résultat.

### 2. Prédictions automatiques (tous les matchs)
```bash
# Prédire aujourd'hui → J+8 de Ligue 1 avec GOAL API
python auto_predict.py --provider goal --league "Ligue 1" --days 8

# Les cinq grands championnats :
python auto_predict.py --provider goal --league "Premier League" --days 8
python auto_predict.py --provider goal --league "La Liga" --days 8
python auto_predict.py --provider goal --league "Bundesliga" --days 8
python auto_predict.py --provider goal --league "Serie A" --days 8
python auto_predict.py --provider goal --league "Champions League" --days 8
python auto_predict.py --provider goal --league "UEFA Europa League" --days 8

# Les cinq grands championnats + compétitions UEFA en une fois
python auto_predict.py --provider goal --days 8 --estimate-new-teams --output predictions_all.json
```

### 3. Planificateur automatique
```bash
# Toutes les 6 heures
python scheduler.py --provider goal --league "Ligue 1" --estimate-new-teams

# Toutes les 12 heures
python scheduler.py --provider goal --league "Ligue 1" --hours 12

# Une seule exécution
python scheduler.py --provider goal --league "Ligue 1" --once
```

### 4. Double-clic Windows
Double-cliquez sur `run_predictions.bat` pour lancer les prédictions automatiquement.

### 5. Automatisation toutes les 3 heures
Une tâche automatique nommée **« Pronostics du jour toutes les 3h »** exécute
`auto_today.bat` toutes les 3 heures. Elle vérifie les 14 prochains jours sur
les 7 compétitions, ne recalcule que si les données ont bougé, et conserve
l’historique des changements.

- Résultats à jour : `predictions_live.json` (et `predictions_today.json` pour
  le jour courant, conservé pour les anciens scripts)
- Historique et erreurs : `logs\predictions_today.log`
- La clé est lue dans `GOAL_API_KEY` (variable utilisateur Windows), jamais
  écrite dans un fichier.

Pour lancer la même chose manuellement : double-cliquez sur `auto_today.bat`.

Le service peut aussi être utilisé seul :

```bash
python -m prediction.live_service --once     # une vérification
python -m prediction.live_service --status   # état local, sans appel API
python -m prediction.live_service --loop --minutes 60
```

### 6. Réentraînement hebdomadaire automatique
Une seconde tâche, **« Réentraînement hebdomadaire (lundi 4h) »**, s'exécute
chaque **lundi à 04:00** (heure de Paris) :

1. réentraîne le modèle sur les 7 compétitions avec les 3 dernières saisons
   (`--seasons auto`, calculé automatiquement) ;
2. lance `evaluate.py` pour mesurer les performances ;
3. régénère les pronostics du jour.

- Journal complet : `logs\retrain_weekly.log`
- Lancement manuel : double-clic sur `retrain_weekly.bat`
- Le modèle précédent reste en place si le réentraînement échoue.

## 📊 Résultats d'exemple

```
⚽  Le Havre  vs  Paris Saint Germain  (2024-08-16)
   Compétition : Ligue 1
   Buts attendus : 1.42 - 1.57
   Score le plus probable : 1 - 1 (11.2%)
   Probabilités : Le Havre 10.1% | Nul 18.7% | PSG 71.2%
   Confiance données : modérée (58/100)
   Résultat prédit : victoire PSG → score le plus probable 1 - 2 (10.4%)
   Score réel : 1-4  ← (mode simulation)
```

## 🔧 Configuration

### Clé API
- Configure ta clé GOAL API **une seule fois** dans PowerShell :
  ```powershell
  [Environment]::SetEnvironmentVariable("GOAL_API_KEY", "TA_NOUVELLE_CLE", "User")
  ```
  Ferme puis rouvre le terminal ensuite.
- L'argument `--api-key` reste disponible pour un essai ponctuel, mais une variable
  d'environnement évite d'exposer la clé dans l'historique des commandes.

### Championnats supportés

GOAL API (identifiants internes, résolution automatique pour les compétitions UEFA) :

| Compétition |
|---|
| Ligue 1 |
| Premier League |
| La Liga |
| Bundesliga |
| Serie A |
| Champions League |
| UEFA Europa League |

API-Sports (repli) :

| ID | Championnat |
|---|---|
| 61 | Ligue 1 |
| 39 | Premier League |
| 140 | La Liga |
| 78 | Bundesliga |
| 135 | Serie A |

## 📁 Fichiers du projet

```
appIA/
├── auto_predict.py               # Prédictions automatiques (multi-championnats)
├── scheduler.py                  # Planificateur (cron)
├── lancer_api.bat                # API IA autonome (port 8001)
├── lancer_telephone.bat          # Accès depuis le téléphone (Wi-Fi)
├── api/server.py                 # Serveur REST de l'IA football
├── lancer_interface.bat          # Ouvre l'interface web
├── web/                          # Interface web (serveur + page)
│   ├── server.py                 # Serveur local (http://127.0.0.1:8000)
│   ├── index.html
│   ├── styles.css
│   ├── app.js
│   ├── flags/                    # 52 drapeaux SVG (repli)
│   └── badges/                   # Blasons de clubs + logos NBA
├── tools/build_badges.py         # Régénère le cache de blasons
├── run_predictions.bat           # Script Windows (double-clic)
├── auto_today.bat                # Vérification automatique (toutes les 3h)
├── retrain_weekly.bat            # Réentraînement hebdomadaire
├── train_all_championships.bat   # Entraînement multi-championnats
├── predict.py                    # Prédiction manuelle d'un match
├── train.py                      # Entraînement (données locales)
├── train_goal.py                 # Entraînement via GOAL API
├── evaluate.py                   # Backtest chronologique
├── diagnose_api.py               # Diagnostic API
├── prediction/                   # Modules du modèle
│   ├── live_service.py           # Détection des changements + historique
│   ├── live_feed.py              # Score, minute, stats et événements en direct
│   ├── nba_feed.py               # Scores NBA (flux ESPN public)
│   ├── data_scout.py             # Découverte + apprentissage autonomes
│   ├── nba_model.py              # Modèle de pronostic NBA
│   ├── inplay.py                 # Recalcul des probabilités pendant le match
│   └── features.py               # 27 variables utilisées par le modèle
├── predictions_live.json         # Pronostics multi-jours + révisions
├── data/team_countries.json      # Pays des 319 équipes du modèle
├── data/team_badges.json         # Blasons locaux (clubs + NBA)
├── data/                         # Données (goal_matches.csv après entraînement)
└── models/                       # Modèles entraînés
```

## ⚠️ Notes importantes

- `train_goal.py` réentraîne l'IA avec l'historique GOAL API. Exécute-le avant
  les prédictions pour que les équipes promues soient reconnues :
  ```bash
python train_goal.py --leagues "Ligue 1" --seasons 2024,2025,2026
```
Pour les cinq grands championnats, la Champions League et l'Europa League :
```bash
python train_goal.py --leagues "Ligue 1,Premier League,La Liga,Bundesliga,Serie A,Champions League,UEFA Europa League" --seasons auto
```
`--seasons auto` sélectionne automatiquement les 3 dernières saisons, sans
devoir mettre à jour les années chaque été.
- L'option `--estimate-new-teams` produit une estimation moyenne pour un club
  absent de l'historique et l'indique explicitement dans la sortie.
- Le modèle V2 prend en compte la forme récente corrigée, l'Elo, les attaques
  et défenses globales, les performances domicile/extérieur, le niveau de buts
  du championnat et le volume de données disponible.
- Ne publie jamais ta clé API dans un fichier, une capture d'écran ou un dépôt.

### Pourquoi le score le plus probable est-il souvent 1-1 ?

C'est mathématique, pas un bug. Le modèle calcule les probabilités de chaque
score avec deux lois de Poisson. Or le mode d'une loi de Poisson vaut
`floor(moyenne de buts)`. Dès que les deux équipes ont une moyenne entre 1 et
2 buts attendus, le score joint le plus probable devient donc `1-1`, autour de
10-12 % seulement.

Pour une lecture utile, le rapport affiche désormais aussi :

- le **résultat prédit** (victoire domicile, nul ou victoire extérieur) ;
- le **score le plus probable dans ce résultat**, par exemple `2-1` si le
  modèle prédit une victoire à domicile.

Le score exact reste très difficile : même le meilleur score possible dépasse
rarement 13 % de probabilité.

### Évaluer réellement le modèle

Après l'entraînement, mesure le modèle sur la période la plus récente, jamais
utilisée pendant son entraînement :

```bash
python evaluate.py --data data/goal_matches.csv
```

Les métriques affichées sont : précision du résultat 1X2, précision du score
exact, erreur moyenne de buts, Brier score et log loss. Pour ces deux dernières,
une valeur plus basse est meilleure.

## 🎯 Cas d'usage

1. **Pronostics week-end** : `python auto_predict.py --provider goal --days 8`
2. **Analyse d'un match** : `python predict.py "Équipe A" "Équipe B" --league "Ligue 1"`
3. **Suivi automatique** : `python scheduler.py --provider goal --hours 6 --days 8`
4. **Backtesting** : `python evaluate.py --data data/goal_matches.csv`
