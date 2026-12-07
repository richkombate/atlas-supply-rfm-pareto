-- =============================================================================
-- BLOC 4a — Radar anti-churn : causes de départ identifiées
-- -----------------------------------------------------------------------------
-- Périmètre : clients en alerte (mart_churn_alerts) = clients non perdus avec
-- probabilité de churn ≥ 50 % OU ratio_retard > 1.5 sur un compte rentable.
-- Les clauses [[ ... ]] sont des filtres optionnels Metabase reliés aux filtres
-- « Commercial » et « Segment » du dashboard (ignorées si non renseignées).
-- =============================================================================

-- @card: churn_raisons
-- @title: Principales causes de décrochage — clients en alerte
-- @display: row
-- @description: Nombre de clients en alerte par raison principale, avec le CA 12 mois en jeu et la perte attendue.
SELECT
    raison_principale_churn,
    COUNT(*)                            AS nb_clients,
    ROUND(SUM(ca_12_mois), 0)           AS ca_12_mois_en_jeu,
    ROUND(SUM(perte_ca_attendue), 0)    AS perte_ca_attendue,
    ROUND(AVG(probabilite_churn), 1)    AS proba_churn_moyenne_pct
FROM analytics.mart_churn_alerts
WHERE 1 = 1
    [[AND commercial_attitre = {{commercial}}]]
    [[AND segment_rfm = {{segment}}]]
GROUP BY raison_principale_churn
ORDER BY nb_clients DESC, perte_ca_attendue DESC
