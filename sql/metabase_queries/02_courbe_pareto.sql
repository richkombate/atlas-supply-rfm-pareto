-- =============================================================================
-- BLOC 2 — Analyse Pareto (80/20)
-- =============================================================================

-- @card: pareto_lorenz
-- @title: Courbe de Lorenz — % cumulé des clients vs % cumulé du CA et de la marge
-- @display: line
-- @description: Clients triés par valeur décroissante. Plus la courbe s'écarte de la diagonale, plus la valeur est concentrée.
WITH ca AS (
    SELECT
        rang_ca                                 AS rang,
        100 * pct_clients_cumule                AS pct_clients_cumule,
        100 * pct_ca_cumule                     AS pct_ca_cumule
    FROM analytics.mart_rfm_pareto
),
marge AS (
    SELECT
        ROW_NUMBER() OVER (ORDER BY marge_totale DESC, client_id)            AS rang,
        100 * SUM(marge_totale) OVER (ORDER BY marge_totale DESC, client_id
                                      ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
            / NULLIF(SUM(marge_totale) OVER (), 0)                            AS pct_marge_cumulee
    FROM analytics.mart_rfm_pareto
)
SELECT
    0.0 AS pct_clients_cumule, 0.0 AS pct_ca_cumule, 0.0 AS pct_marge_cumulee, 0.0 AS repartition_egalitaire
UNION ALL
SELECT
    ROUND(ca.pct_clients_cumule, 2),
    ROUND(ca.pct_ca_cumule, 2),
    ROUND(marge.pct_marge_cumulee, 2),
    ROUND(ca.pct_clients_cumule, 2)
FROM ca
JOIN marge USING (rang)
ORDER BY pct_clients_cumule

-- @card: top15_clients_rentables
-- @title: Top 15 des clients les plus rentables — CA vs marge brute
-- @display: row
-- @description: Classement par marge brute cumulée sur la période.
SELECT
    nom_entreprise,
    ROUND(montant_ca_total, 0)  AS chiffre_affaires,
    ROUND(marge_totale, 0)      AS marge_brute,
    taux_marge_pct,
    segment_rfm,
    commercial_attitre
FROM analytics.mart_rfm_pareto
ORDER BY marge_totale DESC
LIMIT 15
