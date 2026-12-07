-- =============================================================================
-- BLOC 4b — Plan d'action commercial (tableau opérationnel filtrable)
-- -----------------------------------------------------------------------------
-- Clients en alerte classés par CA historique décroissant, avec le diagnostic
-- (ratio de retard, probabilité de churn, raison) et l'action à mener.
-- Filtres dashboard : {{commercial}}, {{segment}} (optionnels).
-- =============================================================================

-- @card: plan_action_commercial
-- @title: Plan d'action anti-churn — clients à risque par CA décroissant
-- @display: table
-- @description: À traiter par priorité (P1 sous 48 h). ratio_retard > 1,5 = délai habituel entre deux commandes largement dépassé.
SELECT
    a.nom_entreprise                    AS client,
    a.commercial_attitre                AS commercial,
    a.segment_rfm                       AS segment,
    a.niveau_alerte,
    r.priorite,
    ROUND(a.montant_ca_total, 0)        AS ca_historique,
    ROUND(a.ca_12_mois, 0)              AS ca_12_mois,
    a.recence_jours,
    a.intervalle_moyen_jours,
    a.ratio_retard,
    a.probabilite_churn,
    a.raison_principale_churn,
    r.action_recommandee,
    r.delai_jours                       AS delai_action_jours,
    ROUND(a.perte_ca_attendue, 0)       AS perte_ca_attendue
FROM analytics.mart_churn_alerts a
JOIN analytics.mart_recommandations_actions r USING (client_id)
WHERE 1 = 1
    [[AND a.commercial_attitre = {{commercial}}]]
    [[AND a.segment_rfm = {{segment}}]]
ORDER BY a.montant_ca_total DESC
