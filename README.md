<div align="center">

# Atlas Supply â€” Pilotage Valeur Client, Pareto 80/20 & RÃ©tention

**Segmentation RFM Â· Analyse Pareto / Lorenz Â· PrÃ©diction du churn Â· Plan d'action commercial**

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-4169E1?logo=postgresql&logoColor=white)
![Metabase](https://img.shields.io/badge/Metabase-BI-509EE3?logo=metabase&logoColor=white)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-RandomForest-F7931E?logo=scikitlearn&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-GitHub%20Pages-3F4F75?logo=plotly&logoColor=white)

[**â–¶ Voir le tableau de bord en ligne**](https://richkombate.github.io/atlas-supply-rfm-pareto/) Â·
[DÃ©marrage en 1 commande](#-dÃ©marrage-rapide) Â·
[MÃ©thodologie](#-mÃ©thodologie) Â·
[Publier sur GitHub Pages](#-publier-la-dÃ©mo-sur-github-pages)

</div>

---

## ðŸŽ¯ Contexte

**Atlas Supply** est un distributeur fictif B2B/B2C (fournitures, informatique, EPI, emballageâ€¦) prÃ©sent en
Europe et en Afrique de l'Ouest. La direction pose trois questions :

| # | Question stratÃ©gique | RÃ©ponse apportÃ©e |
|---|---|---|
| 1 | **Qui sont les 20 % de clients qui font 80 % du CA et de la marge ?** | Courbe de Lorenz CA & marge, flag `est_top_20_pareto`, Top 15 des comptes |
| 2 | **Comment se rÃ©partissent les clients selon leur comportement d'achat ?** | Scores RFM 1-5 â†’ 7 segments mÃ©tier, matrice RÃ©cence Ã— FrÃ©quence |
| 3 | **Quels clients rentables dÃ©crochent, et que faire ?** | ModÃ¨le de churn (RandomForest), `ratio_retard`, raison principale, action et prioritÃ© par client |

Le projet est livrÃ© sous deux formes :

- **Stack locale complÃ¨te** (`docker compose up`) : PostgreSQL + pipeline Python + **Metabase avec dashboard
  dÃ©jÃ  construit** (provisionnÃ© par API au premier dÃ©marrage).
- **DÃ©mo statique** (`docs/index.html`) : les mÃªmes graphiques en Plotly, publiÃ©s par **GitHub Pages** â€”
  consultables par n'importe qui, sans Docker.

## ðŸ‘€ AperÃ§u

![AperÃ§u du rapport â€” KPIs et analyse Pareto](docs/assets/apercu_kpis_pareto.png)
![AperÃ§u du rapport â€” segmentation RFM](docs/assets/apercu_rfm.png)

## ðŸ“Œ RÃ©sultats clÃ©s (jeu synthÃ©tique par dÃ©faut, seed 42)

| Indicateur | Valeur |
|---|---|
| CA total / marge brute (24 mois) | **10,27 Mâ‚¬** / **2,28 Mâ‚¬** (22,2 %) |
| Part du CA rÃ©alisÃ©e par le Top 20 % des clients | **72,2 %** (68,1 % de la marge) |
| Clients *Champions* | **116** sur 500 â€” 64 % du CA |
| CA Ã  risque (clients *Ã€ risque de dÃ©part*, score M â‰¥ 3, CA 12 mois) | **513 kâ‚¬** sur 43 comptes |
| Clients en alerte churn | **124**, dont 37 critiques et 9 actions P1 Â« appel sous 48 h Â» |
| ModÃ¨le de churn â€” validation temporelle | **AUC 0,88** Â· prÃ©cision moyenne 0,75 Â· 84 % de vrais churners dans le top 10 % des scores |

> La rÃ¨gle des 80/20 est une heuristique : ici la concentration rÃ©elle est de 72/20. Le dashboard affiche
> la valeur mesurÃ©e, pas la valeur attendue. Les donnÃ©es sont fictives et gÃ©nÃ©rÃ©es de faÃ§on dÃ©terministe.

## ðŸ—ï¸ Architecture

```mermaid
flowchart LR
    subgraph SRC[Sources]
        A1[GÃ©nÃ©rateur synthÃ©tique<br/>500 clients Â· 15k lignes Â· 24 mois]
        A2[UCI Online Retail II<br/>tÃ©lÃ©chargement HTTP]
    end
    subgraph ETL[etl-worker Â· Python 3.11]
        B1[generate_or_load_data.py<br/>acquisition + repli automatique]
        B2[rfm_pareto_churn.py<br/>RFM Â· Pareto Â· RandomForest Â· actions]
        B3[export_static_report.py<br/>Plotly â†’ docs/index.html]
    end
    subgraph PG[postgres Â· PostgreSQL 15]
        C1[(analytics.dim_clients<br/>fact_transactions)]
        C2[(mart_rfm_pareto Â· mart_churn_alerts<br/>mart_recommandations_actions)]
        C3[(metabase_app<br/>config Metabase)]
    end
    Q[[sql/metabase_queries/*.sql<br/>source unique des graphiques]]
    MB[metabase :3000]
    MI[metabase-init<br/>setup_metabase.py Â· API REST]
    GH[GitHub Pages<br/>docs/index.html]

    A2 -. Ã©chec rÃ©seau .-> A1
    A1 --> B1
    A2 --> B1
    B1 --> C1 --> B2 --> C2
    C2 --> B3
    Q --> B3 --> GH
    Q --> MI --> MB
    C2 --> MB
    MB <--> C3
```

| Service | RÃ´le | Cycle de vie |
|---|---|---|
| `postgres` | EntrepÃ´t `atlas_dw` (schÃ©ma `analytics`) + base applicative `metabase_app` | permanent |
| `etl-worker` | Acquisition â†’ modÃ©lisation â†’ rapport statique | s'exÃ©cute puis s'arrÃªte |
| `metabase` | BI (`metabase/metabase:latest`), configuration stockÃ©e dans PostgreSQL | permanent |
| `metabase-init` | CrÃ©e l'admin, la connexion, les 12 questions et le dashboard via l'API | s'exÃ©cute puis s'arrÃªte |

## ðŸš€ DÃ©marrage rapide

PrÃ©requis : Docker Desktop (ou Docker Engine + Compose v2), ~2 Go de RAM libre pour Metabase.

```bash
git clone https://github.com/richkombate/atlas-supply-rfm-pareto.git
cd atlas-supply-rfm-pareto
cp .env.example .env            # facultatif : toutes les variables ont une valeur par dÃ©faut
docker compose up -d --build
docker compose logs -f metabase-init   # attendre Â« Dashboard crÃ©Ã© Â» (2 Ã  4 min au premier lancement)
```

| AccÃ¨s | URL | Identifiants |
|---|---|---|
| Metabase | http://localhost:3000 | `admin@atlas-supply.local` / `AtlasSupply2026!` |
| PostgreSQL | `localhost:5432` Â· base `atlas_dw` | `atlas` / `atlas_secret` |
| Rapport statique | `docs/index.html` (ouvrir dans un navigateur) | â€” |

Le dashboard est dÃ©fini comme page d'accueil de Metabase ; un lien public en lecture seule est aussi affichÃ©
dans les logs de `metabase-init`.

### Commandes utiles

```bash
docker compose run --rm etl-worker                        # relancer tout le pipeline (idempotent)
DATA_SOURCE=uci docker compose run --rm etl-worker        # donnÃ©es rÃ©elles UCI (repli auto si hors-ligne)
MB_FORCE_RECREATE=true docker compose run --rm metabase-init   # reconstruire questions + dashboard
docker compose exec postgres psql -U atlas -d atlas_dw    # explorer l'entrepÃ´t en SQL
docker compose down          # arrÃªter (donnÃ©es et dashboard conservÃ©s)
docker compose down -v       # tout supprimer, y compris le volume PostgreSQL
```

## ðŸ—ƒï¸ ModÃ¨le de donnÃ©es (schÃ©ma `analytics`)

| Table | Grain | Contenu principal |
|---|---|---|
| `dim_clients` | client | nom, type B2B/B2C, secteur, pays, ville, `commercial_attitre` |
| `fact_transactions` | ligne de commande | `transaction_id`, `commande_id`, `client_id`, `date_commande`, `categorie_produit`, `quantite`, `chiffre_affaires`, `cout_revient`, `marge_brute`, `statut_paiement` |
| `mart_rfm_pareto` | client | `recence_jours`, `frequence_commandes` (12 mois), `montant_ca_total`, `marge_totale`, `score_r/f/m`, `segment_rfm`, `rang_ca`, `ca_cumule`, `pct_ca_cumule`, `pct_clients_cumule`, `est_top_20_pareto`, `intervalle_moyen_jours`, `ratio_retard`, `probabilite_churn`, `raison_principale_churn`, `action_fidelisation_recommandee`, `priorite_action` |
| `mart_churn_alerts` | client en alerte | niveau (Critique / Ã‰levÃ© / ModÃ©rÃ©), `perte_ca_attendue` = CA 12 mois Ã— probabilitÃ© |
| `mart_recommandations_actions` | client | action, canal, prioritÃ© P1-P4, dÃ©lai, objectif, CA en jeu, statut |
| `mart_model_metrics` | mÃ©trique | AUC, prÃ©cision moyenne, Brier, importance des variables |
| `etl_run_log` | exÃ©cution | traÃ§abilitÃ© des runs et de la source utilisÃ©e |

Conventions : montants en euros `NUMERIC(14,2)`, transactions `AnnulÃ©` exclues de tous les indicateurs,
date de rÃ©fÃ©rence = lendemain de la derniÃ¨re commande observÃ©e (calculs reproductibles quel que soit le jour d'exÃ©cution).
Les noms de colonnes sont sans accents (`commercial_attitre`) pour Ã©viter les identifiants SQL entre guillemets.

## ðŸ§  MÃ©thodologie

### 1. Pareto / Lorenz
Clients triÃ©s par CA dÃ©croissant ; `pct_ca_cumule` et `pct_clients_cumule` tracent la courbe de Lorenz.
`est_top_20_pareto` marque les âŒˆ20 % Ã— NâŒ‰ premiers. La courbe de marge est calculÃ©e avec son propre tri
(un gros compte en CA n'est pas forcÃ©ment un gros compte en marge : remises volume, mix informatique Ã  faible marge).

### 2. RFM
- **R** = jours depuis la derniÃ¨re commande Â· **F** = commandes sur 12 mois glissants Â· **M** = CA cumulÃ©.
- Scores 1-5 par **quintiles de rang** ; les ex-Ã¦quo sont dÃ©partagÃ©s par un critÃ¨re secondaire (Ã©vite les
  quintiles vides quand beaucoup de clients ont la mÃªme frÃ©quence).

| Ordre | Segment | RÃ¨gle |
|---|---|---|
| 1 | Perdus | rÃ©cence > 270 j, ou R = 1 et F = 1 |
| 2 | Nouveaux | premiÃ¨re commande il y a moins de 120 j |
| 3 | Champions | R â‰¥ 4, F â‰¥ 4 et M â‰¥ 4 |
| 4 | Clients FidÃ¨les | R â‰¥ 3 et F â‰¥ 3 |
| 5 | Ã€ risque de dÃ©part | R â‰¤ 2 et (F â‰¥ 3 ou M â‰¥ 4) â€” de bons clients devenus silencieux |
| 6 | Ã€ fort potentiel | R â‰¥ 3 (rÃ©cents mais encore peu frÃ©quents) |
| 7 | En hibernation | tous les autres |

### 3. Churn
- **Rythme individuel** : `intervalle_moyen_jours` = dÃ©lai moyen entre deux dates de commande ;
  `ratio_retard = recence_jours / intervalle_moyen_jours` (alerte si > 1,5). Clients Ã  une seule commande :
  mÃ©diane globale (`intervalle_estime = TRUE`).
- **ModÃ¨le** : `RandomForestClassifier` (400 arbres, profondeur 7) entraÃ®nÃ© sur **4 instantanÃ©s historiques**
  (J-90, J-180, J-270, J-360) : variables calculÃ©es Ã  la date T, cible = *aucune commande entre T et T + 90 j*.
  16 variables : rÃ©cence, anciennetÃ©, commandes 90/180/365 j, CA 12 mois, panier, variations de frÃ©quence et
  de panier (6 derniers mois vs 6 prÃ©cÃ©dents), rythme, ratio de retard, taux de marge, nb de catÃ©gories,
  taux d'impayÃ©s, B2B.
- **Validation temporelle** sans fuite : apprentissage sur les instantanÃ©s anciens, test sur le plus rÃ©cent.
  Le modÃ¨le final est rÃ©-entraÃ®nÃ© sur tous les instantanÃ©s puis appliquÃ© Ã  la date de rÃ©fÃ©rence.
- **Raison principale** = signal mÃ©tier le plus sÃ©vÃ¨re, normalisÃ© par son seuil :
  Â« DÃ©lai inter-commande dÃ©passÃ© Â» (ratio > 1,5), Â« Baisse de frÃ©quence > 40% Â», Â« Baisse du panier moyen > 25% Â»,
  Â« Incidents de paiement rÃ©currents Â» (> 10 % d'impayÃ©s). Si aucun seuil n'est franchi mais que la
  probabilitÃ© dÃ©passe 50 % : Â« Signaux faibles combinÃ©s (modÃ¨le) Â».

> Le modÃ¨le et le ratio de retard sont complÃ©mentaires : un client trÃ¨s rÃ©gulier (une commande tous les 8 jours)
> peut avoir un ratio de 2,5 aprÃ¨s 3 semaines de silence tout en gardant une probabilitÃ© de churn Ã  90 jours
> faible. Il apparaÃ®t alors en alerte Â« ModÃ©rÃ© Â» avec une simple relance, pas en P1.

### 4. Plan d'action

| Situation | Action | PrioritÃ© |
|---|---|---|
| ProbabilitÃ© â‰¥ 60 % et compte Top 20 % ou M â‰¥ 4 | Appel Account Manager + audit sous 48h | P1 |
| En alerte, raison Â« panier Â» | Offre volume VIP (remise par paliers) | P2/P3 |
| En alerte, raison Â« frÃ©quence Â» | Campagne rÃ©activation -10 % | P2/P3 |
| En alerte, raison Â« impayÃ©s Â» | Point recouvrement + conditions de paiement adaptÃ©es | P2 |
| En alerte, raison Â« dÃ©lai Â» | Relance personnalisÃ©e + rappel de rÃ©assort | P2/P3 |
| Perdus Ã  forte valeur | EnquÃªte de satisfaction + offre win-back -15 % | P2 |
| Champions / FidÃ¨les / Nouveaux / Ã€ fort potentiel | Programme VIP / cross-sell / onboarding / montÃ©e en gamme | P3 |
| Perdus faible valeur, hibernation | Campagnes automatisÃ©es | P4 |

## ðŸ“Š Dashboard Metabase

**Â« Atlas Supply â€” Pilotage Valeur Client, Pareto 80/20 & RÃ©tention Â»** â€” filtres *Commercial* et *Segment*
reliÃ©s aux cartes du bloc 4.

| Bloc | Cartes | RequÃªte |
|---|---|---|
| 1 Â· KPIs exÃ©cutifs | CA total, marge brute, part du CA du Top 20 %, nb de Champions, CA Ã  risque | `01_kpis_executifs.sql` |
| 2 Â· Pareto 80/20 | Courbe de Lorenz CA & marge Â· Top 15 des clients les plus rentables (CA vs marge) | `02_courbe_pareto.sql` |
| 3 Â· Segmentation RFM | % clients vs % CA par segment (barres empilÃ©es) Â· matrice RÃ©cence Ã— FrÃ©quence Â· synthÃ¨se | `03_segmentation_rfm.sql` |
| 4 Â· Radar anti-churn | Causes de dÃ©crochage Â· plan d'action filtrable par commercial et segment | `04_analyse_churn_raisons.sql`, `05_plan_action_commercial.sql` |

Chaque requÃªte est prÃ©cÃ©dÃ©e d'un en-tÃªte `-- @card:` / `-- @title:` / `-- @display:`. Ces fichiers sont la
**source unique** : `setup_metabase.py` en fait des questions Metabase, `export_static_report.py` les exÃ©cute
pour le rapport statique. Les deux affichent donc les mÃªmes chiffres. Chaque bloc SQL peut aussi Ãªtre collÃ©
tel quel dans l'Ã©diteur SQL de Metabase (les clauses `[[ AND â€¦ {{commercial}} ]]` sont des filtres optionnels).

### Persistance & portabilitÃ© de la configuration Metabase

1. **Persistance** : Metabase stocke ses questions, dashboards et utilisateurs dans la base PostgreSQL
   `metabase_app` (et non dans le fichier H2 embarquÃ©), donc dans le volume `pg_data` : rien n'est perdu
   au redÃ©marrage.
2. **ReproductibilitÃ©** : la sÃ©rialisation native de Metabase (export/import YAML) est rÃ©servÃ©e aux Ã©ditions
   Pro/Enterprise. Le dashboard est donc **dÃ©crit en code** (`etl/setup_metabase.py` + `sql/metabase_queries/`)
   et recrÃ©Ã© par l'API REST sur toute instance vierge : un `git clone` suivi de `docker compose up` donne
   exactement le mÃªme dashboard, versionnÃ© dans Git et revu en pull request comme le reste du code.
3. Le script est **idempotent** (rien n'est recrÃ©Ã© si le dashboard existe) ; `MB_FORCE_RECREATE=true`
   archive l'ancienne collection et reconstruit tout aprÃ¨s une modification des requÃªtes.

## ðŸŒ Publier la dÃ©mo sur GitHub Pages

`docs/index.html` est un fichier autonome (Plotly chargÃ© depuis jsDelivr, donnÃ©es intÃ©grÃ©es) rÃ©gÃ©nÃ©rÃ© Ã  chaque
exÃ©cution du pipeline. Il est **versionnÃ©** pour que GitHub Pages le serve.

1. Pousser le dÃ©pÃ´t sur GitHub (avec `docs/index.html` Ã  jour : `docker compose run --rm etl-worker`).
2. **Settings â†’ Pages â†’ Build and deployment** : *Source* = **Deploy from a branch**, *Branch* = `main`,
   dossier = **`/docs`** â†’ *Save*.
3. AprÃ¨s 1 Ã  2 minutes, la dÃ©mo est en ligne sur `https://richkombate.github.io/atlas-supply-rfm-pareto/`.
4. Remplacer `richkombate` dans ce README et renseigner `GITHUB_REPO_URL` dans `.env` pour afficher le lien
   du dÃ©pÃ´t dans l'en-tÃªte du rapport.

Le fichier `docs/.nojekyll` dÃ©sactive le traitement Jekyll (inutile ici).

## ðŸ“ Structure du dÃ©pÃ´t

```text
atlas-supply-rfm-pareto/
â”œâ”€â”€ docker-compose.yml           # postgres, etl-worker, metabase, metabase-init
â”œâ”€â”€ .env.example                 # toutes les variables (valeurs par dÃ©faut intÃ©grÃ©es au compose)
â”œâ”€â”€ .gitignore
â”œâ”€â”€ README.md
â”œâ”€â”€ etl/
â”‚   â”œâ”€â”€ Dockerfile               # Python 3.11-slim, utilisateur non-root
â”‚   â”œâ”€â”€ requirements.txt         # dÃ©pendances Ã©pinglÃ©es
â”‚   â”œâ”€â”€ db.py                    # connexion, exÃ©cution SQL, lecture des requÃªtes @card
â”‚   â”œâ”€â”€ generate_or_load_data.py # Ã©tape 1 : synthÃ©tique ou UCI (+ repli automatique)
â”‚   â”œâ”€â”€ rfm_pareto_churn.py      # Ã©tape 2 : RFM, Pareto, churn, diagnostic, actions
â”‚   â”œâ”€â”€ export_static_report.py  # Ã©tape 3 : docs/index.html (Plotly)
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
â”œâ”€â”€ data/                        # cache des tÃ©lÃ©chargements (ignorÃ© par Git)
â””â”€â”€ docs/
    â”œâ”€â”€ index.html               # rapport interactif publiÃ© par GitHub Pages
    â”œâ”€â”€ .nojekyll
    â””â”€â”€ assets/                  # captures utilisÃ©es dans ce README
```

## ðŸ› ï¸ ExÃ©cution sans Docker (dÃ©veloppement)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r etl/requirements.txt
export POSTGRES_HOST=localhost POSTGRES_PORT=5432 POSTGRES_USER=atlas POSTGRES_PASSWORD=atlas_secret POSTGRES_DB=atlas_dw
cd etl
python generate_or_load_data.py && python rfm_pareto_churn.py && python export_static_report.py
python setup_metabase.py --dry-run   # inspecter les payloads envoyÃ©s Ã  Metabase
```

## ðŸ§¯ DÃ©pannage

| SymptÃ´me | Cause probable / solution |
|---|---|
| `port is already allocated` sur 5432 ou 3000 | Changer `POSTGRES_EXPOSED_PORT` ou `METABASE_PORT` dans `.env` |
| `metabase-init` attend longtemps | Premier dÃ©marrage de Metabase (migrations) : 2 Ã  4 min, suivre `docker compose logs -f metabase` |
| `Permission denied` sur `docs/index.html` (Linux) | Le conteneur Ã©crit avec l'UID 1000 : `sudo chown -R $(id -u):$(id -g) docs` ou `chmod o+w docs` |
| Le dashboard ne reflÃ¨te pas une requÃªte modifiÃ©e | `MB_FORCE_RECREATE=true docker compose run --rm metabase-init` |
| Mot de passe admin oubliÃ© / repartir de zÃ©ro | `docker compose down -v && docker compose up -d --build` |
| Ã‰volution d'API d'une future version de Metabase | Ã‰pingler `METABASE_VERSION` dans `.env` (ex. une version `v0.5x` testÃ©e) |

## ðŸ”­ Limites & pistes d'Ã©volution

- Les coÃ»ts de revient et les attributs clients du jeu UCI sont simulÃ©s (non fournis par la source).
- Le modÃ¨le prÃ©dit l'absence de commande Ã  90 jours, pas l'attrition contractuelle : adapter l'horizon au cycle
  d'achat de chaque activitÃ© (`CHURN_HORIZON_DAYS`).
- Pistes : orchestration (Airflow / Dagster), transformations SQL en dbt avec tests, calibration isotonique des
  probabilitÃ©s, CLV (BG/NBD + Gamma-Gamma), suivi de l'efficacitÃ© des actions (`statut_action`) et tests A/B
  sur les campagnes de rÃ©activation, CI GitHub Actions rÃ©gÃ©nÃ©rant `docs/index.html` Ã  chaque push.

