<div align="center">

# Atlas Supply â€” Pilotage Valeur Client, Pareto 80/20 & Rétention

**Segmentation RFM · Analyse Pareto / Lorenz · Prédiction du churn · Plan d'action commercial**

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-4169E1?logo=postgresql&logoColor=white)
![Metabase](https://img.shields.io/badge/Metabase-BI-509EE3?logo=metabase&logoColor=white)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-RandomForest-F7931E?logo=scikitlearn&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-GitHub%20Pages-3F4F75?logo=plotly&logoColor=white)

[**â–¶ Voir le tableau de bord en ligne**](https://richkombate.github.io/atlas-supply-rfm-pareto/) ·
[Démarrage en 1 commande](#-démarrage-rapide) ·
[Méthodologie](#-méthodologie) ·
[Publier sur GitHub Pages](#-publier-la-démo-sur-github-pages)

</div>

---

## ðŸŽ¯ Contexte

**Atlas Supply** est un distributeur fictif B2B/B2C (fournitures, informatique, EPI, emballageâ€¦) présent en
Europe et en Afrique de l'Ouest. La direction pose trois questions :

| # | Question stratégique | Réponse apportée |
|---|---|---|
| 1 | **Qui sont les 20 % de clients qui font 80 % du CA et de la marge ?** | Courbe de Lorenz CA & marge, flag `est_top_20_pareto`, Top 15 des comptes |
| 2 | **Comment se répartissent les clients selon leur comportement d'achat ?** | Scores RFM 1-5 â†’ 7 segments métier, matrice Récence × Fréquence |
| 3 | **Quels clients rentables décrochent, et que faire ?** | Modèle de churn (RandomForest), `ratio_retard`, raison principale, action et priorité par client |

Le projet est livré sous deux formes :

- **Stack locale complète** (`docker compose up`) : PostgreSQL + pipeline Python + **Metabase avec dashboard
  déjÃ  construit** (provisionné par API au premier démarrage).
- **Démo statique** (`docs/index.html`) : les mêmes graphiques en Plotly, publiés par **GitHub Pages** â€”
  consultables par n'importe qui, sans Docker.

## ðŸ‘€ Aperçu

![Aperçu du rapport â€” KPIs et analyse Pareto](docs/assets/apercu_kpis_pareto.png)
![Aperçu du rapport â€” segmentation RFM](docs/assets/apercu_rfm.png)

## ðŸ“Œ Résultats clés (jeu synthétique par défaut, seed 42)

| Indicateur | Valeur |
|---|---|
| CA total / marge brute (24 mois) | **10,27 Mâ‚¬** / **2,28 Mâ‚¬** (22,2 %) |
| Part du CA réalisée par le Top 20 % des clients | **72,2 %** (68,1 % de la marge) |
| Clients *Champions* | **116** sur 500 â€” 64 % du CA |
| CA Ã  risque (clients *À risque de départ*, score M â‰¥ 3, CA 12 mois) | **513 kâ‚¬** sur 43 comptes |
| Clients en alerte churn | **124**, dont 37 critiques et 9 actions P1 « appel sous 48 h » |
| Modèle de churn â€” validation temporelle | **AUC 0,88** · précision moyenne 0,75 · 84 % de vrais churners dans le top 10 % des scores |

> La règle des 80/20 est une heuristique : ici la concentration réelle est de 72/20. Le dashboard affiche
> la valeur mesurée, pas la valeur attendue. Les données sont fictives et générées de façon déterministe.

## ðŸ—ï¸ Architecture

```mermaid
flowchart LR
    subgraph SRC[Sources]
        A1[Générateur synthétique<br/>500 clients · 15k lignes · 24 mois]
        A2[UCI Online Retail II<br/>téléchargement HTTP]
    end
    subgraph ETL[etl-worker · Python 3.11]
        B1[generate_or_load_data.py<br/>acquisition + repli automatique]
        B2[rfm_pareto_churn.py<br/>RFM · Pareto · RandomForest · actions]
        B3[export_static_report.py<br/>Plotly â†’ docs/index.html]
    end
    subgraph PG[postgres · PostgreSQL 15]
        C1[(analytics.dim_clients<br/>fact_transactions)]
        C2[(mart_rfm_pareto · mart_churn_alerts<br/>mart_recommandations_actions)]
        C3[(metabase_app<br/>config Metabase)]
    end
    Q[[sql/metabase_queries/*.sql<br/>source unique des graphiques]]
    MB[metabase :3000]
    MI[metabase-init<br/>setup_metabase.py · API REST]
    GH[GitHub Pages<br/>docs/index.html]

    A2 -. échec réseau .-> A1
    A1 --> B1
    A2 --> B1
    B1 --> C1 --> B2 --> C2
    C2 --> B3
    Q --> B3 --> GH
    Q --> MI --> MB
    C2 --> MB
    MB <--> C3
```

| Service | Rôle | Cycle de vie |
|---|---|---|
| `postgres` | Entrepôt `atlas_dw` (schéma `analytics`) + base applicative `metabase_app` | permanent |
| `etl-worker` | Acquisition â†’ modélisation â†’ rapport statique | s'exécute puis s'arrête |
| `metabase` | BI (`metabase/metabase:latest`), configuration stockée dans PostgreSQL | permanent |
| `metabase-init` | Crée l'admin, la connexion, les 12 questions et le dashboard via l'API | s'exécute puis s'arrête |

## ðŸš€ Démarrage rapide

Prérequis : Docker Desktop (ou Docker Engine + Compose v2), ~2 Go de RAM libre pour Metabase.

```bash
git clone https://github.com/richkombate/atlas-supply-rfm-pareto.git
cd atlas-supply-rfm-pareto
cp .env.example .env            # facultatif : toutes les variables ont une valeur par défaut
docker compose up -d --build
docker compose logs -f metabase-init   # attendre « Dashboard créé » (2 Ã  4 min au premier lancement)
```

| Accès | URL | Identifiants |
|---|---|---|
| Metabase | http://localhost:3000 | `admin@atlas-supply.local` / `AtlasSupply2026!` |
| PostgreSQL | `localhost:5432` · base `atlas_dw` | `atlas` / `atlas_secret` |
| Rapport statique | `docs/index.html` (ouvrir dans un navigateur) | â€” |

Le dashboard est défini comme page d'accueil de Metabase ; un lien public en lecture seule est aussi affiché
dans les logs de `metabase-init`.

### Commandes utiles

```bash
docker compose run --rm etl-worker                        # relancer tout le pipeline (idempotent)
DATA_SOURCE=uci docker compose run --rm etl-worker        # données réelles UCI (repli auto si hors-ligne)
MB_FORCE_RECREATE=true docker compose run --rm metabase-init   # reconstruire questions + dashboard
docker compose exec postgres psql -U atlas -d atlas_dw    # explorer l'entrepôt en SQL
docker compose down          # arrêter (données et dashboard conservés)
docker compose down -v       # tout supprimer, y compris le volume PostgreSQL
```

## ðŸ—ƒï¸ Modèle de données (schéma `analytics`)

| Table | Grain | Contenu principal |
|---|---|---|
| `dim_clients` | client | nom, type B2B/B2C, secteur, pays, ville, `commercial_attitre` |
| `fact_transactions` | ligne de commande | `transaction_id`, `commande_id`, `client_id`, `date_commande`, `categorie_produit`, `quantite`, `chiffre_affaires`, `cout_revient`, `marge_brute`, `statut_paiement` |
| `mart_rfm_pareto` | client | `recence_jours`, `frequence_commandes` (12 mois), `montant_ca_total`, `marge_totale`, `score_r/f/m`, `segment_rfm`, `rang_ca`, `ca_cumule`, `pct_ca_cumule`, `pct_clients_cumule`, `est_top_20_pareto`, `intervalle_moyen_jours`, `ratio_retard`, `probabilite_churn`, `raison_principale_churn`, `action_fidelisation_recommandee`, `priorite_action` |
| `mart_churn_alerts` | client en alerte | niveau (Critique / Élevé / Modéré), `perte_ca_attendue` = CA 12 mois × probabilité |
| `mart_recommandations_actions` | client | action, canal, priorité P1-P4, délai, objectif, CA en jeu, statut |
| `mart_model_metrics` | métrique | AUC, précision moyenne, Brier, importance des variables |
| `etl_run_log` | exécution | traçabilité des runs et de la source utilisée |

Conventions : montants en euros `NUMERIC(14,2)`, transactions `Annulé` exclues de tous les indicateurs,
date de référence = lendemain de la dernière commande observée (calculs reproductibles quel que soit le jour d'exécution).
Les noms de colonnes sont sans accents (`commercial_attitre`) pour éviter les identifiants SQL entre guillemets.

## ðŸ§  Méthodologie

### 1. Pareto / Lorenz
Clients triés par CA décroissant ; `pct_ca_cumule` et `pct_clients_cumule` tracent la courbe de Lorenz.
`est_top_20_pareto` marque les âŒˆ20 % × NâŒ‰ premiers. La courbe de marge est calculée avec son propre tri
(un gros compte en CA n'est pas forcément un gros compte en marge : remises volume, mix informatique Ã  faible marge).

### 2. RFM
- **R** = jours depuis la dernière commande · **F** = commandes sur 12 mois glissants · **M** = CA cumulé.
- Scores 1-5 par **quintiles de rang** ; les ex-Ã¦quo sont départagés par un critère secondaire (évite les
  quintiles vides quand beaucoup de clients ont la même fréquence).

| Ordre | Segment | Règle |
|---|---|---|
| 1 | Perdus | récence > 270 j, ou R = 1 et F = 1 |
| 2 | Nouveaux | première commande il y a moins de 120 j |
| 3 | Champions | R â‰¥ 4, F â‰¥ 4 et M â‰¥ 4 |
| 4 | Clients Fidèles | R â‰¥ 3 et F â‰¥ 3 |
| 5 | À risque de départ | R â‰¤ 2 et (F â‰¥ 3 ou M â‰¥ 4) â€” de bons clients devenus silencieux |
| 6 | À fort potentiel | R â‰¥ 3 (récents mais encore peu fréquents) |
| 7 | En hibernation | tous les autres |

### 3. Churn
- **Rythme individuel** : `intervalle_moyen_jours` = délai moyen entre deux dates de commande ;
  `ratio_retard = recence_jours / intervalle_moyen_jours` (alerte si > 1,5). Clients Ã  une seule commande :
  médiane globale (`intervalle_estime = TRUE`).
- **Modèle** : `RandomForestClassifier` (400 arbres, profondeur 7) entraîné sur **4 instantanés historiques**
  (J-90, J-180, J-270, J-360) : variables calculées Ã  la date T, cible = *aucune commande entre T et T + 90 j*.
  16 variables : récence, ancienneté, commandes 90/180/365 j, CA 12 mois, panier, variations de fréquence et
  de panier (6 derniers mois vs 6 précédents), rythme, ratio de retard, taux de marge, nb de catégories,
  taux d'impayés, B2B.
- **Validation temporelle** sans fuite : apprentissage sur les instantanés anciens, test sur le plus récent.
  Le modèle final est ré-entraîné sur tous les instantanés puis appliqué Ã  la date de référence.
- **Raison principale** = signal métier le plus sévère, normalisé par son seuil :
  « Délai inter-commande dépassé » (ratio > 1,5), « Baisse de fréquence > 40% », « Baisse du panier moyen > 25% »,
  « Incidents de paiement récurrents » (> 10 % d'impayés). Si aucun seuil n'est franchi mais que la
  probabilité dépasse 50 % : « Signaux faibles combinés (modèle) ».

> Le modèle et le ratio de retard sont complémentaires : un client très régulier (une commande tous les 8 jours)
> peut avoir un ratio de 2,5 après 3 semaines de silence tout en gardant une probabilité de churn Ã  90 jours
> faible. Il apparaît alors en alerte « Modéré » avec une simple relance, pas en P1.

### 4. Plan d'action

| Situation | Action | Priorité |
|---|---|---|
| Probabilité â‰¥ 60 % et compte Top 20 % ou M â‰¥ 4 | Appel Account Manager + audit sous 48h | P1 |
| En alerte, raison « panier » | Offre volume VIP (remise par paliers) | P2/P3 |
| En alerte, raison « fréquence » | Campagne réactivation -10 % | P2/P3 |
| En alerte, raison « impayés » | Point recouvrement + conditions de paiement adaptées | P2 |
| En alerte, raison « délai » | Relance personnalisée + rappel de réassort | P2/P3 |
| Perdus Ã  forte valeur | Enquête de satisfaction + offre win-back -15 % | P2 |
| Champions / Fidèles / Nouveaux / À fort potentiel | Programme VIP / cross-sell / onboarding / montée en gamme | P3 |
| Perdus faible valeur, hibernation | Campagnes automatisées | P4 |

## ðŸ“Š Dashboard Metabase

**« Atlas Supply â€” Pilotage Valeur Client, Pareto 80/20 & Rétention »** â€” filtres *Commercial* et *Segment*
reliés aux cartes du bloc 4.

| Bloc | Cartes | Requête |
|---|---|---|
| 1 · KPIs exécutifs | CA total, marge brute, part du CA du Top 20 %, nb de Champions, CA Ã  risque | `01_kpis_executifs.sql` |
| 2 · Pareto 80/20 | Courbe de Lorenz CA & marge · Top 15 des clients les plus rentables (CA vs marge) | `02_courbe_pareto.sql` |
| 3 · Segmentation RFM | % clients vs % CA par segment (barres empilées) · matrice Récence × Fréquence · synthèse | `03_segmentation_rfm.sql` |
| 4 · Radar anti-churn | Causes de décrochage · plan d'action filtrable par commercial et segment | `04_analyse_churn_raisons.sql`, `05_plan_action_commercial.sql` |

Chaque requête est précédée d'un en-tête `-- @card:` / `-- @title:` / `-- @display:`. Ces fichiers sont la
**source unique** : `setup_metabase.py` en fait des questions Metabase, `export_static_report.py` les exécute
pour le rapport statique. Les deux affichent donc les mêmes chiffres. Chaque bloc SQL peut aussi être collé
tel quel dans l'éditeur SQL de Metabase (les clauses `[[ AND â€¦ {{commercial}} ]]` sont des filtres optionnels).

### Persistance & portabilité de la configuration Metabase

1. **Persistance** : Metabase stocke ses questions, dashboards et utilisateurs dans la base PostgreSQL
   `metabase_app` (et non dans le fichier H2 embarqué), donc dans le volume `pg_data` : rien n'est perdu
   au redémarrage.
2. **Reproductibilité** : la sérialisation native de Metabase (export/import YAML) est réservée aux éditions
   Pro/Enterprise. Le dashboard est donc **décrit en code** (`etl/setup_metabase.py` + `sql/metabase_queries/`)
   et recréé par l'API REST sur toute instance vierge : un `git clone` suivi de `docker compose up` donne
   exactement le même dashboard, versionné dans Git et revu en pull request comme le reste du code.
3. Le script est **idempotent** (rien n'est recréé si le dashboard existe) ; `MB_FORCE_RECREATE=true`
   archive l'ancienne collection et reconstruit tout après une modification des requêtes.

## ðŸŒ Publier la démo sur GitHub Pages

`docs/index.html` est un fichier autonome (Plotly chargé depuis jsDelivr, données intégrées) régénéré Ã  chaque
exécution du pipeline. Il est **versionné** pour que GitHub Pages le serve.

1. Pousser le dépôt sur GitHub (avec `docs/index.html` Ã  jour : `docker compose run --rm etl-worker`).
2. **Settings â†’ Pages â†’ Build and deployment** : *Source* = **Deploy from a branch**, *Branch* = `main`,
   dossier = **`/docs`** â†’ *Save*.
3. Après 1 Ã  2 minutes, la démo est en ligne sur `https://richkombate.github.io/atlas-supply-rfm-pareto/`.
4. Remplacer `richkombate` dans ce README et renseigner `GITHUB_REPO_URL` dans `.env` pour afficher le lien
   du dépôt dans l'en-tête du rapport.

Le fichier `docs/.nojekyll` désactive le traitement Jekyll (inutile ici).

## ðŸ“ Structure du dépôt

```text
atlas-supply-rfm-pareto/
â”œâ”€â”€ docker-compose.yml           # postgres, etl-worker, metabase, metabase-init
â”œâ”€â”€ .env.example                 # toutes les variables (valeurs par défaut intégrées au compose)
â”œâ”€â”€ .gitignore
â”œâ”€â”€ README.md
â”œâ”€â”€ etl/
â”‚   â”œâ”€â”€ Dockerfile               # Python 3.11-slim, utilisateur non-root
â”‚   â”œâ”€â”€ requirements.txt         # dépendances épinglées
â”‚   â”œâ”€â”€ db.py                    # connexion, exécution SQL, lecture des requêtes @card
â”‚   â”œâ”€â”€ generate_or_load_data.py # étape 1 : synthétique ou UCI (+ repli automatique)
â”‚   â”œâ”€â”€ rfm_pareto_churn.py      # étape 2 : RFM, Pareto, churn, diagnostic, actions
â”‚   â”œâ”€â”€ export_static_report.py  # étape 3 : docs/index.html (Plotly)
â”‚   â””â”€â”€ setup_metabase.py        # provisioning Metabase par API
â”œâ”€â”€ sql/
â”‚   â”œâ”€â”€ 00_create_metabase_db.sql
â”‚   â”œâ”€â”€ init_schema.sql
â”‚   â””â”€â”€ metabase_queries/
â”‚       â”œâ”€â”€ 01_kpis_executifs.sql
â”‚       â”œâ”€â”€ 02_courbe_pareto.sql
â”‚       â”œâ”€â”€ 03_segmentation_rfm.sql
â”‚       â”œâ”€â”€ 04_analyse_churn_raisons.sql
â”‚       â””â”€â”€ 05_plan_action_commercial.sql
â”œâ”€â”€ data/                        # cache des téléchargements (ignoré par Git)
â””â”€â”€ docs/
    â”œâ”€â”€ index.html               # rapport interactif publié par GitHub Pages
    â”œâ”€â”€ .nojekyll
    â””â”€â”€ assets/                  # captures utilisées dans ce README
```

## ðŸ› ï¸ Exécution sans Docker (développement)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r etl/requirements.txt
export POSTGRES_HOST=localhost POSTGRES_PORT=5432 POSTGRES_USER=atlas POSTGRES_PASSWORD=atlas_secret POSTGRES_DB=atlas_dw
cd etl
python generate_or_load_data.py && python rfm_pareto_churn.py && python export_static_report.py
python setup_metabase.py --dry-run   # inspecter les payloads envoyés Ã  Metabase
```

## ðŸ§¯ Dépannage

| Symptôme | Cause probable / solution |
|---|---|
| `port is already allocated` sur 5432 ou 3000 | Changer `POSTGRES_EXPOSED_PORT` ou `METABASE_PORT` dans `.env` |
| `metabase-init` attend longtemps | Premier démarrage de Metabase (migrations) : 2 Ã  4 min, suivre `docker compose logs -f metabase` |
| `Permission denied` sur `docs/index.html` (Linux) | Le conteneur écrit avec l'UID 1000 : `sudo chown -R $(id -u):$(id -g) docs` ou `chmod o+w docs` |
| Le dashboard ne reflète pas une requête modifiée | `MB_FORCE_RECREATE=true docker compose run --rm metabase-init` |
| Mot de passe admin oublié / repartir de zéro | `docker compose down -v && docker compose up -d --build` |
| Évolution d'API d'une future version de Metabase | Épingler `METABASE_VERSION` dans `.env` (ex. une version `v0.5x` testée) |

## ðŸ”­ Limites & pistes d'évolution

- Les coûts de revient et les attributs clients du jeu UCI sont simulés (non fournis par la source).
- Le modèle prédit l'absence de commande Ã  90 jours, pas l'attrition contractuelle : adapter l'horizon au cycle
  d'achat de chaque activité (`CHURN_HORIZON_DAYS`).
- Pistes : orchestration (Airflow / Dagster), transformations SQL en dbt avec tests, calibration isotonique des
  probabilités, CLV (BG/NBD + Gamma-Gamma), suivi de l'efficacité des actions (`statut_action`) et tests A/B
  sur les campagnes de réactivation, CI GitHub Actions régénérant `docs/index.html` Ã  chaque push.

