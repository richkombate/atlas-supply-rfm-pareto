"""
Étape 3 du pipeline — Rapport interactif autonome pour GitHub Pages (docs/index.html).

Le rapport exécute EXACTEMENT les requêtes de `sql/metabase_queries/` (les mêmes que
les questions Metabase, filtres optionnels désactivés) et les met en forme avec
Plotly. Résultat : un fichier HTML unique, sans serveur, consultable par n'importe
quel visiteur via GitHub Pages, avec filtres Commercial / Segment / Priorité.
"""
from __future__ import annotations

import html
import json
import logging
import os
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
from plotly.offline import get_plotlyjs_version
from sqlalchemy import text

from db import DOCS_DIR, SEGMENT_COLORS, SEGMENTS_ORDRE, get_engine, load_all_queries, run_card

log = logging.getLogger("export_static_report")

TITLE = "Atlas Supply — Pilotage Valeur Client, Pareto 80/20 & Rétention"
REPO_URL = os.getenv("GITHUB_REPO_URL", "").strip()

INK, INK_2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
BLUE, ORANGE = "#257de0", "#f47230"
FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif'


# --------------------------------------------------------------------------- #
# Formatage (français)
# --------------------------------------------------------------------------- #
def fr_number(x: float, decimals: int = 0) -> str:
    s = f"{x:,.{decimals}f}".replace(",", " ").replace(".", ",")
    return s.replace(" ", " ")


def fr_eur_compact(x: float) -> str:
    if abs(x) >= 1e6:
        return f"{fr_number(x / 1e6, 2)} M€"
    if abs(x) >= 1e3:
        return f"{fr_number(x / 1e3, 0)} k€"
    return f"{fr_number(x)} €"


def base_layout(**kw) -> dict:
    layout = dict(
        font=dict(family=FONT, size=12, color=INK_2),
        paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
        margin=dict(l=56, r=16, t=16, b=48),
        hoverlabel=dict(bgcolor="#ffffff", bordercolor=AXIS, font=dict(family=FONT, color=INK, size=12)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, font=dict(color=INK_2)),
        xaxis=dict(gridcolor=GRID, linecolor=AXIS, zeroline=False, tickfont=dict(color=INK_2)),
        yaxis=dict(gridcolor=GRID, linecolor=AXIS, zeroline=False, tickfont=dict(color=INK_2)),
    )
    for k, v in kw.items():
        if isinstance(v, dict) and isinstance(layout.get(k), dict):
            layout[k] = {**layout[k], **v}
        else:
            layout[k] = v
    return layout


# --------------------------------------------------------------------------- #
# Graphiques (un par question Metabase)
# --------------------------------------------------------------------------- #
def fig_lorenz(df: pd.DataFrame, part_top20: float) -> go.Figure:
    fig = go.Figure()
    fig.add_scatter(x=df["pct_clients_cumule"], y=df["repartition_egalitaire"], name="Répartition égalitaire",
                    mode="lines", line=dict(color=AXIS, width=2, dash="dash"), hoverinfo="skip")
    fig.add_scatter(x=df["pct_clients_cumule"], y=df["pct_marge_cumulee"], name="Marge cumulée",
                    mode="lines", line=dict(color=ORANGE, width=2),
                    hovertemplate="Marge cumulée : %{y:.1f} %<extra></extra>")
    fig.add_scatter(x=df["pct_clients_cumule"], y=df["pct_ca_cumule"], name="CA cumulé",
                    mode="lines", line=dict(color=BLUE, width=2),
                    hovertemplate="CA cumulé : %{y:.1f} %<extra></extra>")
    fig.add_vline(x=20, line=dict(color=INK_2, width=1, dash="dot"))
    fig.add_scatter(x=[20], y=[part_top20], mode="markers", showlegend=False, hoverinfo="skip",
                    marker=dict(size=10, color=BLUE, line=dict(color="#ffffff", width=2)))
    fig.add_annotation(x=20, y=part_top20, text=f"<b>Top 20 % → {fr_number(part_top20, 1)} % du CA</b>",
                       showarrow=False, xanchor="left", yanchor="top", xshift=8, yshift=-6,
                       font=dict(color=INK, size=12))
    fig.update_layout(**base_layout(
        hovermode="x unified",
        xaxis=dict(title="% cumulé des clients (triés par valeur décroissante)", range=[0, 100], ticksuffix=" %",
                   hoverformat=".1f"),
        yaxis=dict(title="% cumulé", range=[0, 102], ticksuffix=" %")))
    return fig


def fig_top15(df: pd.DataFrame) -> go.Figure:
    d = df.iloc[::-1]  # le plus rentable en haut
    custom = d[["taux_marge_pct", "segment_rfm"]].values
    fig = go.Figure()
    fig.add_bar(y=d["nom_entreprise"], x=d["chiffre_affaires"], name="Chiffre d'affaires", orientation="h",
                marker=dict(color=BLUE, line=dict(color="#ffffff", width=1)), customdata=custom,
                hovertemplate="<b>%{y}</b><br>CA : %{x:,.0f} €<br>Segment : %{customdata[1]}<extra></extra>")
    fig.add_bar(y=d["nom_entreprise"], x=d["marge_brute"], name="Marge brute", orientation="h",
                marker=dict(color=ORANGE, line=dict(color="#ffffff", width=1)), customdata=custom,
                hovertemplate="<b>%{y}</b><br>Marge : %{x:,.0f} € (%{customdata[0]:.1f} %)<extra></extra>")
    fig.update_layout(**base_layout(barmode="group", bargap=0.25, bargroupgap=0.08,
                                    margin=dict(l=170, r=16, t=16, b=40),
                                    separators=", ",
                                    xaxis=dict(title="€", tickformat=",.0f"),
                                    yaxis=dict(gridcolor="rgba(0,0,0,0)", tickfont=dict(color=INK))))
    return fig


def fig_segments_stack(df: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    for seg in SEGMENTS_ORDRE:
        d = df[df["segment_rfm"] == seg]
        if d.empty:
            continue
        fig.add_bar(x=d["indicateur"], y=d["part_pct"], name=seg,
                    marker=dict(color=SEGMENT_COLORS[seg], line=dict(color="#ffffff", width=2)),
                    text=[f"{v:.0f} %" if v >= 4 else "" for v in d["part_pct"]], textposition="inside",
                    insidetextanchor="middle",
                    textfont=dict(color="#0b0b0b" if seg == "À fort potentiel" else "#ffffff", size=11),
                    hovertemplate=f"<b>{seg}</b><br>%{{x}} : %{{y:.1f}} %<extra></extra>")
    fig.update_layout(**base_layout(barmode="stack", bargap=0.35, separators=", ",
                                    legend=dict(orientation="v", y=0.5, yanchor="middle", x=1.02),
                                    margin=dict(l=48, r=8, t=16, b=40),
                                    yaxis=dict(range=[0, 100], ticksuffix=" %", title="Part")))
    return fig


def fig_matrice(df: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    sizeref = 2.0 * df["nb_clients"].max() / (56 ** 2)
    for seg in SEGMENTS_ORDRE:
        d = df[df["segment_dominant"] == seg]
        if d.empty:
            continue
        fig.add_scatter(
            x=d["score_r"], y=d["score_f"], mode="markers+text", name=seg,
            marker=dict(size=d["nb_clients"], sizemode="area", sizeref=sizeref, sizemin=20,
                        color=SEGMENT_COLORS[seg], line=dict(color="#ffffff", width=2)),
            text=d["nb_clients"].astype(int).astype(str), textposition="middle center",
            textfont=dict(color="#0b0b0b" if seg == "À fort potentiel" else "#ffffff", size=11),
            customdata=d[["pct_segment_dominant", "ca_total"]].values,
            hovertemplate=(f"<b>{seg}</b> (segment dominant : %{{customdata[0]:.0f}} %)<br>"
                           "R = %{x} · F = %{y}<br>%{text} clients · CA %{customdata[1]:,.0f} €<extra></extra>"))
    fig.update_layout(**base_layout(
        separators=", ", legend=dict(orientation="v", y=0.5, yanchor="middle", x=1.02, itemsizing="constant"),
        margin=dict(l=56, r=8, t=16, b=48),
        xaxis=dict(title="Score Récence (5 = achat très récent)", range=[0.4, 5.6], dtick=1, gridcolor=GRID),
        yaxis=dict(title="Score Fréquence (5 = très fréquent)", range=[0.4, 5.6], dtick=1)))
    return fig


# --------------------------------------------------------------------------- #
# Rendu HTML
# --------------------------------------------------------------------------- #
def fig_json(fig: go.Figure) -> str:
    return pio.to_json(fig, validate=False, pretty=False).replace("</", "<\\/")


def kpi_tile(label: str, value: str, note: str) -> str:
    return (f'<div class="kpi"><div class="kpi-label">{html.escape(label)}</div>'
            f'<div class="kpi-value">{html.escape(value)}</div>'
            f'<div class="kpi-note">{html.escape(note)}</div></div>')


def synthese_table(df: pd.DataFrame) -> str:
    head = ("<tr><th>Segment</th><th class=num>Clients</th><th class=num>% clients</th><th class=num>CA total</th>"
            "<th class=num>% CA</th><th class=num>Taux de marge</th><th class=num>Panier moyen</th>"
            "<th class=num>Récence moy.</th><th class=num>Commandes / 12 mois</th><th class=num>Proba churn moy.</th></tr>")
    rows = []
    for _, r in df.iterrows():
        dot = f'<span class="dot" style="background:{SEGMENT_COLORS.get(r.segment_rfm, AXIS)}"></span>'
        rows.append(
            f"<tr><td>{dot}{html.escape(r.segment_rfm)}</td><td class=num>{int(r.nb_clients)}</td>"
            f"<td class=num>{fr_number(r.pct_clients, 1)} %</td><td class=num>{fr_eur_compact(r.ca_total)}</td>"
            f"<td class=num>{fr_number(r.pct_ca, 1)} %</td><td class=num>{fr_number(r.taux_marge_pct, 1)} %</td>"
            f"<td class=num>{fr_number(r.panier_moyen)} €</td><td class=num>{fr_number(r.recence_moyenne_jours)} j</td>"
            f"<td class=num>{fr_number(r.frequence_12m_moyenne, 1)}</td>"
            f"<td class=num>{fr_number(r.proba_churn_moyenne_pct, 1)} %</td></tr>")
    return f'<div class="table-wrap"><table class="data">{head}{"".join(rows)}</table></div>'


def build_html(data: dict) -> str:
    k = data["kpis"].iloc[0]
    meta = data["meta"]
    plan = data["plan"].copy()
    plan_records = json.loads(plan.to_json(orient="records", force_ascii=False))
    commerciaux = sorted(plan["commercial"].unique())
    segments = [s for s in SEGMENTS_ORDRE if s in set(plan["segment"])]

    kpis = "".join([
        kpi_tile("CA total", fr_eur_compact(k.ca_total), f"{int(k.nb_clients)} clients · {meta['periode']}"),
        kpi_tile("Marge brute globale", fr_eur_compact(k.marge_brute_globale), f"Taux de marge {fr_number(k.taux_marge_pct, 1)} %"),
        kpi_tile("Part du CA du Top 20 % clients", f"{fr_number(k.part_ca_top20_pct, 1)} %",
                 f"et {fr_number(k.part_marge_top20_pct, 1)} % de la marge"),
        kpi_tile("Clients Champions", fr_number(k.nb_champions), "R ≥ 4, F ≥ 4, M ≥ 4"),
        kpi_tile("CA à risque", fr_eur_compact(k.ca_a_risque),
                 f"CA 12 mois de {int(k.nb_clients_a_risque)} clients « À risque » à forte valeur"),
    ])
    opts = lambda vals: "".join(f'<option value="{html.escape(v)}">{html.escape(v)}</option>' for v in vals)  # noqa: E731
    repo = f' · <a href="{html.escape(REPO_URL)}">Code source sur GitHub</a>' if REPO_URL else ""
    auc = meta.get("auc_validation")
    auc_txt = f"AUC validation temporelle {fr_number(auc, 2)}" if auc is not None else "modèle de churn"

    figs = {name: fig_json(f) for name, f in data["figs"].items()}
    plotly_url = f"https://cdn.jsdelivr.net/npm/plotly.js-dist-min@{get_plotlyjs_version()}/plotly.min.js"
    seg_colors = json.dumps(SEGMENT_COLORS, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(TITLE)}</title>
<meta name="description" content="Rapport interactif : analyse Pareto 80/20, segmentation RFM et détection du churn — Atlas Supply.">
<script src="{plotly_url}"></script>
<style>
  :root {{
    color-scheme: light;
    --surface: #ffffff; --plane: #f6f7f9; --ink: {INK}; --ink-2: {INK_2}; --grid: {GRID}; --axis: {AXIS};
    --border: rgba(11,11,11,0.10); --accent: {BLUE};
    --critical: #dc3c3d; --serious: #f18a59; --warning: #fbb315; --good: #0aac23;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: {FONT}; color: var(--ink); background: var(--plane); line-height: 1.45; }}
  header {{ background: #10233f; color: #fff; padding: 28px 32px 22px; }}
  header .eyebrow {{ font-size: 12px; letter-spacing: .08em; text-transform: uppercase; color: #9dc8f7; }}
  header h1 {{ margin: 6px 0 6px; font-size: 24px; font-weight: 650; }}
  header p {{ margin: 0; color: #cfd8e3; font-size: 13px; }}
  header a {{ color: #9dc8f7; }}
  nav {{ position: sticky; top: 0; z-index: 10; background: #ffffffee; backdrop-filter: blur(6px);
        border-bottom: 1px solid var(--border); padding: 10px 32px; display: flex; gap: 20px; flex-wrap: wrap; font-size: 13px; }}
  nav a {{ color: var(--ink-2); text-decoration: none; }} nav a:hover {{ color: var(--accent); }}
  main {{ max-width: 1320px; margin: 0 auto; padding: 24px 32px 48px; }}
  section {{ margin-bottom: 32px; }}
  h2 {{ font-size: 17px; margin: 0 0 4px; }}
  .lead {{ margin: 0 0 14px; color: var(--ink-2); font-size: 13px; max-width: 900px; }}
  .grid {{ display: grid; gap: 16px; }}
  .g-kpi {{ grid-template-columns: repeat(5, minmax(0, 1fr)); }}
  .g-2 {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .g-5-7 {{ grid-template-columns: 5fr 7fr; }}
  .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 16px 16px 8px; min-width: 0; }}
  .card h3 {{ font-size: 14px; margin: 0 0 2px; color: var(--ink); }}
  .card .sub {{ font-size: 12px; color: var(--ink-2); margin: 0 0 8px; }}
  .kpi {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; }}
  .kpi-label {{ font-size: 12px; color: var(--ink-2); }}
  .kpi-value {{ font-size: 28px; font-weight: 650; margin: 4px 0 2px; letter-spacing: -.01em; }}
  .kpi-note {{ font-size: 12px; color: var(--ink-2); }}
  .chart {{ width: 100%; height: 380px; }}
  .chart.tall {{ height: 440px; }} .chart.short {{ height: 300px; }}
  .filters {{ display: flex; flex-wrap: wrap; gap: 12px; align-items: end; margin-bottom: 14px; }}
  .filters label {{ display: flex; flex-direction: column; font-size: 12px; color: var(--ink-2); gap: 4px; }}
  .filters select, .filters input {{ font: inherit; font-size: 13px; padding: 6px 8px; border: 1px solid var(--axis);
        border-radius: 6px; background: #fff; color: var(--ink); min-width: 180px; }}
  .filters button {{ font: inherit; font-size: 13px; padding: 7px 12px; border-radius: 6px; border: 1px solid var(--axis);
        background: #fff; cursor: pointer; }}
  .summary {{ font-size: 13px; color: var(--ink-2); margin-left: auto; }}
  .summary b {{ color: var(--ink); }}
  .table-wrap {{ overflow: auto; max-height: 560px; }}
  table.data {{ border-collapse: collapse; width: 100%; font-size: 12.5px; }}
  table.data th {{ position: sticky; top: 0; background: #fff; text-align: left; font-weight: 600; color: var(--ink-2);
        border-bottom: 1px solid var(--axis); padding: 8px 8px; white-space: nowrap; cursor: default; }}
  table.data th[data-k] {{ cursor: pointer; }} table.data th[data-k]:hover {{ color: var(--accent); }}
  table.data td {{ border-bottom: 1px solid var(--grid); padding: 7px 8px; vertical-align: top; white-space: nowrap; }}
  table.data td.wrap {{ white-space: normal; min-width: 190px; }}
  table.data tr:hover td {{ background: #f6f9fe; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; vertical-align: 0; }}
  .badge {{ display: inline-flex; align-items: center; gap: 4px; font-size: 11.5px; font-weight: 600; padding: 2px 7px;
        border-radius: 10px; white-space: nowrap; border: 1px solid currentColor; }}
  .b-crit {{ color: #b3261e; background: #fdecec; }} .b-high {{ color: #a4501d; background: #fdf0e8; }}
  .b-mod {{ color: #7a5a00; background: #fff6dc; }}
  .p1 {{ color: #b3261e; }} .p2 {{ color: #a4501d; }} .p3 {{ color: var(--ink-2); }}
  .late {{ color: #b3261e; font-weight: 600; }}
  .prob {{ display: flex; align-items: center; gap: 6px; justify-content: flex-end; }}
  .prob .bar {{ width: 52px; height: 6px; background: var(--grid); border-radius: 3px; overflow: hidden; }}
  .prob .bar i {{ display: block; height: 100%; background: var(--critical); border-radius: 3px; }}
  footer {{ max-width: 1320px; margin: 0 auto; padding: 0 32px 40px; font-size: 12px; color: var(--ink-2); }}
  footer h4 {{ color: var(--ink); font-size: 13px; margin: 0 0 6px; }}
  footer ul {{ margin: 0; padding-left: 18px; }}
  @media (max-width: 1100px) {{ .g-kpi {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      .g-2, .g-5-7 {{ grid-template-columns: 1fr; }} }}
  @media (max-width: 640px) {{ main, header, nav, footer {{ padding-left: 16px; padding-right: 16px; }}
      .g-kpi {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
<header>
  <div class="eyebrow">Tableau de bord directionnel · rapport statique</div>
  <h1>{html.escape(TITLE)}</h1>
  <p>Données au {meta['date_reference']} · source : {html.escape(meta['source'])} · {fr_number(meta['nb_transactions'])} lignes de transaction ·
     {auc_txt} · généré le {meta['generated']}{repo}</p>
</header>
<nav>
  <a href="#kpis">1 · KPIs exécutifs</a><a href="#pareto">2 · Pareto 80/20</a>
  <a href="#rfm">3 · Segmentation RFM</a><a href="#churn">4 · Radar anti-churn & plan d'action</a>
</nav>
<main>
  <section id="kpis">
    <h2>1 · KPIs exécutifs</h2>
    <p class="lead">Vue consolidée sur l'ensemble de la période observée.</p>
    <div class="grid g-kpi">{kpis}</div>
  </section>

  <section id="pareto">
    <h2>2 · Analyse Pareto (80/20)</h2>
    <p class="lead">Les {fr_number(k.part_ca_top20_pct, 1)} % du chiffre d'affaires sont réalisés par 20 % des clients.
       Plus la courbe s'éloigne de la diagonale, plus la valeur est concentrée — et plus la perte d'un grand compte coûte cher.</p>
    <div class="grid g-2">
      <div class="card"><h3>Courbe de Lorenz — % cumulé des clients vs % cumulé du CA et de la marge</h3>
        <p class="sub">Clients triés du plus contributeur au moins contributeur.</p><div id="fig-lorenz" class="chart tall"></div></div>
      <div class="card"><h3>Top 15 des clients les plus rentables — CA vs marge brute</h3>
        <p class="sub">Classement par marge brute cumulée.</p><div id="fig-top15" class="chart tall"></div></div>
    </div>
  </section>

  <section id="rfm">
    <h2>3 · Segmentation RFM & santé du portefeuille</h2>
    <p class="lead">Scores quintiles 1-5 sur la Récence (jours depuis la dernière commande), la Fréquence (commandes sur 12 mois)
       et le Montant (CA cumulé), traduits en 7 segments métier.</p>
    <div class="grid g-5-7">
      <div class="card"><h3>Poids des segments — % des clients vs % du CA</h3>
        <p class="sub">Un petit segment en nombre peut porter l'essentiel du chiffre d'affaires.</p><div id="fig-segments" class="chart"></div></div>
      <div class="card"><h3>Matrice Récence × Fréquence — segment dominant par cellule</h3>
        <p class="sub">Taille et étiquette = nombre de clients dans la cellule.</p><div id="fig-matrice" class="chart"></div></div>
    </div>
    <div class="card" style="margin-top:16px"><h3>Synthèse par segment</h3>
      <p class="sub">Profil moyen de chaque segment.</p>{synthese_table(data['synthese'])}</div>
  </section>

  <section id="churn">
    <h2>4 · Radar anti-churn & plan d'action commercial</h2>
    <p class="lead">Clients non perdus dont la probabilité de churn à {meta['horizon']} jours dépasse 50 % (RandomForest) ou dont le
       délai depuis la dernière commande dépasse 1,5 fois leur rythme habituel (<i>ratio_retard</i>) sur un compte rentable.</p>
    <div class="filters">
      <label>Commercial<select id="f-commercial"><option value="">Tous</option>{opts(commerciaux)}</select></label>
      <label>Segment<select id="f-segment"><option value="">Tous</option>{opts(segments)}</select></label>
      <label>Priorité<select id="f-priorite"><option value="">Toutes</option>{opts(['P1', 'P2', 'P3', 'P4'])}</select></label>
      <label>Recherche client<input id="f-search" type="search" placeholder="Nom du client…"></label>
      <button id="f-reset" type="button">Réinitialiser</button>
      <div class="summary" id="summary"></div>
    </div>
    <div class="card"><h3>Principales causes de décrochage — clients en alerte</h3>
      <p class="sub">Nombre de clients par raison principale (survol : CA 12 mois en jeu et perte attendue).</p>
      <div id="fig-raisons" class="chart short"></div></div>
    <div class="card" style="margin-top:16px"><h3>Plan d'action anti-churn — clients à risque par CA décroissant</h3>
      <p class="sub">Cliquer sur un en-tête pour trier. P1 = appel Account Manager sous 48 h.</p>
      <div class="table-wrap"><table class="data" id="plan"><thead><tr>
        <th data-k="client">Client</th><th data-k="commercial">Commercial</th><th data-k="segment">Segment</th>
        <th data-k="niveau_alerte">Alerte</th><th data-k="priorite">Priorité</th>
        <th data-k="ca_historique" class="num">CA historique</th><th data-k="ca_12_mois" class="num">CA 12 mois</th>
        <th data-k="recence_jours" class="num">Récence</th><th data-k="intervalle_moyen_jours" class="num">Rythme habituel</th>
        <th data-k="ratio_retard" class="num">Ratio retard</th><th data-k="probabilite_churn" class="num">Proba churn</th>
        <th data-k="raison_principale_churn">Raison principale</th><th data-k="action_recommandee">Action recommandée</th>
        <th data-k="perte_ca_attendue" class="num">Perte attendue</th></tr></thead><tbody></tbody></table></div>
    </div>
  </section>
</main>
<footer>
  <h4>Méthodologie</h4>
  <ul>
    <li><b>Pareto</b> : clients classés par CA décroissant ; Top 20 % = les ⌈20 % × N⌉ premiers. Courbe de marge classée par marge.</li>
    <li><b>RFM</b> : quintiles de rang (ex-æquo départagés) ; segments : Perdus (récence &gt; 270 j), Nouveaux (1<sup>re</sup> commande &lt; 120 j),
        Champions (R,F,M ≥ 4), Clients Fidèles (R,F ≥ 3), À risque de départ (R ≤ 2 et F ≥ 3 ou M ≥ 4), À fort potentiel (R ≥ 3), En hibernation.</li>
    <li><b>Churn</b> : RandomForest entraîné sur des instantanés historiques (variables à la date T, cible = aucune commande dans les
        {meta['horizon']} jours suivants), validé sur l'instantané le plus récent. Raison principale = signal métier le plus sévère
        (retard &gt; 1,5 × rythme, fréquence −40 %, panier −25 %, impayés &gt; 10 %).</li>
    <li>Ce rapport exécute les mêmes requêtes SQL (<code>sql/metabase_queries/</code>) que le dashboard Metabase.</li>
  </ul>
</footer>
<script>
const FIGS = {{
  "fig-lorenz": {figs['lorenz']},
  "fig-top15": {figs['top15']},
  "fig-segments": {figs['segments']},
  "fig-matrice": {figs['matrice']}
}};
const PLAN = {json.dumps(plan_records, ensure_ascii=False).replace("</", "<\\/")};
const SEG_COLORS = {seg_colors};
const CONFIG = {{displaylogo: false, responsive: true, locale: "fr",
                 modeBarButtonsToRemove: ["lasso2d", "select2d", "autoScale2d"]}};
for (const [id, fig] of Object.entries(FIGS)) Plotly.newPlot(id, fig.data, fig.layout, CONFIG);

const nf0 = new Intl.NumberFormat("fr-FR", {{maximumFractionDigits: 0}});
const nf1 = new Intl.NumberFormat("fr-FR", {{minimumFractionDigits: 1, maximumFractionDigits: 1}});
const nf2 = new Intl.NumberFormat("fr-FR", {{minimumFractionDigits: 2, maximumFractionDigits: 2}});
const eur = v => nf0.format(v) + "\\u202f€";
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}})[c]);
const BADGE = {{"Critique": ["b-crit", "▲"], "Élevé": ["b-high", "●"], "Modéré": ["b-mod", "◆"]}};
let sortKey = "ca_historique", sortDir = -1;

function filtered() {{
  const c = document.getElementById("f-commercial").value, s = document.getElementById("f-segment").value,
        p = document.getElementById("f-priorite").value, q = document.getElementById("f-search").value.trim().toLowerCase();
  return PLAN.filter(r => (!c || r.commercial === c) && (!s || r.segment === s) && (!p || r.priorite === p)
                          && (!q || r.client.toLowerCase().includes(q)));
}}

function renderTable(rows) {{
  rows = [...rows].sort((a, b) => {{
    const x = a[sortKey], y = b[sortKey];
    return (typeof x === "number" ? x - y : String(x).localeCompare(String(y), "fr")) * sortDir;
  }});
  document.querySelector("#plan tbody").innerHTML = rows.map(r => {{
    const [cls, icon] = BADGE[r.niveau_alerte] || ["b-mod", "◆"];
    return `<tr>
      <td><b>${{esc(r.client)}}</b></td><td>${{esc(r.commercial)}}</td>
      <td><span class="dot" style="background:${{SEG_COLORS[r.segment] || "#c2c2c2"}}"></span>${{esc(r.segment)}}</td>
      <td><span class="badge ${{cls}}">${{icon}} ${{esc(r.niveau_alerte)}}</span></td>
      <td class="${{r.priorite.toLowerCase()}}"><b>${{esc(r.priorite)}}</b> · ${{r.delai_action_jours}} j</td>
      <td class="num">${{eur(r.ca_historique)}}</td><td class="num">${{eur(r.ca_12_mois)}}</td>
      <td class="num">${{nf0.format(r.recence_jours)}} j</td><td class="num">${{nf1.format(r.intervalle_moyen_jours)}} j</td>
      <td class="num ${{r.ratio_retard > 1.5 ? "late" : ""}}">${{nf2.format(r.ratio_retard)}}</td>
      <td class="num"><span class="prob"><span class="bar"><i style="width:${{r.probabilite_churn}}%"></i></span>${{nf1.format(r.probabilite_churn)}} %</span></td>
      <td class="wrap">${{esc(r.raison_principale_churn)}}</td><td class="wrap">${{esc(r.action_recommandee)}}</td>
      <td class="num">${{eur(r.perte_ca_attendue)}}</td></tr>`;
  }}).join("") || `<tr><td colspan="14" style="text-align:center;color:#666;padding:24px">Aucun client pour ces filtres.</td></tr>`;
}}

function renderRaisons(rows) {{
  const agg = {{}};
  rows.forEach(r => {{
    const a = agg[r.raison_principale_churn] ||= {{n: 0, ca: 0, perte: 0}};
    a.n += 1; a.ca += r.ca_12_mois; a.perte += r.perte_ca_attendue;
  }});
  const items = Object.entries(agg).sort((a, b) => a[1].n - b[1].n || a[1].perte - b[1].perte);
  const trace = {{
    type: "bar", orientation: "h", y: items.map(i => i[0]), x: items.map(i => i[1].n),
    marker: {{color: "#257de0", line: {{color: "#ffffff", width: 1}}}},
    text: items.map(i => i[1].n), textposition: "outside", cliponaxis: false,
    textfont: {{color: "#191919"}},
    customdata: items.map(i => [eur(i[1].ca), eur(i[1].perte)]),
    hovertemplate: "<b>%{{y}}</b><br>%{{x}} clients<br>CA 12 mois en jeu : %{{customdata[0]}}<br>Perte attendue : %{{customdata[1]}}<extra></extra>"
  }};
  const layout = {{
    font: {{family: {json.dumps(FONT)}, size: 12, color: "#666666"}}, paper_bgcolor: "#fff", plot_bgcolor: "#fff",
    margin: {{l: 250, r: 40, t: 8, b: 40}}, bargap: 0.35, showlegend: false,
    hoverlabel: {{bgcolor: "#fff", bordercolor: "#c2c2c2", font: {{color: "#191919"}}}},
    xaxis: {{title: {{text: "Clients en alerte"}}, gridcolor: "#e7e7e7", zeroline: false, rangemode: "tozero"}},
    yaxis: {{tickfont: {{color: "#191919"}}, automargin: true}}
  }};
  Plotly.react("fig-raisons", [trace], layout, CONFIG);
}}

function render() {{
  const rows = filtered();
  const perte = rows.reduce((s, r) => s + r.perte_ca_attendue, 0);
  const p1 = rows.filter(r => r.priorite === "P1").length;
  document.getElementById("summary").innerHTML =
    `<b>${{rows.length}}</b> clients en alerte · <b>${{p1}}</b> en P1 · perte attendue <b>${{eur(perte)}}</b>`;
  renderTable(rows); renderRaisons(rows);
}}

document.querySelectorAll("#plan th[data-k]").forEach(th => th.addEventListener("click", () => {{
  const k = th.dataset.k; sortDir = (sortKey === k) ? -sortDir : -1; sortKey = k; render();
}}));
["f-commercial", "f-segment", "f-priorite", "f-search"].forEach(id =>
  document.getElementById(id).addEventListener("input", render));
document.getElementById("f-reset").addEventListener("click", () => {{
  ["f-commercial", "f-segment", "f-priorite", "f-search"].forEach(id => document.getElementById(id).value = "");
  render();
}});
render();
</script>
</body>
</html>
"""


# --------------------------------------------------------------------------- #
def collect(engine) -> dict:
    q = load_all_queries()
    res = {slug: run_card(engine, card) for slug, card in q.items()}
    kpis = res["kpis_executifs"]
    with engine.connect() as conn:
        source = conn.execute(text("SELECT source_donnees FROM analytics.etl_run_log "
                                   "WHERE etape = 'acquisition' ORDER BY run_id DESC LIMIT 1")).scalar()
        nb_tx, dmin, dmax = conn.execute(text(
            "SELECT COUNT(*), MIN(date_commande), MAX(date_commande) FROM analytics.fact_transactions")).one()
        metrics = dict(conn.execute(text("SELECT metrique, valeur FROM analytics.mart_model_metrics")).all())
    labels = {"synthetic": "générateur synthétique Atlas Supply (données fictives)",
              "uci_online_retail_ii": "UCI Online Retail II (coûts & attributs simulés)"}
    meta = {
        "source": labels.get(source, source or "inconnue"),
        "nb_transactions": int(nb_tx),
        "periode": f"{dmin:%m/%Y} → {dmax:%m/%Y}",
        "date_reference": pd.to_datetime(kpis["date_reference"].iloc[0]).strftime("%d/%m/%Y"),
        "generated": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "auc_validation": float(metrics["auc_validation"]) if "auc_validation" in metrics else None,
        "horizon": int(metrics.get("horizon_jours", 90)),
    }
    part_top20 = float(kpis["part_ca_top20_pct"].iloc[0])
    return {
        "kpis": kpis, "meta": meta, "synthese": res["segments_synthese"], "plan": res["plan_action_commercial"],
        "figs": {
            "lorenz": fig_lorenz(res["pareto_lorenz"].astype(float), part_top20),
            "top15": fig_top15(res["top15_clients_rentables"]),
            "segments": fig_segments_stack(res["segments_repartition"]),
            "matrice": fig_matrice(res["matrice_recence_frequence"]),
        },
    }


def main() -> None:
    engine = get_engine()
    data = collect(engine)
    for c in ("ca_historique", "ca_12_mois", "intervalle_moyen_jours", "ratio_retard", "probabilite_churn",
              "perte_ca_attendue"):
        data["plan"][c] = data["plan"][c].astype(float)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    out = DOCS_DIR / "index.html"
    out.write_text(build_html(data), encoding="utf-8")
    (DOCS_DIR / ".nojekyll").touch()
    log.info("Rapport statique généré : %s (%.0f Ko)", out, out.stat().st_size / 1024)


if __name__ == "__main__":
    main()
