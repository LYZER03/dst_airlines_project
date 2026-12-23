import dash_bootstrap_components as dbc
from dash import dcc, html

# Thème pastel clair. Les situations normales utilisent des tons doux ;
# l'orange et le rouge sont réservés aux alertes (retards, risque élevé).
PALETTE = {
    "bg": "#f6f7fb",  # fond général
    "surface": "#ffffff",  # bandeau
    "card": "#ffffff",  # cartes
    "border": "#e3e7f0",
    "accent": "#7c9cd9",  # bleu pastel
    "green": "#8fd3b6",  # vert pastel (situation normale)
    "red": "#e35d5b",  # rouge (alerte)
    "yellow": "#ef9b4f",  # orange (vigilance)
    "text": "#33415c",
    "muted": "#8a93a6",
}

# Échelle commune : vert pastel -> orange -> rouge (les problèmes ressortent)
SCALE_ALERT = ["#8fd3b6", "#ef9b4f", "#e35d5b"]

DAY_NAMES = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
MONTH_NAMES = ["Jan", "Fév", "Mar", "Avr", "Mai", "Jun", "Jul", "Aoû", "Sep", "Oct", "Nov", "Déc"]
CONDITIONS = ["Clear", "Cloudy", "Rainy", "Foggy", "Snowy", "Stormy"]


def kpi_card(icon, value, label, color=PALETTE["accent"]):
    return dbc.Card(
        [
            dbc.CardBody(
                [
                    html.I(className=f"fa {icon} fa-2x", style={"color": color}),
                    html.H3(value, style={"color": PALETTE["text"], "margin": "8px 0 2px"}),
                    html.P(
                        label,
                        style={"color": PALETTE["muted"], "fontSize": "13px", "marginBottom": 0},
                    ),
                ]
            )
        ],
        style={
            "background": PALETTE["card"],
            "border": f"1px solid {PALETTE['border']}",
            "borderTop": f"3px solid {color}",
            "borderRadius": "8px",
            "textAlign": "center",
            "boxShadow": "0 1px 4px rgba(51, 65, 92, 0.06)",
        },
    )


def wrap_graph(fig, height=350):
    return dbc.Card(
        [dcc.Graph(figure=fig, config={"displayModeBar": False}, style={"height": f"{height}px"})],
        style={
            "background": PALETTE["card"],
            "border": f"1px solid {PALETTE['border']}",
            "borderRadius": "8px",
        },
    )


def dark_layout(fig, **kwargs):
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font_color=PALETTE["text"],
        margin=dict(t=45, b=30, l=40, r=15),
        **kwargs,
    )
    fig.update_xaxes(gridcolor="#e8ecf4", zerolinecolor="#e3e7f0")
    fig.update_yaxes(gridcolor="#e8ecf4", zerolinecolor="#e3e7f0")
    return fig
