import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import dcc, html

from apps.dashboard.components import CONDITIONS, DAY_NAMES, MONTH_NAMES, PALETTE, dark_layout
from apps.dashboard.data import C, df, meta, model
from ml.v1.inference import feature_row, predict


def prediction_fields(origins):
    def row(*fields):
        label_style = {"color": PALETTE["muted"], "fontSize": "13px", "marginBottom": "4px"}
        return dbc.Row(
            [
                dbc.Col([html.Label(title, style=label_style), control], md=12 // len(fields))
                for title, control in fields
            ],
            className="mb-3",
        )

    def dropdown(name, options, value):
        return dcc.Dropdown(
            id="pred-" + name,
            options=[{"label": text, "value": key} for key, text in options],
            value=value,
            className="dark-dropdown",
        )

    def slider(name, marks, step, value, suffix=""):
        return dcc.Slider(
            id="pred-" + name,
            min=marks[0],
            max=marks[-1],
            step=step,
            value=value,
            marks={i: f"{i}{suffix}" for i in marks},
        )

    return [
        row(
            ("Heure d'arrivée", slider("hour", [0, 6, 12, 18, 23], 1, 8, "h")),
            ("Jour de la semaine", dropdown("day", enumerate(DAY_NAMES), 0)),
            ("Mois", dropdown("month", enumerate(MONTH_NAMES, 1), 6)),
        ),
        row(
            ("Condition météo", dropdown("condition", zip(CONDITIONS, CONDITIONS), "Clear")),
            ("Visibilité (m)", slider("visibility", [100, 600, 5000, 10000], 100, 8000)),
            ("Rafales de vent (km/h)", slider("gusts", [0, 50, 70, 110], 5, 20)),
        ),
        row(
            ("Trafic horaire à CDG (nb vols)", slider("traffic", [5, 25, 45, 70], 1, 25)),
            (
                "Aéroport d'origine",
                dropdown("origin", zip(origins, origins), origins[0] if origins else None),
            ),
        ),
    ]


def render_predictor():
    origins = sorted(df[C["origin"]].dropna().unique().tolist()) if C["origin"] else []

    status = (
        "Prédiction par le modèle XGBoost entraîné"
        if model is not None and meta is not None
        else "Modèle indisponible · estimation par règles de démonstration"
    )
    status_color = PALETTE["green"] if model is not None and meta is not None else PALETTE["yellow"]

    form = dbc.Card(
        [
            dbc.CardHeader(
                html.H5(
                    "Simuler une prédiction de retard",
                    style={"color": PALETTE["text"], "margin": 0},
                ),
                style={
                    "background": PALETTE["card"],
                    "borderBottom": f"1px solid {PALETTE['border']}",
                },
            ),
            dbc.CardBody(
                [
                    html.Small(
                        status,
                        style={"color": status_color, "display": "block", "marginBottom": "16px"},
                    ),
                    *prediction_fields(origins),
                    dbc.Button(
                        "Prédire",
                        id="pred-btn",
                        n_clicks=0,
                        style={
                            "backgroundColor": PALETTE["accent"],
                            "border": "none",
                            "padding": "10px 30px",
                        },
                    ),
                ]
            ),
        ],
        style={
            "background": PALETTE["card"],
            "border": f"1px solid {PALETTE['border']}",
            "borderRadius": "8px",
            "marginBottom": "24px",
        },
    )

    return html.Div([form, html.Div(id="pred-result")])


def build_feature_row(hour, day, month, condition, visibility, gusts, traffic, origin):
    return feature_row(
        {
            "arrival_hour": hour,
            "day_of_week": day,
            "month": month,
            "condition": condition,
            "visibility_m": visibility,
            "wind_gusts_kmh": gusts,
            "hourly_flight_count": traffic,
            "origin_airport": origin,
        },
        meta,
        model,
    )


def heuristic_risk(hour, day, month, condition, visibility, gusts, traffic):
    """Score de secours si le modèle n'est pas disponible (même logique
    que la cible d'entraînement, sans calibrage exact)."""
    risk = 0.05
    if visibility < 600:
        risk += 0.40
    elif visibility < 1500:
        risk += 0.20
    if gusts > 70:
        risk += 0.25
    elif gusts > 50:
        risk += 0.10
    if condition in ("Foggy", "Snowy", "Stormy"):
        risk += 0.15
    if traffic >= 45:
        risk += 0.30
    elif traffic >= 35:
        risk += 0.15
    if day >= 5:
        risk += 0.05
    if hour in (6, 7, 8, 9, 17, 18, 19, 20):
        risk += 0.05
    return float(min(0.97, max(0.02, risk)))


def predict_delay(n_clicks, hour, day, month, condition, visibility, gusts, traffic, origin):
    if not n_clicks:
        return html.Div()

    if model is not None and meta is not None:
        X = build_feature_row(hour, day, month, condition, visibility, gusts, traffic, origin)
        delayed, proba = predict(model, X)
        source = "Modèle XGBoost optimisé (models/xgb_classifier.pkl)"
    else:
        proba = heuristic_risk(hour, day, month, condition, visibility, gusts, traffic)
        source = "Score heuristique de secours - entraîner le modèle pour une vraie prédiction"

        delayed = proba > 0.5
    label = "RETARD PROBABLE" if delayed else "À L'HEURE"
    color = PALETTE["red"] if delayed else PALETTE["green"]
    icon = "fa-times-circle" if delayed else "fa-check-circle"

    fig_gauge = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=round(proba * 100, 1),
            number={"suffix": "%", "font": {"color": color, "size": 36}},
            gauge={
                "axis": {"range": [0, 100], "tickcolor": PALETTE["muted"]},
                "bar": {"color": color},
                "steps": [
                    {"range": [0, 30], "color": "rgba(143, 211, 182, 0.35)"},
                    {"range": [30, 60], "color": "rgba(239, 155, 79, 0.35)"},
                    {"range": [60, 100], "color": "rgba(227, 93, 91, 0.35)"},
                ],
                "threshold": {"line": {"color": color, "width": 3}, "value": proba * 100},
            },
            title={"text": "Probabilité de retard", "font": {"color": PALETTE["text"], "size": 14}},
        )
    )
    dark_layout(fig_gauge, height=260)

    recap = (
        f"Heure : {hour}h | Jour : {DAY_NAMES[day]} | "
        f"Mois : {MONTH_NAMES[month - 1]} | Météo : {condition} | "
        f"Visibilité : {visibility} m | Rafales : {gusts} km/h | "
        f"Trafic : {traffic} vols/h" + (f" | Origine : {origin}" if origin else "")
    )

    return dbc.Card(
        [
            dbc.CardBody(
                [
                    dbc.Row(
                        [
                            dbc.Col(
                                html.Div(
                                    [
                                        html.I(
                                            className=f"fa {icon} fa-3x",
                                            style={"color": color, "marginRight": "18px"},
                                        ),
                                        html.Div(
                                            [
                                                html.H3(label, style={"color": color, "margin": 0}),
                                                html.P(
                                                    f"Probabilité de retard : {proba * 100:.1f}%",
                                                    style={"color": PALETTE["muted"]},
                                                ),
                                            ]
                                        ),
                                    ],
                                    style={
                                        "display": "flex",
                                        "alignItems": "center",
                                        "height": "100%",
                                    },
                                ),
                                md=5,
                            ),
                            dbc.Col(
                                dcc.Graph(figure=fig_gauge, config={"displayModeBar": False}), md=7
                            ),
                        ]
                    ),
                    html.Hr(style={"borderColor": PALETTE["border"]}),
                    html.Small(recap, style={"color": PALETTE["muted"], "display": "block"}),
                    html.Small(
                        source,
                        style={"color": PALETTE["muted"], "display": "block", "marginTop": "6px"},
                    ),
                ]
            )
        ],
        style={
            "background": PALETTE["card"],
            "border": f"2px solid {color}",
            "borderRadius": "10px",
        },
    )
