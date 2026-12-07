-- =============================================================================
-- BLOC 1 — Bandeau KPIs exécutifs
-- -----------------------------------------------------------------------------
-- Convention : chaque requête est précédée d'un en-tête `-- @card:` lu par
-- setup_metabase.py (création des questions) et export_static_report.py
-- (rapport GitHub Pages). Copier-coller le SQL dans l'éditeur Metabase fonctionne
-- aussi tel quel.
--
-- Une seule requête, cinq cartes « Nombre » dans Metabase (paramètre
-- `scalar.field`) : CA total, marge brute, part du CA du Top 20 %, nombre de
-- Champions, CA à risque.
-- Définition du « CA à risque » : CA des 12 derniers mois des clients du segment
-- « À risque de départ » ayant un historique de valeur élevé (score M ≥ 3).
-- =============================================================================

-- @card: kpis_executifs
-- @title: KPIs exécutifs
-- @display: scalar
-- @description: Indicateurs de pilotage calculés sur toute la période observée.
WITH base AS (
    SELECT
        SUM(montant_ca_total)                                                       AS ca,
        SUM(marge_totale)                                                           AS marge,
        SUM(montant_ca_total) FILTER (WHERE est_top_20_pareto)                      AS ca_top20,
        SUM(marge_totale)     FILTER (WHERE est_top_20_pareto)                      AS marge_top20,
        COUNT(*)              FILTER (WHERE segment_rfm = 'Champions')              AS nb_champions,
        SUM(ca_12_mois)       FILTER (WHERE segment_rfm = 'À risque de départ'
                                        AND score_m >= 3)                           AS ca_risque,
        COUNT(*)              FILTER (WHERE segment_rfm = 'À risque de départ'
                                        AND score_m >= 3)                           AS nb_risque,
        COUNT(*)                                                                    AS nb_clients,
        MAX(date_reference)                                                         AS date_reference
    FROM analytics.mart_rfm_pareto
)
SELECT
    ROUND(ca, 0)                                    AS ca_total,
    ROUND(marge, 0)                                 AS marge_brute_globale,
    ROUND(100 * ca_top20 / NULLIF(ca, 0), 1)        AS part_ca_top20_pct,
    nb_champions,
    ROUND(COALESCE(ca_risque, 0), 0)                AS ca_a_risque,
    ROUND(100 * marge / NULLIF(ca, 0), 1)           AS taux_marge_pct,
    ROUND(100 * marge_top20 / NULLIF(marge, 0), 1)  AS part_marge_top20_pct,
    nb_risque                                       AS nb_clients_a_risque,
    nb_clients,
    date_reference
FROM base
