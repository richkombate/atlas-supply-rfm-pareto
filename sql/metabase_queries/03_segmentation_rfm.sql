-- =============================================================================
-- BLOC 3 — Segmentation RFM & santé du portefeuille
-- =============================================================================

-- @card: segments_repartition
-- @title: Poids des segments RFM — % des clients vs % du CA
-- @display: bar
-- @description: Barres empilées à 100 % : comparer le poids d'un segment en nombre de clients et en chiffre d'affaires.
WITH seg AS (
    SELECT
        segment_rfm,
        CASE segment_rfm
            WHEN 'Champions'          THEN 1
            WHEN 'Clients Fidèles'    THEN 2
            WHEN 'Nouveaux'           THEN 3
            WHEN 'À fort potentiel'   THEN 4
            WHEN 'À risque de départ' THEN 5
            WHEN 'En hibernation'     THEN 6
            ELSE 7
        END                         AS ordre_segment,
        COUNT(*)                    AS nb_clients,
        SUM(montant_ca_total)       AS ca
    FROM analytics.mart_rfm_pareto
    GROUP BY segment_rfm
),
tot AS (SELECT SUM(nb_clients) AS tot_nb, SUM(ca) AS tot_ca FROM seg)
SELECT indicateur, segment_rfm, part_pct
FROM (
    SELECT 1 AS ordre_indicateur, 'Clients' AS indicateur, segment_rfm, ordre_segment,
           ROUND(100.0 * seg.nb_clients / tot.tot_nb, 1) AS part_pct
    FROM seg CROSS JOIN tot
    UNION ALL
    SELECT 2, 'Chiffre d''affaires', segment_rfm, ordre_segment,
           ROUND(100.0 * seg.ca / tot.tot_ca, 1)
    FROM seg CROSS JOIN tot
) x
ORDER BY ordre_indicateur, ordre_segment

-- @card: matrice_recence_frequence
-- @title: Matrice Récence × Fréquence — segment dominant par cellule
-- @display: scatter
-- @description: Score R (1 = ancien, 5 = récent) en abscisse, score F en ordonnée ; taille = nombre de clients.
WITH cellule AS (
    SELECT
        score_r, score_f, segment_rfm,
        COUNT(*)                                                             AS nb,
        SUM(montant_ca_total)                                                AS ca,
        ROW_NUMBER() OVER (PARTITION BY score_r, score_f
                           ORDER BY COUNT(*) DESC, SUM(montant_ca_total) DESC) AS rn
    FROM analytics.mart_rfm_pareto
    GROUP BY score_r, score_f, segment_rfm
),
total AS (
    SELECT score_r, score_f, SUM(nb)::int AS nb_clients, SUM(ca) AS ca_total
    FROM cellule
    GROUP BY score_r, score_f
)
SELECT
    t.score_r,
    t.score_f,
    c.segment_rfm                                   AS segment_dominant,
    t.nb_clients,
    ROUND(t.ca_total, 0)                            AS ca_total,
    ROUND(100.0 * c.nb / t.nb_clients, 0)           AS pct_segment_dominant
FROM total t
JOIN cellule c ON c.score_r = t.score_r AND c.score_f = t.score_f AND c.rn = 1
ORDER BY t.score_r, t.score_f

-- @card: segments_synthese
-- @title: Synthèse par segment RFM
-- @display: table
-- @description: Profil moyen de chaque segment (valeur, rythme d'achat, risque).
SELECT
    segment_rfm,
    COUNT(*)                                                        AS nb_clients,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1)              AS pct_clients,
    ROUND(SUM(montant_ca_total), 0)                                 AS ca_total,
    ROUND(100.0 * SUM(montant_ca_total)
          / SUM(SUM(montant_ca_total)) OVER (), 1)                  AS pct_ca,
    ROUND(100.0 * SUM(marge_totale) / NULLIF(SUM(montant_ca_total), 0), 1) AS taux_marge_pct,
    ROUND(AVG(panier_moyen), 0)                                     AS panier_moyen,
    ROUND(AVG(recence_jours), 0)                                    AS recence_moyenne_jours,
    ROUND(AVG(frequence_commandes), 1)                              AS frequence_12m_moyenne,
    ROUND(AVG(probabilite_churn), 1)                                AS proba_churn_moyenne_pct
FROM analytics.mart_rfm_pareto
GROUP BY segment_rfm
ORDER BY ca_total DESC
