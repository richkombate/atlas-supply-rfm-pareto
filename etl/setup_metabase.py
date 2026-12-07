"""
Provisioning « as code » de Metabase via son API REST.

Au premier `docker compose up`, ce script :
  1. attend que Metabase soit prêt (/api/health) ;
  2. crée le compte administrateur (POST /api/setup) si l'instance est vierge ;
  3. déclare la base PostgreSQL « Atlas Supply DW » ;
  4. crée une collection, les questions SQL (lues dans sql/metabase_queries/) et
     le dashboard « Atlas Supply — Pilotage Valeur Client, Pareto 80/20 & Rétention »
     avec ses filtres Commercial / Segment ;
  5. le définit comme page d'accueil et (optionnellement) génère un lien public.

Idempotent : si le dashboard existe déjà, rien n'est recréé (MB_FORCE_RECREATE=true
pour archiver l'ancienne collection et tout reconstruire).
La configuration Metabase est persistée dans PostgreSQL (base `metabase_app`),
donc elle survit aux redémarrages ; ce script garantit qu'un `git clone` + `up`
reproduit exactement le même dashboard (la sérialisation native de Metabase est
réservée à l'édition Enterprise).

Usage :
    python setup_metabase.py            # provisioning
    python setup_metabase.py --dry-run  # affiche les payloads sans appeler Metabase
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import uuid

import requests
from sqlalchemy import text

from db import SEGMENT_COLORS, SEGMENTS_ORDRE, CardQuery, get_engine, load_all_queries

log = logging.getLogger("setup_metabase")

MB_URL = os.getenv("MB_URL", "http://metabase:3000").rstrip("/")
MB_PUBLIC_URL = os.getenv("MB_PUBLIC_URL", "http://localhost:3000").rstrip("/")
ADMIN_EMAIL = os.getenv("MB_ADMIN_EMAIL", "admin@atlas-supply.local")
ADMIN_PASSWORD = os.getenv("MB_ADMIN_PASSWORD", "AtlasSupply2026!")
SITE_NAME = "Atlas Supply BI"
DB_NAME = "Atlas Supply DW"
COLLECTION_NAME = "Atlas Supply — Pilotage"
DASHBOARD_NAME = "Atlas Supply — Pilotage Valeur Client, Pareto 80/20 & Rétention"
FORCE = os.getenv("MB_FORCE_RECREATE", "false").lower() == "true"
PUBLIC_LINK = os.getenv("MB_ENABLE_PUBLIC_LINK", "true").lower() == "true"

EUR = {"number_style": "currency", "currency": "EUR", "currency_style": "symbol", "decimals": 0}
PCT = {"suffix": " %", "decimals": 1}


def col(name: str) -> str:
    """Clé de `column_settings` pour une colonne de requête native."""
    return json.dumps(["name", name], ensure_ascii=False)


# --------------------------------------------------------------------------- #
# Définition des cartes : requête source + rendu Metabase
# --------------------------------------------------------------------------- #
def kpi(field: str, label: str, fmt: dict) -> dict:
    return dict(query="kpis_executifs", name=label, display="scalar",
                viz={"scalar.field": field, "column_settings": {col(field): fmt}})


CARDS: dict[str, dict] = {
    "kpi_ca": kpi("ca_total", "CA total", EUR),
    "kpi_marge": kpi("marge_brute_globale", "Marge brute globale", EUR),
    "kpi_top20": kpi("part_ca_top20_pct", "Part du CA générée par le Top 20 % des clients", PCT),
    "kpi_champions": kpi("nb_champions", "Nombre de clients Champions", {"decimals": 0}),
    "kpi_risque": kpi("ca_a_risque", "CA à risque (clients À risque, historique élevé)", EUR),
    "pareto_lorenz": dict(query="pareto_lorenz", viz={
        "graph.dimensions": ["pct_clients_cumule"],
        "graph.metrics": ["pct_ca_cumule", "pct_marge_cumulee", "repartition_egalitaire"],
        "graph.x_axis.scale": "linear",
        "graph.x_axis.title_text": "% cumulé des clients (triés par valeur décroissante)",
        "graph.y_axis.title_text": "% cumulé",
        "graph.y_axis.max": 100,
        "series_settings": {
            "pct_ca_cumule": {"title": "CA cumulé", "color": "#257de0"},
            "pct_marge_cumulee": {"title": "Marge cumulée", "color": "#f47230"},
            "repartition_egalitaire": {"title": "Répartition égalitaire", "color": "#c2c2c2", "line.style": "dashed"},
        },
    }),
    "top15_clients_rentables": dict(query="top15_clients_rentables", viz={
        "graph.dimensions": ["nom_entreprise"],
        "graph.metrics": ["chiffre_affaires", "marge_brute"],
        "series_settings": {"chiffre_affaires": {"title": "Chiffre d'affaires", "color": "#257de0"},
                            "marge_brute": {"title": "Marge brute", "color": "#f47230"}},
        "column_settings": {col("chiffre_affaires"): EUR, col("marge_brute"): EUR},
    }),
    "segments_repartition": dict(query="segments_repartition", viz={
        "graph.dimensions": ["indicateur", "segment_rfm"],
        "graph.metrics": ["part_pct"],
        "stackable.stack_type": "stacked",
        "graph.y_axis.max": 100,
        "graph.y_axis.title_text": "Part (%)",
        "series_settings": {seg: {"color": c} for seg, c in SEGMENT_COLORS.items()},
    }),
    "matrice_recence_frequence": dict(query="matrice_recence_frequence", viz={
        "graph.dimensions": ["score_r", "segment_dominant"],
        "graph.metrics": ["score_f"],
        "scatter.bubble": "nb_clients",
        "graph.x_axis.title_text": "Score Récence (5 = achat très récent)",
        "graph.y_axis.title_text": "Score Fréquence (5 = très fréquent)",
        "series_settings": {seg: {"color": c} for seg, c in SEGMENT_COLORS.items()},
    }),
    "segments_synthese": dict(query="segments_synthese", viz={
        "column_settings": {col("ca_total"): EUR, col("panier_moyen"): EUR},
    }),
    "churn_raisons": dict(query="churn_raisons", viz={
        "graph.dimensions": ["raison_principale_churn"],
        "graph.metrics": ["nb_clients"],
        "graph.show_values": True,
        "series_settings": {"nb_clients": {"title": "Clients en alerte", "color": "#257de0"}},
    }),
    "plan_action_commercial": dict(query="plan_action_commercial", viz={
        "table.pivot": False,
        "column_settings": {col("ca_historique"): EUR, col("ca_12_mois"): EUR, col("perte_ca_attendue"): EUR,
                            col("probabilite_churn"): {"suffix": " %"}},
        "table.column_formatting": [
            {"columns": ["probabilite_churn"], "type": "range", "colors": ["#ffffff", "#dc3c3d"],
             "min_type": "custom", "min_value": 0, "max_type": "custom", "max_value": 100,
             "operator": "=", "highlight_row": False, "id": 0},
            {"columns": ["ratio_retard"], "type": "single", "operator": ">", "value": 1.5,
             "color": "#f18a59", "highlight_row": False, "id": 1},
            {"columns": ["priorite"], "type": "single", "operator": "=", "value": "P1",
             "color": "#dc3c3d", "highlight_row": False, "id": 2},
        ],
    }),
}

# Grille Metabase : 24 colonnes. (carte, col, row, largeur, hauteur)
LAYOUT = [
    ("# 1 · KPIs exécutifs", 0, 0, 24, 1),
    ("kpi_ca", 0, 1, 5, 3), ("kpi_marge", 5, 1, 5, 3), ("kpi_top20", 10, 1, 5, 3),
    ("kpi_champions", 15, 1, 4, 3), ("kpi_risque", 19, 1, 5, 3),
    ("# 2 · Analyse Pareto 80/20", 0, 4, 24, 1),
    ("pareto_lorenz", 0, 5, 12, 8), ("top15_clients_rentables", 12, 5, 12, 8),
    ("# 3 · Segmentation RFM & santé du portefeuille", 0, 13, 24, 1),
    ("segments_repartition", 0, 14, 10, 8), ("matrice_recence_frequence", 10, 14, 14, 8),
    ("segments_synthese", 0, 22, 24, 5),
    ("# 4 · Radar anti-churn & plan d'action commercial", 0, 27, 24, 1),
    ("churn_raisons", 0, 28, 24, 6),
    ("plan_action_commercial", 0, 34, 24, 10),
]
FILTERED_CARDS = {"churn_raisons", "plan_action_commercial"}


# --------------------------------------------------------------------------- #
# Client API minimal
# --------------------------------------------------------------------------- #
class Metabase:
    def __init__(self, url: str):
        self.url = url
        self.s = requests.Session()

    def call(self, method: str, path: str, **kw):
        r = self.s.request(method, f"{self.url}{path}", timeout=120, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} → {r.status_code} : {r.text[:500]}")
        return r.json() if r.content and "json" in r.headers.get("content-type", "") else r.text

    def wait_ready(self, timeout: int = 900) -> None:
        start = time.time()
        while time.time() - start < timeout:
            try:
                r = self.s.get(f"{self.url}/api/health", timeout=5)
                if r.ok and r.json().get("status") == "ok":
                    return
            except requests.RequestException:
                pass
            log.info("Metabase démarre… (%ss)", int(time.time() - start))
            time.sleep(5)
        raise TimeoutError("Metabase n'a pas démarré à temps.")

    def login(self) -> None:
        sid = self.call("POST", "/api/session", json={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD})["id"]
        self.s.headers["X-Metabase-Session"] = sid

    @staticmethod
    def as_list(payload):
        return payload.get("data", payload) if isinstance(payload, dict) else payload


def initial_setup(mb: Metabase) -> None:
    props = mb.call("GET", "/api/session/properties")
    if props.get("has-user-setup"):
        log.info("Instance déjà initialisée : connexion avec le compte admin.")
        return
    log.info("Création du compte administrateur %s", ADMIN_EMAIL)
    mb.call("POST", "/api/setup", json={
        "token": props["setup-token"],
        "user": {"first_name": "Admin", "last_name": "Atlas", "email": ADMIN_EMAIL,
                 "password": ADMIN_PASSWORD, "site_name": SITE_NAME},
        "prefs": {"site_name": SITE_NAME, "site_locale": "fr", "allow_tracking": False},
    })


def ensure_database(mb: Metabase) -> int:
    for db in mb.as_list(mb.call("GET", "/api/database")):
        if db["name"] == DB_NAME:
            return db["id"]
    log.info("Déclaration de la base PostgreSQL « %s »", DB_NAME)
    db = mb.call("POST", "/api/database", json={
        "engine": "postgres", "name": DB_NAME, "is_full_sync": True,
        "details": {"host": os.getenv("POSTGRES_HOST", "postgres"), "port": int(os.getenv("POSTGRES_INNER_PORT", "5432")),
                    "dbname": os.getenv("POSTGRES_DB", "atlas_dw"), "user": os.getenv("POSTGRES_USER", "atlas"),
                    "password": os.getenv("POSTGRES_PASSWORD", "atlas_secret"), "ssl": False,
                    "schema-filters-type": "inclusion", "schema-filters-patterns": "analytics"},
    })
    try:
        mb.call("POST", f"/api/database/{db['id']}/sync_schema")
    except RuntimeError as exc:
        log.warning("Synchronisation du schéma non déclenchée : %s", exc)
    return db["id"]


def find_existing_dashboard(mb: Metabase) -> tuple[int | None, int | None]:
    for c in mb.as_list(mb.call("GET", "/api/collection")):
        if c.get("name") == COLLECTION_NAME and not c.get("archived"):
            items = mb.as_list(mb.call("GET", f"/api/collection/{c['id']}/items", params={"models": "dashboard"}))
            dash = next((i["id"] for i in items if i.get("name") == DASHBOARD_NAME), None)
            return c["id"], dash
    return None, None


# --------------------------------------------------------------------------- #
# Construction des payloads
# --------------------------------------------------------------------------- #
def native_query(db_id: int, q: CardQuery) -> dict:
    tags = {t: {"id": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"atlas-{q.slug}-{t}")), "name": t,
                "display-name": t.capitalize(), "type": "text", "required": False}
            for t in q.template_tags}
    return {"type": "native", "database": db_id, "native": {"query": q.sql, "template-tags": tags}}


def card_payload(key: str, db_id: int, queries: dict[str, CardQuery], collection_id: int | None) -> dict:
    spec = CARDS[key]
    q = queries[spec["query"]]
    return {
        "name": spec.get("name", q.title),
        "description": q.description or None,
        "display": spec.get("display", q.display),
        "dataset_query": native_query(db_id, q),
        "visualization_settings": spec["viz"],
        "collection_id": collection_id,
    }


def filter_values() -> tuple[list[str], list[str]]:
    try:
        with get_engine(retries=5).connect() as conn:
            commerciaux = [r[0] for r in conn.execute(text(
                "SELECT DISTINCT commercial_attitre FROM analytics.mart_rfm_pareto ORDER BY 1"))]
            presents = {r[0] for r in conn.execute(text("SELECT DISTINCT segment_rfm FROM analytics.mart_rfm_pareto"))}
        return commerciaux, [s for s in SEGMENTS_ORDRE if s in presents]
    except Exception as exc:  # noqa: BLE001
        log.warning("Valeurs de filtres non lues (%s) : listes vides.", exc)
        return [], SEGMENTS_ORDRE


def dashboard_parameters(commerciaux: list[str], segments: list[str]) -> list[dict]:
    def param(pid, name, slug, values):
        p = {"id": pid, "name": name, "slug": slug, "type": "string/=", "sectionId": "string"}
        if values:
            p.update({"values_query_type": "list", "values_source_type": "static-list",
                      "values_source_config": {"values": values}})
        return p
    return [param("f_commercial", "Commercial", "commercial", commerciaux),
            param("f_segment", "Segment", "segment", segments)]


def dashcards(card_ids: dict[str, int]) -> list[dict]:
    out = []
    for i, (key, x, y, w, h) in enumerate(LAYOUT, start=1):
        dc = {"id": -i, "row": y, "col": x, "size_x": w, "size_y": h, "parameter_mappings": []}
        if key.startswith("#"):
            dc.update({"card_id": None, "visualization_settings": {
                "virtual_card": {"name": None, "display": "text", "visualization_settings": {},
                                 "dataset_query": {}, "archived": False},
                "text": key.replace("# ", "## "), "text.align_vertical": "middle"}})
        else:
            dc.update({"card_id": card_ids[key], "visualization_settings": {}})
            if key in FILTERED_CARDS:
                dc["parameter_mappings"] = [
                    {"parameter_id": "f_commercial", "card_id": card_ids[key],
                     "target": ["variable", ["template-tag", "commercial"]]},
                    {"parameter_id": "f_segment", "card_id": card_ids[key],
                     "target": ["variable", ["template-tag", "segment"]]},
                ]
        out.append(dc)
    return out


# --------------------------------------------------------------------------- #
def provision(dry_run: bool = False) -> None:
    queries = load_all_queries()
    missing = {spec["query"] for spec in CARDS.values()} - set(queries)
    if missing:
        raise SystemExit(f"Requêtes introuvables dans sql/metabase_queries : {missing}")

    if dry_run:
        for key in CARDS:
            print(json.dumps(card_payload(key, 1, queries, None), ensure_ascii=False, indent=2)[:1500])
        print(json.dumps(dashcards({k: 100 + i for i, k in enumerate(CARDS)}), ensure_ascii=False, indent=2)[:2500])
        return

    mb = Metabase(MB_URL)
    mb.wait_ready()
    initial_setup(mb)
    mb.login()
    db_id = ensure_database(mb)

    coll_id, dash_id = find_existing_dashboard(mb)
    if dash_id and not FORCE:
        log.info("Dashboard déjà provisionné : %s/dashboard/%s (MB_FORCE_RECREATE=true pour reconstruire)",
                 MB_PUBLIC_URL, dash_id)
        return
    if coll_id and FORCE:
        log.info("Archivage de l'ancienne collection %s", coll_id)
        mb.call("PUT", f"/api/collection/{coll_id}", json={"archived": True})
        coll_id = None
    if coll_id is None:
        coll_id = mb.call("POST", "/api/collection", json={
            "name": COLLECTION_NAME, "description": "Questions & dashboard générés par setup_metabase.py",
            "color": "#257de0"})["id"]

    card_ids = {}
    for key in CARDS:
        card_ids[key] = mb.call("POST", "/api/card", json=card_payload(key, db_id, queries, coll_id))["id"]
        log.info("Question créée : %-28s → id %s", key, card_ids[key])

    commerciaux, segments = filter_values()
    dash = mb.call("POST", "/api/dashboard", json={
        "name": DASHBOARD_NAME, "collection_id": coll_id,
        "description": "Pareto 80/20, segmentation RFM et radar anti-churn — Atlas Supply.",
        "parameters": dashboard_parameters(commerciaux, segments)})
    mb.call("PUT", f"/api/dashboard/{dash['id']}", json={
        "dashcards": dashcards(card_ids),
        "parameters": dashboard_parameters(commerciaux, segments)})
    log.info("Dashboard créé : %s/dashboard/%s", MB_PUBLIC_URL, dash["id"])

    # Page d'accueil + lien public (facultatifs : ne bloquent jamais le provisioning)
    for setting, value in (("custom-homepage", True), ("custom-homepage-dashboard", dash["id"])):
        try:
            mb.call("PUT", f"/api/setting/{setting}", json={"value": value})
        except RuntimeError as exc:
            log.warning("Réglage %s ignoré : %s", setting, exc)
    if PUBLIC_LINK:
        try:
            mb.call("PUT", "/api/setting/enable-public-sharing", json={"value": True})
            pub = mb.call("POST", f"/api/dashboard/{dash['id']}/public_link")
            log.info("Lien public (lecture seule) : %s/public/dashboard/%s", MB_PUBLIC_URL, pub["uuid"])
        except RuntimeError as exc:
            log.warning("Lien public non créé : %s", exc)
    log.info("Connexion : %s  |  %s / %s", MB_PUBLIC_URL, ADMIN_EMAIL, ADMIN_PASSWORD)


def main() -> None:
    parser = argparse.ArgumentParser(description="Provisioning du dashboard Metabase Atlas Supply")
    parser.add_argument("--dry-run", action="store_true", help="Affiche les payloads sans appeler Metabase")
    args = parser.parse_args()
    try:
        provision(dry_run=args.dry_run)
    except Exception as exc:  # noqa: BLE001
        log.error("Échec du provisioning Metabase : %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
