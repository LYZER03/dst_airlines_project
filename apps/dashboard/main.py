import dash
import dash_bootstrap_components as dbc
from dash import Input, Output, State, html

from apps.dashboard.components import PALETTE
from apps.dashboard.data import df, source
from apps.dashboard.pages.delays import render_delays
from apps.dashboard.pages.live import refresh_live, render_live
from apps.dashboard.pages.overview import render_overview
from apps.dashboard.pages.performance import render_ml
from apps.dashboard.pages.predictor import predict_delay, render_predictor

TABS = {
    "tab-overview": ("Vue d'ensemble", render_overview),
    "tab-delays": ("Analyse des retards", render_delays),
    "tab-ml": ("Performances ML", render_ml),
    "tab-predict": ("Prédicteur", render_predictor),
    "tab-live": ("Temps réel", render_live),
}


app = dash.Dash(
    __name__,
    external_stylesheets=[dbc.themes.FLATLY, dbc.icons.FONT_AWESOME],
    suppress_callback_exceptions=True,
    title="DST Airlines - ML Dashboard",
)
app.layout = html.Div(
    style={
        "backgroundColor": PALETTE["bg"],
        "minHeight": "100vh",
        "fontFamily": '"Inter", sans-serif',
    },
    children=[
        html.Div(
            style={
                "background": PALETTE["surface"],
                "borderBottom": f"1px solid {PALETTE['border']}",
                "padding": "18px 30px",
                "display": "flex",
                "alignItems": "center",
                "justifyContent": "space-between",
            },
            children=[
                html.Div(
                    [
                        html.Div(
                            [
                                html.I(
                                    className="fa fa-plane",
                                    style={
                                        "color": PALETTE["accent"],
                                        "fontSize": "22px",
                                        "marginRight": "10px",
                                    },
                                ),
                                html.Span(
                                    "DST Airlines",
                                    style={
                                        "fontSize": "20px",
                                        "fontWeight": "bold",
                                        "color": PALETTE["text"],
                                    },
                                ),
                                html.Span(
                                    " - ML Dashboard",
                                    style={"fontSize": "15px", "color": PALETTE["muted"]},
                                ),
                            ]
                        ),
                        html.P(
                            "Livrable 5 - Prédiction de retard des vols (arrivées CDG)",
                            style={
                                "color": PALETTE["muted"],
                                "fontSize": "12px",
                                "margin": "4px 0 0",
                            },
                        ),
                    ]
                ),
                html.Span(
                    f"{len(df):,} vols · {source}",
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
        ),
        dbc.Tabs(
            id="main-tabs",
            active_tab="tab-overview",
            children=[
                dbc.Tab(
                    label=label,
                    tab_id=key,
                    label_style={"color": PALETTE["muted"]},
                    active_label_style={"color": PALETTE["accent"]},
                )
                for key, (label, _) in TABS.items()
            ],
        ),
        html.Div(id="tab-content", style={"padding": "24px 30px"}),
    ],
)


@app.callback(Output("tab-content", "children"), Input("main-tabs", "active_tab"))
def render_tab(tab):
    if tab not in TABS:
        return html.Div("Onglet non trouvé")
    _, render = TABS[tab]
    return render()


app.callback(
    Output("pred-result", "children"),
    Input("pred-btn", "n_clicks"),
    State("pred-hour", "value"),
    State("pred-day", "value"),
    State("pred-month", "value"),
    State("pred-condition", "value"),
    State("pred-visibility", "value"),
    State("pred-gusts", "value"),
    State("pred-traffic", "value"),
    State("pred-origin", "value"),
    prevent_initial_call=True,
)(predict_delay)
app.callback(
    [
        Output("live-kpis", "children"),
        Output("live-content", "children"),
        Output("live-status", "children"),
    ],
    Input("live-interval", "n_intervals"),
)(refresh_live)
if __name__ == "__main__":
    print("Dashboard DST Airlines : http://0.0.0.0:8050")
    app.run(debug=False, host="0.0.0.0", port=8050)
