"""
Utilitaires partagés : connexion PostgreSQL, exécution de scripts SQL,
lecture des requêtes Metabase annotées (@card / @title / @display).

Les fichiers de `sql/metabase_queries/` sont la SOURCE UNIQUE des graphiques :
ils sont lus à la fois par `setup_metabase.py` (création des questions Metabase)
et par `export_static_report.py` (rapport GitHub Pages). Les deux rendus
affichent donc exactement les mêmes chiffres.
"""
from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format=LOG_FORMAT)

BASE_DIR = Path(__file__).resolve().parent
SQL_DIR = Path(os.getenv("SQL_DIR", BASE_DIR.parent / "sql"))
DOCS_DIR = Path(os.getenv("DOCS_DIR", BASE_DIR.parent / "docs"))
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR.parent / "data"))
SCHEMA = "analytics"

# Couleurs des segments : une couleur par segment, fixe, identique dans Metabase
# et dans le rapport statique (palette catégorielle validée daltonisme, ordre imposé).
SEGMENT_COLORS = {
    "Champions": "#257de0",
    "Clients Fidèles": "#f47230",
    "Nouveaux": "#00b894",
    "À fort potentiel": "#f2a600",
    "À risque de départ": "#ee7fac",
    "En hibernation": "#008a17",
    "Perdus": "#6a4ce2",
}
SEGMENTS_ORDRE = list(SEGMENT_COLORS)


def database_url() -> str:
    """Construit l'URL SQLAlchemy depuis les variables d'environnement."""
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    user = os.getenv("POSTGRES_USER", "atlas")
    password = os.getenv("POSTGRES_PASSWORD", "atlas_secret")
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "atlas_dw")
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"


def get_engine(retries: int = 30, delay: float = 2.0) -> Engine:
    """Retourne un moteur SQLAlchemy après avoir attendu que PostgreSQL réponde."""
    log = logging.getLogger("db")
    engine = create_engine(database_url(), pool_pre_ping=True, future=True)
    for attempt in range(1, retries + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return engine
        except Exception as exc:  # noqa: BLE001 - on réessaie quelle que soit l'erreur
            log.warning("PostgreSQL indisponible (tentative %s/%s) : %s", attempt, retries, exc)
            time.sleep(delay)
    raise RuntimeError("Impossible de se connecter à PostgreSQL.")


def run_sql_file(engine: Engine, path: Path) -> None:
    """Exécute un script SQL multi-instructions (psycopg2 accepte plusieurs ordres)."""
    sql = Path(path).read_text(encoding="utf-8")
    raw = engine.raw_connection()
    try:
        with raw.cursor() as cur:
            cur.execute(sql)
        raw.commit()
    finally:
        raw.close()


def load_table(engine: Engine, df: pd.DataFrame, table: str) -> int:
    """Vide puis recharge une table du schéma analytics (types définis dans init_schema.sql)."""
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {SCHEMA}.{table} CASCADE"))
    df.to_sql(table, engine, schema=SCHEMA, if_exists="append", index=False,
              method="multi", chunksize=1000)
    logging.getLogger("db").info("Table %s.%s chargée : %s lignes", SCHEMA, table, len(df))
    return len(df)


# --------------------------------------------------------------------------- #
# Lecture des requêtes annotées de sql/metabase_queries
# --------------------------------------------------------------------------- #
@dataclass
class CardQuery:
    slug: str
    title: str
    display: str
    sql: str
    source_file: str
    description: str = ""
    template_tags: list[str] = field(default_factory=list)


_BLOCK_SPLIT = re.compile(r"^--\s*@card:\s*", re.MULTILINE)
_META = re.compile(r"^--\s*@(\w+):\s*(.+?)\s*$", re.MULTILINE)
_TAG = re.compile(r"\{\{\s*(\w+)\s*\}\}")
_OPTIONAL = re.compile(r"\[\[.*?\]\]", re.DOTALL)


def parse_query_file(path: Path) -> list[CardQuery]:
    """Découpe un fichier SQL en blocs `-- @card: slug` + métadonnées."""
    content = Path(path).read_text(encoding="utf-8")
    cards: list[CardQuery] = []
    for chunk in _BLOCK_SPLIT.split(content)[1:]:
        slug, _, rest = chunk.partition("\n")
        meta = dict(_META.findall(rest))
        body_lines = [ln for ln in rest.splitlines() if not ln.strip().startswith("-- @")]
        sql = "\n".join(body_lines).strip()
        # On retire les éventuels séparateurs de fin de bloc
        sql = re.sub(r"(\n--\s*=+\s*)+$", "", sql).strip().rstrip(";").strip()
        cards.append(CardQuery(
            slug=slug.strip(),
            title=meta.get("title", slug.strip()),
            display=meta.get("display", "table"),
            description=meta.get("description", ""),
            sql=sql,
            source_file=Path(path).name,
            template_tags=sorted(set(_TAG.findall(sql))),
        ))
    return cards


def load_all_queries() -> dict[str, CardQuery]:
    queries: dict[str, CardQuery] = {}
    for path in sorted((SQL_DIR / "metabase_queries").glob("*.sql")):
        for card in parse_query_file(path):
            queries[card.slug] = card
    return queries


def strip_metabase_syntax(sql: str) -> str:
    """Supprime les clauses optionnelles Metabase [[ ... {{tag}} ... ]] (= filtre non renseigné)."""
    return _OPTIONAL.sub("", sql)


def run_card(engine: Engine, card: CardQuery) -> pd.DataFrame:
    """Exécute une requête de dashboard (filtres optionnels désactivés) ; NUMERIC → float."""
    with engine.connect() as conn:
        df = pd.read_sql(text(strip_metabase_syntax(card.sql)), conn)
    for c in df.columns:
        first = df[c].dropna().head(1)
        if not first.empty and isinstance(first.iloc[0], Decimal):
            df[c] = df[c].astype(float)
    return df
