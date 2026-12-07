-- =============================================================================
-- Atlas Supply — Schéma analytique (PostgreSQL 15)
-- -----------------------------------------------------------------------------
-- Exécuté :
--   1) automatiquement par PostgreSQL au premier démarrage (docker-entrypoint-initdb.d)
--   2) à chaque run du pipeline ETL (rafraîchissement complet, idempotent)
-- Les tables sont recréées (DROP ... CASCADE) pour garantir un schéma toujours
-- aligné sur le code. Les questions Metabase étant en SQL natif, elles restent
-- valides après chaque rechargement.
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS analytics;

DROP TABLE IF EXISTS analytics.mart_model_metrics           CASCADE;
DROP TABLE IF EXISTS analytics.mart_recommandations_actions CASCADE;
DROP TABLE IF EXISTS analytics.mart_churn_alerts            CASCADE;
DROP TABLE IF EXISTS analytics.mart_rfm_pareto              CASCADE;
DROP TABLE IF EXISTS analytics.fact_transactions            CASCADE;
DROP TABLE IF EXISTS analytics.dim_clients                  CASCADE;
DROP TABLE IF EXISTS analytics.etl_run_log                  CASCADE;

-- -----------------------------------------------------------------------------
-- Dimension clients
-- -----------------------------------------------------------------------------
CREATE TABLE analytics.dim_clients (
    client_id               VARCHAR(20)  PRIMARY KEY,
    nom_entreprise          VARCHAR(200) NOT NULL,
    type_client             VARCHAR(3)   NOT NULL CHECK (type_client IN ('B2B', 'B2C')),
    secteur                 VARCHAR(80)  NOT NULL,
    pays                    VARCHAR(60)  NOT NULL,
    ville                   VARCHAR(100),
    commercial_attitre      VARCHAR(100) NOT NULL,
    date_creation_compte    DATE
);

-- -----------------------------------------------------------------------------
-- Faits : une ligne = une ligne de commande (catégorie produit)
-- -----------------------------------------------------------------------------
CREATE TABLE analytics.fact_transactions (
    transaction_id          VARCHAR(40)   PRIMARY KEY,
    commande_id             VARCHAR(30)   NOT NULL,
    client_id               VARCHAR(20)   NOT NULL REFERENCES analytics.dim_clients (client_id),
    date_commande           DATE          NOT NULL,
    categorie_produit       VARCHAR(80)   NOT NULL,
    quantite                INTEGER       NOT NULL CHECK (quantite > 0),
    chiffre_affaires        NUMERIC(14,2) NOT NULL,
    cout_revient            NUMERIC(14,2) NOT NULL,
    marge_brute             NUMERIC(14,2) NOT NULL,
    statut_paiement         VARCHAR(20)   NOT NULL
        CHECK (statut_paiement IN ('Payé', 'En attente', 'Impayé', 'Annulé'))
);
CREATE INDEX idx_fact_client     ON analytics.fact_transactions (client_id);
CREATE INDEX idx_fact_date       ON analytics.fact_transactions (date_commande);
CREATE INDEX idx_fact_commande   ON analytics.fact_transactions (commande_id);

-- -----------------------------------------------------------------------------
-- Mart RFM + Pareto + Churn (une ligne par client)
-- -----------------------------------------------------------------------------
CREATE TABLE analytics.mart_rfm_pareto (
    client_id                       VARCHAR(20) PRIMARY KEY REFERENCES analytics.dim_clients (client_id),
    nom_entreprise                  VARCHAR(200) NOT NULL,
    type_client                     VARCHAR(3)   NOT NULL,
    secteur                         VARCHAR(80)  NOT NULL,
    pays                            VARCHAR(60)  NOT NULL,
    commercial_attitre              VARCHAR(100) NOT NULL,
    date_premiere_commande          DATE,
    date_derniere_commande          DATE,
    anciennete_jours                INTEGER,
    -- RFM
    recence_jours                   INTEGER      NOT NULL,
    frequence_commandes             INTEGER      NOT NULL,   -- commandes sur 12 mois glissants
    nb_commandes_total              INTEGER      NOT NULL,
    montant_ca_total                NUMERIC(14,2) NOT NULL,  -- CA sur toute la période observée
    ca_12_mois                      NUMERIC(14,2) NOT NULL,
    marge_totale                    NUMERIC(14,2) NOT NULL,
    taux_marge_pct                  NUMERIC(6,2),
    panier_moyen                    NUMERIC(14,2),
    score_r                         SMALLINT     NOT NULL CHECK (score_r BETWEEN 1 AND 5),
    score_f                         SMALLINT     NOT NULL CHECK (score_f BETWEEN 1 AND 5),
    score_m                         SMALLINT     NOT NULL CHECK (score_m BETWEEN 1 AND 5),
    code_rfm                        VARCHAR(3)   NOT NULL,
    segment_rfm                     VARCHAR(40)  NOT NULL,
    -- Pareto
    rang_ca                         INTEGER      NOT NULL,
    ca_cumule                       NUMERIC(16,2) NOT NULL,
    pct_ca_cumule                   NUMERIC(7,4) NOT NULL,   -- 0 → 1
    pct_clients_cumule              NUMERIC(7,4) NOT NULL,   -- 0 → 1
    est_top_20_pareto               BOOLEAN      NOT NULL,
    -- Rythme d'achat & churn
    intervalle_moyen_jours          NUMERIC(8,1) NOT NULL,
    intervalle_estime               BOOLEAN      NOT NULL,   -- TRUE si < 2 commandes (médiane globale)
    ratio_retard                    NUMERIC(8,2) NOT NULL,
    alerte_retard                   BOOLEAN      NOT NULL,   -- ratio_retard > 1.5
    variation_frequence_pct         NUMERIC(8,1),            -- 6 derniers mois vs 6 mois précédents
    variation_panier_pct            NUMERIC(8,1),
    probabilite_churn               NUMERIC(5,1) NOT NULL CHECK (probabilite_churn BETWEEN 0 AND 100),
    raison_principale_churn         VARCHAR(120) NOT NULL,
    action_fidelisation_recommandee VARCHAR(160) NOT NULL,
    priorite_action                 VARCHAR(2)   NOT NULL,
    date_reference                  DATE         NOT NULL
);
CREATE INDEX idx_rfm_segment    ON analytics.mart_rfm_pareto (segment_rfm);
CREATE INDEX idx_rfm_commercial ON analytics.mart_rfm_pareto (commercial_attitre);

-- -----------------------------------------------------------------------------
-- Alertes churn (clients à surveiller)
-- -----------------------------------------------------------------------------
CREATE TABLE analytics.mart_churn_alerts (
    client_id               VARCHAR(20) PRIMARY KEY REFERENCES analytics.dim_clients (client_id),
    nom_entreprise          VARCHAR(200) NOT NULL,
    commercial_attitre      VARCHAR(100) NOT NULL,
    segment_rfm             VARCHAR(40)  NOT NULL,
    montant_ca_total        NUMERIC(14,2) NOT NULL,
    ca_12_mois              NUMERIC(14,2) NOT NULL,
    recence_jours           INTEGER      NOT NULL,
    intervalle_moyen_jours  NUMERIC(8,1) NOT NULL,
    ratio_retard            NUMERIC(8,2) NOT NULL,
    probabilite_churn       NUMERIC(5,1) NOT NULL,
    raison_principale_churn VARCHAR(120) NOT NULL,
    niveau_alerte           VARCHAR(10)  NOT NULL CHECK (niveau_alerte IN ('Critique', 'Élevé', 'Modéré')),
    perte_ca_attendue       NUMERIC(14,2) NOT NULL,      -- ca_12_mois × probabilité
    date_detection          DATE         NOT NULL
);

-- -----------------------------------------------------------------------------
-- Plan d'action commercial (une recommandation par client)
-- -----------------------------------------------------------------------------
CREATE TABLE analytics.mart_recommandations_actions (
    client_id               VARCHAR(20) PRIMARY KEY REFERENCES analytics.dim_clients (client_id),
    nom_entreprise          VARCHAR(200) NOT NULL,
    commercial_attitre      VARCHAR(100) NOT NULL,
    segment_rfm             VARCHAR(40)  NOT NULL,
    action_recommandee      VARCHAR(160) NOT NULL,
    canal                   VARCHAR(40)  NOT NULL,
    priorite                VARCHAR(2)   NOT NULL CHECK (priorite IN ('P1', 'P2', 'P3', 'P4')),
    delai_jours             INTEGER      NOT NULL,
    objectif                VARCHAR(160) NOT NULL,
    ca_en_jeu               NUMERIC(14,2) NOT NULL,
    statut_action           VARCHAR(20)  NOT NULL DEFAULT 'À lancer'
);

-- -----------------------------------------------------------------------------
-- Traçabilité : performance du modèle de churn & runs ETL
-- -----------------------------------------------------------------------------
CREATE TABLE analytics.mart_model_metrics (
    metrique        VARCHAR(60) PRIMARY KEY,
    valeur          NUMERIC(12,4),
    commentaire     VARCHAR(200)
);

CREATE TABLE analytics.etl_run_log (
    run_id          SERIAL PRIMARY KEY,
    etape           VARCHAR(60)  NOT NULL,
    source_donnees  VARCHAR(40),
    nb_lignes       INTEGER,
    execute_le      TIMESTAMP    NOT NULL DEFAULT NOW()
);

-- -----------------------------------------------------------------------------
-- Vue de confort pour l'exploration libre dans Metabase
-- -----------------------------------------------------------------------------
CREATE OR REPLACE VIEW analytics.v_ventes_mensuelles AS
SELECT
    DATE_TRUNC('month', f.date_commande)::date                  AS mois,
    c.type_client,
    f.categorie_produit,
    COUNT(DISTINCT f.commande_id)                               AS nb_commandes,
    COUNT(DISTINCT f.client_id)                                 AS nb_clients,
    SUM(f.chiffre_affaires)                                     AS chiffre_affaires,
    SUM(f.marge_brute)                                          AS marge_brute
FROM analytics.fact_transactions f
JOIN analytics.dim_clients c USING (client_id)
WHERE f.statut_paiement <> 'Annulé'
GROUP BY 1, 2, 3;
