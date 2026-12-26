import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import dash_table, html

from apps.dashboard.components import PALETTE, dark_layout, wrap_graph
from apps.dashboard.data import metrics


def render_ml():
    if not metrics:
        return dbc.Alert("Aucune métrique publiée dans ml/model_metrics.json.", color="warning")

    clf = metrics["classification"]
    model_names = list(clf.keys())
    keys = ["f1", "precision", "recall", "accuracy", "auc_roc"]
    labels = ["F1-score", "Précision", "Rappel", "Accuracy", "AUC-ROC"]
    colors = [PALETTE["accent"], PALETTE["green"], PALETTE["yellow"], "#8b5cf6", "#ec4899"]

    best_name = max(model_names, key=lambda m: clf[m].get("f1", 0))
    best = clf[best_name]

    best_card = leader_card(best_name, best)
    fig_compare, fig_radar = model_charts(clf, model_names, keys, labels, colors)
    table = comparison_table(clf, model_names, keys, labels, best_name)
    reg_block = regression_card(metrics)
    return html.Div(
        [
            best_card,
            dbc.Row(
                [
                    dbc.Col(wrap_graph(fig_compare, 400), md=8),
                    dbc.Col(wrap_graph(fig_radar, 400), md=4),
                ],
                className="mb-4",
            ),
            dbc.Card(
                [
                    dbc.CardBody(
                        [
                            html.H6(
                                "Tableau comparatif complet",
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
            ),
            reg_block,
        ]
    )


def leader_card(best_name, best):
    return dbc.Card(
        [
            dbc.CardBody(
                [
                    html.Div(
                        [
                            html.I(
                                className="fa fa-trophy fa-2x",
                                style={"color": PALETTE["yellow"], "marginRight": "14px"},
                            ),
                            html.H4(
                                f"Meilleur modèle : {best_name}",
                                style={"color": PALETTE["text"], "margin": 0},
                            ),
                        ],
                        style={"display": "flex", "alignItems": "center", "marginBottom": "16px"},
                    ),
                    dbc.Row(
                        [
                            dbc.Col(
                                html.Div(
                                    [
                                        html.H3(
                                            f"{best['f1']:.4f}", style={"color": PALETTE["accent"]}
                                        ),
                                        html.P("F1-score", style={"color": PALETTE["muted"]}),
                                    ]
                                ),
                                md=3,
                            ),
                            dbc.Col(
                                html.Div(
                                    [
                                        html.H3(
                                            f"{best['auc_roc']:.4f}",
                                            style={"color": PALETTE["green"]},
                                        ),
                                        html.P("AUC-ROC", style={"color": PALETTE["muted"]}),
                                    ]
                                ),
                                md=3,
                            ),
                            dbc.Col(
                                html.Div(
                                    [
                                        html.H3(
                                            f"{best['accuracy']:.4f}",
                                            style={"color": PALETTE["yellow"]},
                                        ),
                                        html.P("Accuracy", style={"color": PALETTE["muted"]}),
                                    ]
                                ),
                                md=3,
                            ),
                            dbc.Col(
                                html.Div(
                                    [
                                        html.H3(
                                            "RandomizedSearchCV",
                                            style={"color": PALETTE["text"], "fontSize": "20px"},
                                        ),
                                        html.P(
                                            "30 itérations, TimeSeriesSplit 5 folds",
                                            style={"color": PALETTE["muted"]},
                                        ),
                                    ]
                                ),
                                md=3,
                            ),
                        ]
                    ),
                ]
            )
        ],
        style={
            "background": PALETTE["card"],
            "border": f"2px solid {PALETTE['accent']}",
            "borderRadius": "10px",
            "marginBottom": "24px",
        },
    )


def model_charts(clf, model_names, keys, labels, colors):
    fig_compare = go.Figure()
    for met, lab, col in zip(keys, labels, colors):
        fig_compare.add_trace(
            go.Bar(
                name=lab,
                x=model_names,
                y=[clf[m].get(met, 0) for m in model_names],
                marker_color=col,
                text=[f"{clf[m].get(met, 0):.3f}" for m in model_names],
                textposition="outside",
            )
        )
    dark_layout(
        fig_compare,
        barmode="group",
        title="Comparaison des modèles (jeu de test, Septembre)",
        legend=dict(bgcolor="rgba(0,0,0,0)"),
        yaxis=dict(range=[0, 1.05]),
    )

    fig_radar = go.Figure()
    for m in model_names:
        vals = [clf[m].get(k, 0) for k in keys]
        fig_radar.add_trace(
            go.Scatterpolar(
                r=vals + [vals[0]], theta=labels + [labels[0]], fill="toself", name=m, opacity=0.5
            )
        )
    dark_layout(
        fig_radar,
        title="Profil des modèles",
        polar=dict(radialaxis=dict(visible=True, range=[0, 1]), bgcolor="rgba(0,0,0,0)"),
        legend=dict(bgcolor="rgba(0,0,0,0)"),
    )

    return fig_compare, fig_radar


def comparison_table(clf, model_names, keys, labels, best_name):
    table_data = []
    for m in model_names:
        row = {"Modèle": m}
        for k, lab in zip(keys, labels):
            row[lab] = f"{clf[m].get(k, 0):.4f}"
        table_data.append(row)

    return dash_table.DataTable(
        data=table_data,
        columns=[{"name": c, "id": c} for c in table_data[0]],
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
                "if": {"filter_query": f'{{Modèle}} = "{best_name}"'},
                "backgroundColor": PALETTE["accent"] + "22",
                "fontWeight": "bold",
            }
        ],
        style_table={"overflowX": "auto"},
    )


def regression_card(metrics):
    reg = metrics.get("regression", {})
    reg_block = html.Div()
    if reg:
        best_reg = metrics.get("best_regressor", list(reg.keys())[0])
        reg_block = dbc.Card(
            [
                dbc.CardBody(
                    [
                        html.H6("Régression du retard (minutes)", style={"color": PALETTE["text"]}),
                        html.P(
                            f"{best_reg} : MAE = {reg[best_reg]['mae']:.2f} min, "
                            f"RMSE = {reg[best_reg]['rmse']:.2f} min, "
                            f"R² = {reg[best_reg]['r2']:.4f}",
                            style={"color": PALETTE["muted"], "marginBottom": 0},
                        ),
                    ]
                )
            ],
            style={
                "background": PALETTE["card"],
                "border": f"1px solid {PALETTE['border']}",
                "borderRadius": "8px",
                "marginTop": "20px",
            },
        )

    return reg_block
