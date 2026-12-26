import os

import dash_bootstrap_components as dbc
import pandas as pd
import requests
from dash import dash_table, dcc, html

from apps.dashboard.components import PALETTE, kpi_card
from shared.database import get_postgres_engine

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8001")


def load_live_predictions(limit=50):
    """Lit les prédictions live via le Backend API (centralise les accès données).
    En cas d'indisponibilité du backend, repli direct sur PostgreSQL pour ne pas
    bloquer la démo ; si rien n'est disponible, DataFrame vide."""
    try:
        token = os.getenv("BACKEND_TOKEN")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        r = requests.get(
            f"{BACKEND_URL}/predictions/live", params={"limit": limit}, headers=headers, timeout=5
        )
        r.raise_for_status()
        data = r.json().get("data", [])
        return pd.DataFrame(data)
    except Exception:
        # Repli : lecture directe PostgreSQL (si le backend n'est pas lancé)
        try:
            engine = get_postgres_engine()
            with engine.connect() as conn:
                return pd.read_sql(
                    "SELECT callsign, received_at, arrival_hour, visibility_m, "
                    "wind_gusts_kmh, is_delayed, delay_proba "
                    "FROM live_predictions ORDER BY received_at DESC "
                    f"LIMIT {int(limit)};",
                    conn,
                )
        except Exception:
            return pd.DataFrame()


def render_live():
    # Le dcc.Interval déclenche le rafraîchissement toutes les 30 secondes
    return html.Div(
        [
            html.Div(
                [
                    html.Div(
                        [
                            html.H5(
                                "Vols en temps réel", style={"color": PALETTE["text"], "margin": 0}
                            ),
                            html.Small(
                                "Flux Kafka -> API de prédiction -> PostgreSQL · "
                                "rafraîchissement automatique toutes les 30 s",
                                style={"color": PALETTE["muted"]},
                            ),
                        ]
                    ),
                    html.Span(
                        id="live-status",
                        style={
                            "background": PALETTE["accent"] + "22",
                            "color": PALETTE["accent"],
                            "padding": "6px 14px",
                            "borderRadius": "20px",
                            "fontSize": "13px",
                            "border": f"1px solid {PALETTE['accent']}44",
                        },
                    ),
                ],
                style={
                    "display": "flex",
                    "justifyContent": "space-between",
                    "alignItems": "center",
                    "marginBottom": "18px",
                },
            ),
            dcc.Interval(id="live-interval", interval=30 * 1000, n_intervals=0),
            html.Div(id="live-kpis", className="mb-4"),
            html.Div(id="live-content"),
        ]
    )


def refresh_live(_):
    df_live = load_live_predictions()

    if df_live.empty:
        msg = dbc.Alert(
            "Aucune prédiction en temps réel pour l'instant. Lancez le flux : "
            "uvicorn api:app (port 8000), puis python consumer.py, "
            "puis python test_producer.py.",
            color="secondary",
            style={
                "background": PALETTE["card"],
                "color": PALETTE["muted"],
                "border": f"1px solid {PALETTE['border']}",
            },
        )
        return html.Div(), msg, "En attente"

    total = len(df_live)
    n_delayed = int(df_live["is_delayed"].sum())
    rate = n_delayed / total * 100 if total else 0
    last = pd.to_datetime(df_live["received_at"].iloc[0])

    kpis = dbc.Row(
        [
            dbc.Col(kpi_card("fa-bolt", f"{total}", "Vols traités (récents)"), md=4),
            dbc.Col(
                kpi_card(
                    "fa-triangle-exclamation", f"{n_delayed}", "Retards prédits", PALETTE["red"]
                ),
                md=4,
            ),
            dbc.Col(
                kpi_card("fa-percent", f"{rate:.0f}%", "Taux de retard prédit", PALETTE["yellow"]),
                md=4,
            ),
        ]
    )

    status = f"Dernier vol : {last.strftime('%H:%M:%S')}"
    return kpis, live_table(df_live), status


def live_table(df_live):
    # Tableau des derniers vols, avec mise en évidence des retards
    df_show = df_live.copy()
    df_show["Statut"] = df_show["is_delayed"].map({True: "RETARD", False: "À l'heure"})
    df_show["Proba"] = (df_show["delay_proba"] * 100).round(1).astype(str) + "%"
    df_show["Reçu à"] = pd.to_datetime(df_show["received_at"]).dt.strftime("%H:%M:%S")
    df_show = df_show.rename(
        columns={
            "callsign": "Vol",
            "arrival_hour": "Heure arr.",
            "visibility_m": "Visibilité (m)",
            "wind_gusts_kmh": "Rafales (km/h)",
        }
    )
    cols = ["Vol", "Reçu à", "Heure arr.", "Visibilité (m)", "Rafales (km/h)", "Statut", "Proba"]

    table = dash_table.DataTable(
        data=df_show[cols].to_dict("records"),
        columns=[{"name": c, "id": c} for c in cols],
        style_header={
            "backgroundColor": PALETTE["card"],
            "color": PALETTE["text"],
            "fontWeight": "bold",
            "border": f"1px solid {PALETTE['border']}",
        },
        style_data={
            "backgroundColor": PALETTE["surface"],
            "color": PALETTE["text"],
            "border": f"1px solid {PALETTE['border']}",
        },
        style_data_conditional=[
            {
                "if": {"filter_query": '{Statut} = "RETARD"'},
                "backgroundColor": PALETTE["red"] + "22",
                "color": PALETTE["text"],
            }
        ],
        style_table={"overflowX": "auto"},
        page_size=15,
    )
    return dbc.Card(
        [
            dbc.CardBody(
                [
                    html.H6(
                        "Derniers vols reçus",
                        style={"color": PALETTE["text"], "marginBottom": "12px"},
                    ),
                    table,
                ]
            )
        ],
        style={
            "background": PALETTE["card"],
            "border": f"1px solid {PALETTE['border']}",
            "borderRadius": "8px",
        },
    )
