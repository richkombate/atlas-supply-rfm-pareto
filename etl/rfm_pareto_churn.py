"""
Étape 2 du pipeline — Modélisation décisionnelle.

  1. RFM        : récence, fréquence (12 mois), montant → scores quintiles 1-5 → 7 segments métier
  2. Pareto     : rang CA, CA cumulé, % cumulés, flag Top 20 %
  3. Churn      : modèle RandomForest entraîné sur des « snapshots » historiques
                  (features à la date T, label = aucune commande dans les H jours suivants),
                  validé temporellement, puis appliqué à la date de référence
  4. Diagnostic : raison principale du décrochage + action commerciale + priorité

Entrées  : analytics.dim_clients, analytics.fact_transactions
Sorties  : analytics.mart_rfm_pareto, mart_churn_alerts, mart_recommandations_actions, mart_model_metrics
"""
from __future__ import annotations

import logging
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from db import get_engine, load_table

log = logging.getLogger("rfm_pareto_churn")

HORIZON = int(os.getenv("CHURN_HORIZON_DAYS", "90"))       # fenêtre de prédiction du churn
SEUIL_RETARD = 1.5                                         # ratio_retard au-delà duquel on alerte
SEUIL_CHURN = 50.0                                         # probabilité (%) déclenchant une alerte
SEED = int(os.getenv("SYNTH_SEED", "42"))

SEGMENTS_ORDRE = ["Champions", "Clients Fidèles", "Nouveaux", "À fort potentiel",
                  "À risque de départ", "En hibernation", "Perdus"]

RAISON_DELAI = "Délai inter-commande dépassé"
RAISON_FREQ = "Baisse de fréquence > 40%"
RAISON_PANIER = "Baisse du panier moyen > 25%"
RAISON_IMPAYES = "Incidents de paiement récurrents"
RAISON_MODELE = "Signaux faibles combinés (modèle)"
RAISON_AUCUNE = "Aucun signal de décrochage"

FEATURES = ["recence_jours", "anciennete_jours", "n_cmd_90", "n_cmd_180", "n_cmd_365", "nb_commandes_total",
            "log_ca_365", "log_panier_moyen", "variation_frequence_pct", "variation_panier_pct",
            "intervalle_moyen_jours", "ratio_retard", "taux_marge_pct", "nb_categories", "pct_impaye", "is_b2b"]


# --------------------------------------------------------------------------- #
# Préparation
# --------------------------------------------------------------------------- #
def load_inputs(engine) -> tuple[pd.DataFrame, pd.DataFrame]:
    clients = pd.read_sql("SELECT * FROM analytics.dim_clients", engine)
    tx = pd.read_sql("SELECT * FROM analytics.fact_transactions WHERE statut_paiement <> 'Annulé'", engine,
                     parse_dates=["date_commande"])
    for col in ("chiffre_affaires", "cout_revient", "marge_brute"):
        tx[col] = tx[col].astype(float)
    return clients, tx


def to_orders(tx: pd.DataFrame) -> pd.DataFrame:
    """Agrège les lignes au niveau commande (la fréquence se compte en commandes)."""
    return (tx.groupby(["client_id", "commande_id"], as_index=False)
              .agg(date=("date_commande", "min"), ca=("chiffre_affaires", "sum"), marge=("marge_brute", "sum")))


def build_features(tx: pd.DataFrame, orders: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    """Indicateurs comportementaux d'un client calculés avec les seules données antérieures à `cutoff`."""
    o = orders[orders["date"] < cutoff].copy()
    lines = tx[tx["date_commande"] < cutoff]
    o["age"] = (cutoff - o["date"]).dt.days
    g = o.groupby("client_id")

    f = pd.DataFrame(index=g.size().index)
    f["date_premiere_commande"] = g["date"].min()
    f["date_derniere_commande"] = g["date"].max()
    f["recence_jours"] = (cutoff - f["date_derniere_commande"]).dt.days
    f["anciennete_jours"] = (cutoff - f["date_premiere_commande"]).dt.days
    f["nb_commandes_total"] = g.size()
    f["montant_ca_total"] = g["ca"].sum()
    f["marge_totale"] = g["marge"].sum()

    def win(lo: int, hi: int, col: str | None = None) -> pd.Series:
        sub = o[(o["age"] >= lo) & (o["age"] < hi)].groupby("client_id")
        res = sub.size() if col is None else sub[col].sum()
        return res.reindex(f.index, fill_value=0)

    f["n_cmd_90"] = win(0, 90)
    f["n_cmd_180"] = win(0, 182)
    f["n_cmd_365"] = win(0, 365)
    f["n_cmd_prev_180"] = win(182, 365)
    f["ca_12_mois"] = win(0, 365, "ca")
    ca_180, ca_prev = win(0, 182, "ca"), win(182, 365, "ca")

    f["frequence_commandes"] = f["n_cmd_365"]
    f["panier_moyen"] = f["montant_ca_total"] / f["nb_commandes_total"]
    f["taux_marge_pct"] = np.where(f["montant_ca_total"] > 0, 100 * f["marge_totale"] / f["montant_ca_total"], 0)

    # Variation 6 derniers mois vs 6 mois précédents (seulement si le client était actif avant)
    prev = f["n_cmd_prev_180"].replace(0, np.nan)
    f["variation_frequence_pct"] = 100 * (f["n_cmd_180"] - prev) / prev
    panier_6m = ca_180 / f["n_cmd_180"].replace(0, np.nan)
    panier_prev = ca_prev / prev
    # Sans commande récente, le panier récent est inconnu : on ne conclut pas à une baisse de panier
    f["variation_panier_pct"] = 100 * (panier_6m - panier_prev) / panier_prev

    # Intervalle moyen entre deux dates de commande distinctes
    dates = o[["client_id", "date"]].drop_duplicates().sort_values(["client_id", "date"])
    dates["gap"] = dates.groupby("client_id")["date"].diff().dt.days
    intervalle = dates.groupby("client_id")["gap"].mean().reindex(f.index)
    f["intervalle_estime"] = intervalle.isna()
    mediane = float(intervalle.median()) if intervalle.notna().any() else 30.0
    f["intervalle_moyen_jours"] = intervalle.fillna(mediane).clip(lower=1)
    f["ratio_retard"] = f["recence_jours"] / f["intervalle_moyen_jours"]

    lg = lines.groupby("client_id")
    f["nb_categories"] = lg["categorie_produit"].nunique().reindex(f.index, fill_value=0)
    f["pct_impaye"] = (100 * lines.assign(imp=lines["statut_paiement"].eq("Impayé"))
                       .groupby("client_id")["imp"].mean()).reindex(f.index, fill_value=0)
    f["log_ca_365"] = np.log1p(f["ca_12_mois"])
    f["log_panier_moyen"] = np.log1p(f["panier_moyen"])
    return f


# --------------------------------------------------------------------------- #
# 1. RFM
# --------------------------------------------------------------------------- #
def quintile(values: pd.Series, tiebreak: pd.Series, best_is_lowest: bool) -> pd.Series:
    """Score 1-5 par quintiles de rang (5 = meilleur quintile).
    Les ex-æquo sont départagés par un critère secondaire trié dans le même sens."""
    order = pd.DataFrame({"v": values, "t": tiebreak}).sort_values(["v", "t"], ascending=best_is_lowest)
    ranks = pd.Series(np.arange(1, len(order) + 1), index=order.index)
    scores = 5 - pd.qcut(ranks, 5, labels=False)  # rang 1 (meilleur) → score 5
    return scores.reindex(values.index).astype(int)


def segment(row: pd.Series) -> str:
    r, f, m = row["score_r"], row["score_f"], row["score_m"]
    if row["recence_jours"] > 270 or (r == 1 and f == 1):
        return "Perdus"
    if row["anciennete_jours"] <= 120:
        return "Nouveaux"
    if r >= 4 and f >= 4 and m >= 4:
        return "Champions"
    if r >= 3 and f >= 3:
        return "Clients Fidèles"
    if r <= 2 and (f >= 3 or m >= 4):
        return "À risque de départ"
    if r >= 3:
        return "À fort potentiel"
    return "En hibernation"


def compute_rfm(feat: pd.DataFrame) -> pd.DataFrame:
    df = feat.copy()
    # R : une récence FAIBLE est meilleure ; F et M : une valeur ÉLEVÉE est meilleure
    df["score_r"] = quintile(df["recence_jours"], -df["frequence_commandes"], best_is_lowest=True)
    df["score_f"] = quintile(df["frequence_commandes"], df["montant_ca_total"], best_is_lowest=False)
    df["score_m"] = quintile(df["montant_ca_total"], df["frequence_commandes"], best_is_lowest=False)
    df["code_rfm"] = df["score_r"].astype(str) + df["score_f"].astype(str) + df["score_m"].astype(str)
    df["segment_rfm"] = df.apply(segment, axis=1)
    return df


# --------------------------------------------------------------------------- #
# 2. Pareto
# --------------------------------------------------------------------------- #
def compute_pareto(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["montant_ca_total", "marge_totale"], ascending=False).copy()
    n = len(df)
    df["rang_ca"] = np.arange(1, n + 1)
    df["ca_cumule"] = df["montant_ca_total"].cumsum()
    df["pct_ca_cumule"] = df["ca_cumule"] / df["montant_ca_total"].sum()
    df["pct_clients_cumule"] = df["rang_ca"] / n
    df["est_top_20_pareto"] = df["rang_ca"] <= int(np.ceil(0.20 * n))
    return df


# --------------------------------------------------------------------------- #
# 3. Modèle de churn
# --------------------------------------------------------------------------- #
def build_training_set(tx: pd.DataFrame, orders: pd.DataFrame, ref: pd.Timestamp) -> pd.DataFrame:
    """Snapshots historiques : features à T, label = aucune commande entre T et T + HORIZON."""
    snaps = []
    first_date = orders["date"].min()
    for offset in range(HORIZON, 4 * HORIZON + 1, HORIZON):
        cutoff = ref - pd.Timedelta(days=offset)
        if (cutoff - first_date).days < 180:
            continue
        f = build_features(tx, orders, cutoff)
        f = f[f["recence_jours"] <= 365]  # les clients partis depuis > 1 an n'apportent pas d'information
        future = orders[(orders["date"] >= cutoff) & (orders["date"] < cutoff + pd.Timedelta(days=HORIZON))]
        f["churn"] = (~f.index.isin(future["client_id"].unique())).astype(int)
        f["snapshot_offset"] = offset
        snaps.append(f)
    return pd.concat(snaps)


def prepare_X(f: pd.DataFrame, clients: pd.DataFrame) -> pd.DataFrame:
    X = f.copy()
    X["is_b2b"] = X.index.map(clients.set_index("client_id")["type_client"].eq("B2B")).astype(int)
    X["variation_frequence_pct"] = X["variation_frequence_pct"].fillna(0).clip(-100, 300)
    X["variation_panier_pct"] = X["variation_panier_pct"].fillna(0).clip(-100, 300)
    return X[FEATURES].astype(float)


def train_churn_model(train: pd.DataFrame, clients: pd.DataFrame) -> tuple[RandomForestClassifier, dict]:
    params = dict(n_estimators=400, max_depth=7, min_samples_leaf=8, max_features="sqrt",
                  n_jobs=-1, random_state=SEED)
    # Validation temporelle : on apprend sur les snapshots anciens, on teste sur le plus récent
    valid_mask = train["snapshot_offset"] == HORIZON
    metrics: dict[str, tuple[float, str]] = {}
    if valid_mask.any() and (~valid_mask).any() and train.loc[valid_mask, "churn"].nunique() == 2:
        m = RandomForestClassifier(**params).fit(prepare_X(train[~valid_mask], clients), train.loc[~valid_mask, "churn"])
        y_val = train.loc[valid_mask, "churn"]
        p_val = m.predict_proba(prepare_X(train[valid_mask], clients))[:, 1]
        top = np.argsort(-p_val)[: max(1, len(p_val) // 10)]
        metrics = {
            "auc_validation": (roc_auc_score(y_val, p_val), "ROC AUC — snapshot le plus récent (validation temporelle)"),
            "average_precision": (average_precision_score(y_val, p_val), "Aire sous la courbe précision-rappel"),
            "brier_score": (brier_score_loss(y_val, p_val), "Calibration des probabilités (plus bas = mieux)"),
            "precision_top_decile": (float(y_val.iloc[top].mean()), "Part de churners réels dans les 10 % les plus à risque"),
            "taux_churn_observe": (float(y_val.mean()), f"Taux de churn observé à {HORIZON} jours (validation)"),
            "n_validation": (float(valid_mask.sum()), "Nombre d'observations de validation"),
        }
        log.info("Validation temporelle : AUC=%.3f | AP=%.3f | Brier=%.3f | précision top 10 %%=%.2f",
                 metrics["auc_validation"][0], metrics["average_precision"][0],
                 metrics["brier_score"][0], metrics["precision_top_decile"][0])
    model = RandomForestClassifier(**params).fit(prepare_X(train, clients), train["churn"])
    metrics["n_entrainement"] = (float(len(train)), "Observations (clients × snapshots) du modèle final")
    metrics["horizon_jours"] = (float(HORIZON), "Horizon de prédiction du churn")
    for name, imp in sorted(zip(FEATURES, model.feature_importances_), key=lambda x: -x[1])[:6]:
        metrics[f"importance_{name}"] = (float(imp), "Importance de la variable (Gini)")
    return model, metrics


# --------------------------------------------------------------------------- #
# 4. Diagnostic & plan d'action
# --------------------------------------------------------------------------- #
def raison_principale(row: pd.Series) -> str:
    severites = {
        RAISON_DELAI: row["ratio_retard"] / SEUIL_RETARD,
        RAISON_FREQ: -row["variation_frequence_pct"] / 40 if pd.notna(row["variation_frequence_pct"]) else 0,
        RAISON_PANIER: -row["variation_panier_pct"] / 25 if pd.notna(row["variation_panier_pct"]) else 0,
        RAISON_IMPAYES: row["pct_impaye"] / 10,
    }
    raison, sev = max(severites.items(), key=lambda kv: kv[1])
    if sev > 1:
        return raison
    # Aucun seuil métier franchi : le risque vient de la combinaison de signaux captée par le modèle
    return RAISON_MODELE if row["probabilite_churn"] >= SEUIL_CHURN else RAISON_AUCUNE


def recommander(row: pd.Series) -> tuple[str, str, str, int, str]:
    """Retourne (action, canal, priorité, délai en jours, objectif)."""
    seg, p, m, raison = row["segment_rfm"], row["probabilite_churn"], row["score_m"], row["raison_principale_churn"]
    gros_compte = row["est_top_20_pareto"] or m >= 4
    if seg == "Perdus":
        if gros_compte:
            return ("Enquête de satisfaction + offre win-back -15 %", "Téléphone + email", "P2", 14,
                    "Comprendre le départ et reconquérir un compte stratégique")
        return ("Campagne win-back automatisée -15 %", "Email automatisé", "P4", 30,
                "Réactivation à faible coût")
    if p >= 60 and gros_compte:
        return ("Appel Account Manager + audit sous 48h", "Téléphone / visite", "P1", 2,
                "Sécuriser le CA et traiter la cause du décrochage")
    if p >= SEUIL_CHURN or row["ratio_retard"] > SEUIL_RETARD:
        prio = "P2" if m >= 3 else "P3"
        if raison == RAISON_PANIER:
            return ("Offre volume VIP (remise par paliers)", "Rendez-vous commercial", prio, 7,
                    "Restaurer le panier moyen")
        if raison == RAISON_FREQ:
            return ("Campagne réactivation -10 %", "Email + relance téléphonique", prio, 7,
                    "Relancer le rythme de commande")
        if raison == RAISON_IMPAYES:
            return ("Point recouvrement + conditions de paiement adaptées", "Téléphone", "P2", 7,
                    "Lever le frein financier sans perdre le client")
        return ("Relance personnalisée + rappel de réassort", "Téléphone", prio, 5,
                "Déclencher la prochaine commande")
    regles = {
        "Champions": ("Programme VIP : accès prioritaire & remerciement", "Account Manager", "P3", 30,
                      "Fidéliser et obtenir des recommandations"),
        "Clients Fidèles": ("Cross-sell catégories complémentaires", "Email personnalisé", "P3", 30,
                            "Augmenter la part de portefeuille"),
        "Nouveaux": ("Onboarding : séquence de bienvenue J+7 / J+30", "Email + appel", "P3", 7,
                     "Transformer l'essai en 2e commande"),
        "À fort potentiel": ("Offre montée en gamme / 2e commande -5 %", "Email", "P3", 14,
                             "Augmenter fréquence et panier"),
        "À risque de départ": ("Campagne réactivation -10 %", "Email + relance téléphonique", "P2", 7,
                               "Relancer le rythme de commande"),
    }
    return regles.get(seg, ("Newsletter + offre réactivation -10 %", "Email", "P4", 30, "Réveiller le compte"))


def niveau_alerte(row: pd.Series) -> str:
    p, gros_retard = row["probabilite_churn"], row["ratio_retard"] > 3 and row["score_m"] >= 4
    if p >= 70 or (gros_retard and p >= 30):
        return "Critique"
    if p >= SEUIL_CHURN or gros_retard:
        return "Élevé"
    return "Modéré"


# --------------------------------------------------------------------------- #
def main() -> None:
    engine = get_engine()
    clients, tx = load_inputs(engine)
    orders = to_orders(tx)
    ref = orders["date"].max() + pd.Timedelta(days=1)
    log.info("Date de référence : %s | %s clients | %s commandes", ref.date(), clients.shape[0], len(orders))

    # 1-2. RFM + Pareto à la date de référence
    feat = build_features(tx, orders, ref)
    df = compute_pareto(compute_rfm(feat))

    # 3. Churn
    train = build_training_set(tx, orders, ref)
    log.info("Jeu d'entraînement : %s observations, taux de churn %.1f %%", len(train), 100 * train["churn"].mean())
    model, metrics = train_churn_model(train, clients)
    df["probabilite_churn"] = (100 * model.predict_proba(prepare_X(df, clients))[:, 1]).round(1)

    # 4. Diagnostic + actions
    df["raison_principale_churn"] = df.apply(raison_principale, axis=1)
    reco = df.apply(recommander, axis=1, result_type="expand")
    reco.columns = ["action_recommandee", "canal", "priorite", "delai_jours", "objectif"]
    df = df.join(reco)

    dim = clients.set_index("client_id")
    df = df.join(dim[["nom_entreprise", "type_client", "secteur", "pays", "commercial_attitre"]])
    df.index.name = "client_id"
    df = df.reset_index()
    df["alerte_retard"] = df["ratio_retard"] > SEUIL_RETARD
    df["date_reference"] = ref.date()

    mart = pd.DataFrame({
        "client_id": df["client_id"], "nom_entreprise": df["nom_entreprise"], "type_client": df["type_client"],
        "secteur": df["secteur"], "pays": df["pays"], "commercial_attitre": df["commercial_attitre"],
        "date_premiere_commande": df["date_premiere_commande"].dt.date,
        "date_derniere_commande": df["date_derniere_commande"].dt.date,
        "anciennete_jours": df["anciennete_jours"], "recence_jours": df["recence_jours"],
        "frequence_commandes": df["frequence_commandes"], "nb_commandes_total": df["nb_commandes_total"],
        "montant_ca_total": df["montant_ca_total"].round(2), "ca_12_mois": df["ca_12_mois"].round(2),
        "marge_totale": df["marge_totale"].round(2), "taux_marge_pct": df["taux_marge_pct"].round(2),
        "panier_moyen": df["panier_moyen"].round(2),
        "score_r": df["score_r"], "score_f": df["score_f"], "score_m": df["score_m"],
        "code_rfm": df["code_rfm"], "segment_rfm": df["segment_rfm"],
        "rang_ca": df["rang_ca"], "ca_cumule": df["ca_cumule"].round(2),
        "pct_ca_cumule": df["pct_ca_cumule"].round(4), "pct_clients_cumule": df["pct_clients_cumule"].round(4),
        "est_top_20_pareto": df["est_top_20_pareto"],
        "intervalle_moyen_jours": df["intervalle_moyen_jours"].round(1), "intervalle_estime": df["intervalle_estime"],
        "ratio_retard": df["ratio_retard"].round(2), "alerte_retard": df["alerte_retard"],
        "variation_frequence_pct": df["variation_frequence_pct"].round(1),
        "variation_panier_pct": df["variation_panier_pct"].round(1),
        "probabilite_churn": df["probabilite_churn"], "raison_principale_churn": df["raison_principale_churn"],
        "action_fidelisation_recommandee": df["action_recommandee"], "priorite_action": df["priorite"],
        "date_reference": df["date_reference"],
    })

    # Alerte = client non perdu ET (probabilité élevée OU retard anormal sur un compte rentable)
    alerts = df[(df["segment_rfm"] != "Perdus") &
                ((df["probabilite_churn"] >= SEUIL_CHURN) | (df["alerte_retard"] & (df["score_m"] >= 3)))].copy()
    alerts["niveau_alerte"] = alerts.apply(niveau_alerte, axis=1)
    mart_alerts = pd.DataFrame({
        "client_id": alerts["client_id"], "nom_entreprise": alerts["nom_entreprise"],
        "commercial_attitre": alerts["commercial_attitre"], "segment_rfm": alerts["segment_rfm"],
        "montant_ca_total": alerts["montant_ca_total"].round(2), "ca_12_mois": alerts["ca_12_mois"].round(2),
        "recence_jours": alerts["recence_jours"], "intervalle_moyen_jours": alerts["intervalle_moyen_jours"].round(1),
        "ratio_retard": alerts["ratio_retard"].round(2), "probabilite_churn": alerts["probabilite_churn"],
        "raison_principale_churn": alerts["raison_principale_churn"], "niveau_alerte": alerts["niveau_alerte"],
        "perte_ca_attendue": (alerts["ca_12_mois"] * alerts["probabilite_churn"] / 100).round(2),
        "date_detection": alerts["date_reference"],
    })

    mart_reco = pd.DataFrame({
        "client_id": df["client_id"], "nom_entreprise": df["nom_entreprise"],
        "commercial_attitre": df["commercial_attitre"], "segment_rfm": df["segment_rfm"],
        "action_recommandee": df["action_recommandee"], "canal": df["canal"], "priorite": df["priorite"],
        "delai_jours": df["delai_jours"].astype(int), "objectif": df["objectif"],
        "ca_en_jeu": np.where(df["segment_rfm"] == "Perdus", df["montant_ca_total"], df["ca_12_mois"]).round(2),
        "statut_action": "À lancer",
    })

    mart_metrics = pd.DataFrame([{"metrique": k, "valeur": round(v, 4), "commentaire": c}
                                 for k, (v, c) in metrics.items()])

    # Chargement (ordre compatible avec les clés étrangères)
    load_table(engine, mart, "mart_rfm_pareto")
    load_table(engine, mart_alerts, "mart_churn_alerts")
    load_table(engine, mart_reco, "mart_recommandations_actions")
    load_table(engine, mart_metrics, "mart_model_metrics")
    pd.DataFrame([{"etape": "rfm_pareto_churn", "source_donnees": None, "nb_lignes": len(mart)}]).to_sql(
        "etl_run_log", engine, schema="analytics", if_exists="append", index=False)

    top20 = mart.loc[mart["est_top_20_pareto"], "montant_ca_total"].sum() / mart["montant_ca_total"].sum()
    log.info("Top 20 %% des clients = %.1f %% du CA | segments : %s", 100 * top20,
             mart["segment_rfm"].value_counts().reindex(SEGMENTS_ORDRE).fillna(0).astype(int).to_dict())
    log.info("Alertes churn : %s clients (%s critiques)", len(mart_alerts),
             int((mart_alerts["niveau_alerte"] == "Critique").sum()))


if __name__ == "__main__":
    main()
