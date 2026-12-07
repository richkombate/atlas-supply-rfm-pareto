"""
Étape 1 du pipeline — Acquisition des données brutes.

Deux sources possibles (variable DATA_SOURCE) :
  * `synthetic` (défaut) : générateur réaliste Atlas Supply — 500 clients B2B/B2C,
    ~15 000 lignes de commande sur 24 mois, saisonnalité, marges variables par
    catégorie et remises, profils de churn simulés (déclin de fréquence, baisse
    du panier, départs).
  * `uci` : jeu réel « UCI Online Retail II » (téléchargement HTTP). Les coûts de
    revient, secteurs et commerciaux, absents du jeu public, sont simulés de façon
    déterministe. En cas d'échec réseau / parsing, bascule AUTOMATIQUE sur le mode
    synthétique : le pipeline ne s'arrête jamais pour une raison réseau.

Sortie : tables analytics.dim_clients et analytics.fact_transactions.
"""
from __future__ import annotations

import io
import logging
import os
import zipfile
from datetime import date, timedelta

import numpy as np
import pandas as pd
from faker import Faker

from db import DATA_DIR, SQL_DIR, get_engine, load_table, run_sql_file

log = logging.getLogger("acquisition")

# --------------------------------------------------------------------------- #
# Référentiels métier
# --------------------------------------------------------------------------- #
# prix médian (€), dispersion log, quantité de base B2B / B2C, fourchette de taux de marge
CATEGORIES: dict[str, dict] = {
    "Fournitures de bureau":     dict(prix=6.0,   sigma=0.50, q_b2b=45, q_b2c=5, marge=(0.32, 0.42)),
    "Informatique & Réseau":     dict(prix=180.0, sigma=0.70, q_b2b=4,  q_b2c=1, marge=(0.11, 0.19)),
    "Mobilier professionnel":    dict(prix=240.0, sigma=0.55, q_b2b=3,  q_b2c=1, marge=(0.26, 0.36)),
    "Hygiène & Entretien":       dict(prix=14.0,  sigma=0.45, q_b2b=30, q_b2c=4, marge=(0.28, 0.38)),
    "Emballage & Logistique":    dict(prix=9.0,   sigma=0.50, q_b2b=60, q_b2c=6, marge=(0.18, 0.27)),
    "EPI & Sécurité":            dict(prix=22.0,  sigma=0.55, q_b2b=25, q_b2c=2, marge=(0.30, 0.44)),
    "Consommables d'impression": dict(prix=38.0,  sigma=0.40, q_b2b=10, q_b2c=2, marge=(0.22, 0.31)),
    "Petit électroménager":      dict(prix=65.0,  sigma=0.50, q_b2b=3,  q_b2c=1, marge=(0.10, 0.18)),
}

SECTEURS_B2B = ["BTP & Construction", "Industrie manufacturière", "Hôtellerie-Restauration",
                "Santé & Cliniques", "Commerce de détail", "Transport & Logistique",
                "Collectivités & Administration", "Agroalimentaire", "Services aux entreprises"]

PAYS = {  # pays: (poids, villes)
    "France":        (0.50, None),
    "Belgique":      (0.12, ["Bruxelles", "Liège", "Anvers", "Namur", "Gand"]),
    "Suisse":        (0.08, ["Genève", "Lausanne", "Zurich", "Fribourg"]),
    "Luxembourg":    (0.04, ["Luxembourg", "Esch-sur-Alzette"]),
    "Maroc":         (0.08, ["Casablanca", "Rabat", "Tanger", "Marrakech"]),
    "Sénégal":       (0.06, ["Dakar", "Thiès", "Saint-Louis"]),
    "Côte d'Ivoire": (0.07, ["Abidjan", "Bouaké", "Yamoussoukro"]),
    "Togo":          (0.05, ["Lomé", "Kara", "Sokodé"]),
}

COMMERCIAUX_B2B = ["Claire Fontaine", "Julien Mercier", "Aïcha Diallo",
                   "Marc Lefèvre", "Sophie Bernard", "Koffi Mensah"]
EQUIPE_B2C = "Équipe E-commerce"

# Saisonnalité mensuelle (janv. → déc.) : creux estival, pic de fin d'année / rentrée
SAISONNALITE = np.array([0.88, 0.92, 1.02, 1.00, 1.04, 0.98, 0.86, 0.68, 1.10, 1.12, 1.18, 1.22])

# Profils comportementaux simulés (part du portefeuille)
PROFILS = {
    "stable": 0.50,
    "croissance": 0.10,
    "nouveau": 0.08,
    "declin_frequence": 0.12,
    "declin_panier": 0.07,
    "depart": 0.13,
}


# --------------------------------------------------------------------------- #
# Générateur synthétique
# --------------------------------------------------------------------------- #
def generate_synthetic(n_clients: int = 500, n_transactions: int = 15_000,
                       end_date: date | None = None, seed: int = 42) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    fake = Faker("fr_FR")
    Faker.seed(seed)
    end_date = end_date or date(2026, 11, 30)
    n_days = 730
    start_date = end_date - timedelta(days=n_days - 1)
    days = pd.date_range(start_date, end_date, freq="D")
    month_idx = days.month.values - 1
    weekday = days.weekday.values
    t = np.arange(n_days)

    # ---------------- Clients ----------------
    is_b2b = rng.random(n_clients) < 0.70
    pays_names = list(PAYS)
    pays_w = np.array([PAYS[p][0] for p in pays_names])
    pays = rng.choice(pays_names, size=n_clients, p=pays_w / pays_w.sum())
    profils = rng.choice(list(PROFILS), size=n_clients, p=list(PROFILS.values()))

    # Potentiel de valeur (log-normal → concentration de type Pareto)
    potentiel = rng.lognormal(mean=0.0, sigma=1.25, size=n_clients)
    potentiel = np.where(is_b2b, potentiel * 1.6, potentiel * 0.35)

    names, secteurs, villes, commerciaux = [], [], [], []
    used = set()
    for i in range(n_clients):
        if is_b2b[i]:
            name = fake.company()
            while name in used:
                name = f"{fake.company()} {fake.random_element(['Groupe', 'Distribution', 'Services', 'Industries'])}"
            secteurs.append(rng.choice(SECTEURS_B2B))
            commerciaux.append(COMMERCIAUX_B2B[int(rng.integers(0, len(COMMERCIAUX_B2B)))])
        else:
            name = f"{fake.first_name()} {fake.last_name()} (particulier)"
            while name in used:
                name = f"{fake.first_name()} {fake.last_name()} (particulier)"
            secteurs.append("Particulier")
            commerciaux.append(EQUIPE_B2C)
        used.add(name)
        villes_pays = PAYS[pays[i]][1]
        villes.append(fake.city() if villes_pays is None else rng.choice(villes_pays))
        names.append(name)

    # Préférences catégorielles (chaque client achète surtout 2-3 familles)
    cat_names = list(CATEGORIES)
    cat_pref = rng.dirichlet(np.full(len(cat_names), 0.55), size=n_clients)

    # ---------------- Intensité d'achat jour par jour ----------------
    base_rate = np.where(is_b2b, rng.lognormal(np.log(1.1), 0.55, n_clients),
                         rng.lognormal(np.log(0.45), 0.5, n_clients))  # commandes / mois
    base_rate *= potentiel ** 0.35  # les gros comptes commandent aussi plus souvent

    start_day = np.where(rng.random(n_clients) < 0.70, 0, rng.integers(0, 420, n_clients))
    end_day = np.full(n_clients, n_days)
    rate_mod = np.ones((n_clients, n_days))
    panier_mod = np.ones((n_clients, n_days))

    for i, prof in enumerate(profils):
        if prof == "nouveau":
            start_day[i] = rng.integers(n_days - 150, n_days - 20)
        elif prof == "croissance":
            rate_mod[i] = np.linspace(0.6, 1.8, n_days)
        elif prof == "declin_frequence":
            k = int(rng.integers(n_days - 300, n_days - 180))
            rate_mod[i, k:] = np.linspace(1.0, 0.25, n_days - k)
        elif prof == "declin_panier":
            k = int(rng.integers(n_days - 300, n_days - 180))
            panier_mod[i, k:] = np.linspace(1.0, 0.45, n_days - k)
            rate_mod[i, k:] = np.linspace(1.0, 0.7, n_days - k)
        elif prof == "depart":
            end_day[i] = rng.integers(n_days - 420, n_days - 100)
            start_day[i] = min(start_day[i], end_day[i] - 200)
            start_day[i] = max(start_day[i], 0)

    active = (t[None, :] >= start_day[:, None]) & (t[None, :] < end_day[:, None])
    week_f = np.where(weekday[None, :] < 5, 1.25, 0.15)
    week_f = np.where(is_b2b[:, None], week_f, 1.0)  # le B2C commande aussi le week-end
    intensity = (base_rate[:, None] / 30.0) * SAISONNALITE[month_idx][None, :] * rate_mod * week_f * active

    # Calibration pour viser n_transactions lignes (≈ 1,5 ligne par commande)
    lines_per_order = 1.5
    target_orders = n_transactions / lines_per_order
    intensity *= target_orders / intensity.sum()
    p = np.clip(intensity, 0, 0.9)
    orders_mask = rng.random(p.shape) < p
    # Chaque client actif passe au moins une commande
    for i in np.where(orders_mask.sum(axis=1) == 0)[0]:
        lo, hi = start_day[i], max(start_day[i] + 1, min(end_day[i], n_days))
        orders_mask[i, rng.integers(lo, hi)] = True

    ci, di = np.nonzero(orders_mask)
    order_df = pd.DataFrame({"ci": ci, "di": di}).sort_values(["di", "ci"]).reset_index(drop=True)

    # ---------------- Lignes de commande ----------------
    remise_client = np.where(potentiel > np.quantile(potentiel, 0.9), rng.uniform(0.07, 0.12, n_clients),
                             np.where(is_b2b, rng.uniform(0.0, 0.05, n_clients), 0.0))
    impaye_rate = np.where(np.isin(profils, ["depart", "declin_frequence"]), 0.06, 0.025)

    rows = []
    tx_counter = 0
    for k, (c, d) in enumerate(zip(order_df["ci"].values, order_df["di"].values), start=1):
        cmd_id = f"CMD-{k:06d}"
        cmd_date = days[d].date()
        n_lines = 1 + rng.binomial(3, 0.17)
        cats = rng.choice(len(cat_names), size=min(n_lines, len(cat_names)), replace=False, p=cat_pref[c])
        # Statut de paiement : commandes récentes souvent « En attente »
        u = rng.random()
        attente = 0.22 if d >= n_days - 45 else 0.0
        if u < attente:
            statut = "En attente"
        elif u < attente + impaye_rate[c]:
            statut = "Impayé"
        elif u < attente + impaye_rate[c] + 0.012:
            statut = "Annulé"
        else:
            statut = "Payé"
        for j in cats:
            cat = CATEGORIES[cat_names[j]]
            q_base = cat["q_b2b"] if is_b2b[c] else cat["q_b2c"]
            qte = max(1, int(rng.poisson(q_base * (potentiel[c] ** 0.45) * panier_mod[c, d])))
            prix = cat["prix"] * rng.lognormal(0, cat["sigma"] * 0.35)
            ca = qte * prix * (1 - remise_client[c])
            taux = rng.uniform(*cat["marge"]) - 0.8 * remise_client[c] + rng.normal(0, 0.015)
            taux = float(np.clip(taux, 0.03, 0.60))
            ca = round(float(ca), 2)
            cout = round(ca * (1 - taux), 2)
            tx_counter += 1
            rows.append((f"TX-{tx_counter:07d}", cmd_id, c, cmd_date, cat_names[j], qte,
                         ca, cout, round(ca - cout, 2), statut))

    tx = pd.DataFrame(rows, columns=["transaction_id", "commande_id", "ci", "date_commande",
                                     "categorie_produit", "quantite", "chiffre_affaires",
                                     "cout_revient", "marge_brute", "statut_paiement"])
    client_ids = np.array([f"CLI-{i + 1:04d}" for i in range(n_clients)])
    tx["client_id"] = client_ids[tx["ci"].values]
    tx = tx.drop(columns="ci")

    first_order = tx.groupby("client_id")["date_commande"].min()
    clients = pd.DataFrame({
        "client_id": client_ids,
        "nom_entreprise": names,
        "type_client": np.where(is_b2b, "B2B", "B2C"),
        "secteur": secteurs,
        "pays": pays,
        "ville": villes,
        "commercial_attitre": commerciaux,
    })
    creation = clients["client_id"].map(first_order)
    offset = pd.to_timedelta(rng.integers(0, 60, n_clients), unit="D")
    clients["date_creation_compte"] = (pd.to_datetime(creation) - offset).dt.date
    clients = clients[clients["client_id"].isin(tx["client_id"])].reset_index(drop=True)

    log.info("Synthétique : %s clients, %s commandes, %s lignes de transaction (profils : %s)",
             len(clients), tx["commande_id"].nunique(), len(tx),
             pd.Series(profils).value_counts().to_dict())
    return clients, tx


# --------------------------------------------------------------------------- #
# Jeu réel : UCI Online Retail II
# --------------------------------------------------------------------------- #
UCI_KEYWORDS = [  # (mots-clés dans la description, catégorie Atlas Supply)
    (("BAG", "BOX", "WRAP", "PAPER", "TISSUE", "RIBBON"), "Emballage & Logistique"),
    (("MUG", "CUP", "PLATE", "BOWL", "TEA", "CAKE", "SPOON", "JAR", "BOTTLE"), "Arts de la table"),
    (("LIGHT", "LANTERN", "CANDLE", "HOLDER", "LAMP"), "Éclairage & Décoration"),
    (("CHRISTMAS", "XMAS", "EASTER", "HEART", "VALENTINE"), "Articles saisonniers"),
    (("CARD", "PEN", "PENCIL", "NOTEBOOK", "STICKER", "CALENDAR", "BOOK"), "Fournitures de bureau"),
    (("SIGN", "FRAME", "CLOCK", "MIRROR", "CUSHION", "DOORMAT"), "Mobilier & Aménagement"),
]
UCI_MARGES = {"Emballage & Logistique": (0.18, 0.27), "Arts de la table": (0.30, 0.42),
              "Éclairage & Décoration": (0.34, 0.46), "Articles saisonniers": (0.38, 0.52),
              "Fournitures de bureau": (0.32, 0.42), "Mobilier & Aménagement": (0.26, 0.36),
              "Divers": (0.25, 0.35)}
UCI_PAYS = {"United Kingdom": "Royaume-Uni", "Germany": "Allemagne", "France": "France",
            "EIRE": "Irlande", "Spain": "Espagne", "Netherlands": "Pays-Bas", "Belgium": "Belgique",
            "Switzerland": "Suisse", "Portugal": "Portugal", "Italy": "Italie", "Norway": "Norvège",
            "Sweden": "Suède", "Denmark": "Danemark", "Finland": "Finlande", "Austria": "Autriche"}


def _uci_category(desc: str) -> str:
    d = str(desc).upper()
    for keys, cat in UCI_KEYWORDS:
        if any(k in d for k in keys):
            return cat
    return "Divers"


def load_uci(url: str, timeout: int = 60, seed: int = 42) -> tuple[pd.DataFrame, pd.DataFrame]:
    import requests  # import local : inutile en mode synthétique

    raw_dir = DATA_DIR / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    cache = raw_dir / "online_retail_II.zip"
    if not cache.exists():
        log.info("Téléchargement UCI Online Retail II : %s", url)
        resp = requests.get(url, timeout=timeout)
        resp.raise_for_status()
        cache.write_bytes(resp.content)
    with zipfile.ZipFile(cache) as zf:
        xlsx_name = next(n for n in zf.namelist() if n.lower().endswith((".xlsx", ".xls")))
        log.info("Lecture de %s (peut prendre 1 à 3 minutes)…", xlsx_name)
        sheets = pd.read_excel(io.BytesIO(zf.read(xlsx_name)), sheet_name=None, engine="openpyxl")
    df = pd.concat(sheets.values(), ignore_index=True)
    df = df.rename(columns={"Customer ID": "customer_id", "Invoice": "invoice", "InvoiceDate": "invoice_date",
                            "Quantity": "quantity", "Price": "price", "Description": "description",
                            "Country": "country"})
    df = df.dropna(subset=["customer_id"])
    df["invoice"] = df["invoice"].astype(str)
    cancelled = df["invoice"].str.startswith("C")
    df = df[~cancelled & (df["quantity"] > 0) & (df["price"] > 0)].copy()
    df["categorie_produit"] = df["description"].map(_uci_category)
    df["ca"] = df["quantity"] * df["price"]
    df["client_id"] = "UCI-" + df["customer_id"].astype(int).astype(str)

    tx = (df.groupby(["invoice", "client_id", "categorie_produit"], as_index=False)
            .agg(date_commande=("invoice_date", "min"), quantite=("quantity", "sum"), chiffre_affaires=("ca", "sum")))
    rng = np.random.default_rng(seed)
    bornes = tx["categorie_produit"].map(UCI_MARGES)
    taux = np.array([rng.uniform(lo, hi) for lo, hi in bornes])
    tx["chiffre_affaires"] = tx["chiffre_affaires"].round(2)
    tx["cout_revient"] = (tx["chiffre_affaires"] * (1 - taux)).round(2)
    tx["marge_brute"] = (tx["chiffre_affaires"] - tx["cout_revient"]).round(2)
    tx["date_commande"] = pd.to_datetime(tx["date_commande"]).dt.date
    tx["commande_id"] = "INV-" + tx["invoice"]
    tx["statut_paiement"] = np.where(rng.random(len(tx)) < 0.03, "Impayé", "Payé")
    tx = tx.sort_values(["date_commande", "commande_id"]).reset_index(drop=True)
    tx["transaction_id"] = [f"TX-{i + 1:07d}" for i in range(len(tx))]

    # Dimension clients : attributs non présents dans le jeu public → simulés de façon déterministe
    fake = Faker("fr_FR")
    Faker.seed(seed)
    country = df.groupby("client_id")["country"].agg(lambda s: s.mode().iat[0])
    ca_client = tx.groupby("client_id")["chiffre_affaires"].sum()
    clients = pd.DataFrame({"client_id": ca_client.index})
    clients["type_client"] = np.where(ca_client.values >= ca_client.median(), "B2B", "B2C")
    clients["nom_entreprise"] = [fake.company() if t_ == "B2B" else f"{fake.first_name()} {fake.last_name()} (particulier)"
                                 for t_ in clients["type_client"]]
    clients["nom_entreprise"] = clients["nom_entreprise"] + " #" + clients["client_id"].str[4:]
    clients["secteur"] = np.where(clients["type_client"] == "B2B",
                                  rng.choice(SECTEURS_B2B, len(clients)), "Particulier")
    clients["pays"] = clients["client_id"].map(country).map(lambda c: UCI_PAYS.get(c, c))
    clients["ville"] = None
    clients["commercial_attitre"] = np.where(clients["type_client"] == "B2B",
                                             rng.choice(COMMERCIAUX_B2B, len(clients)), EQUIPE_B2C)
    clients["date_creation_compte"] = clients["client_id"].map(tx.groupby("client_id")["date_commande"].min())

    cols = ["transaction_id", "commande_id", "client_id", "date_commande", "categorie_produit", "quantite",
            "chiffre_affaires", "cout_revient", "marge_brute", "statut_paiement"]
    log.info("UCI : %s clients, %s lignes (factures annulées exclues : %s)", len(clients), len(tx), int(cancelled.sum()))
    return clients, tx[cols]


# --------------------------------------------------------------------------- #
def acquire() -> tuple[pd.DataFrame, pd.DataFrame, str]:
    source = os.getenv("DATA_SOURCE", "synthetic").lower()
    seed = int(os.getenv("SYNTH_SEED", "42"))
    if source == "uci":
        try:
            clients, tx = load_uci(
                os.getenv("UCI_URL", "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"),
                timeout=int(os.getenv("DOWNLOAD_TIMEOUT", "60")), seed=seed)
            return clients, tx, "uci_online_retail_ii"
        except Exception as exc:  # noqa: BLE001 - fallback garanti
            log.warning("Source UCI indisponible (%s) → bascule automatique sur le générateur synthétique.", exc)
    end = os.getenv("SYNTH_END_DATE", "2026-11-30")
    clients, tx = generate_synthetic(
        n_clients=int(os.getenv("SYNTH_N_CLIENTS", "500")),
        n_transactions=int(os.getenv("SYNTH_N_TRANSACTIONS", "15000")),
        end_date=date.fromisoformat(end), seed=seed)
    return clients, tx, "synthetic"


def main() -> None:
    engine = get_engine()
    log.info("Initialisation du schéma analytique (%s)", SQL_DIR / "init_schema.sql")
    run_sql_file(engine, SQL_DIR / "init_schema.sql")
    clients, tx, source = acquire()
    load_table(engine, clients, "dim_clients")
    load_table(engine, tx, "fact_transactions")
    pd.DataFrame([{"etape": "acquisition", "source_donnees": source, "nb_lignes": len(tx)}]).to_sql(
        "etl_run_log", engine, schema="analytics", if_exists="append", index=False)
    log.info("Étape 1 terminée (source = %s).", source)


if __name__ == "__main__":
    main()
