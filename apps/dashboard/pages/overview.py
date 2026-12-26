import dash_bootstrap_components as dbc
import plotly.express as px
import plotly.graph_objects as go
from dash import html

from apps.dashboard.components import PALETTE, SCALE_ALERT, dark_layout, kpi_card, wrap_graph
from apps.dashboard.data import C, df


def render_overview():
    total = len(df)
    n_delayed = int(df["is_delayed"].sum())
    rate = n_delayed / total * 100
    avg_delay = df.loc[df["delay_min"] > 0, "delay_min"].mean()

    kpi_row = dbc.Row(
        [
            dbc.Col(kpi_card("fa-plane-arrival", f"{total:,}", "Vols analysés"), md=3),
            dbc.Col(kpi_card("fa-clock", f"{n_delayed:,}", "Vols en retard", PALETTE["red"]), md=3),
            dbc.Col(
                kpi_card("fa-percent", f"{rate:.1f}%", "Taux de retard", PALETTE["yellow"]), md=3
            ),
            dbc.Col(
                kpi_card(
                    "fa-hourglass-half",
                    f"{avg_delay:.0f} min",
                    "Retard moyen (vols retardés)",
                    PALETTE["green"],
                ),
                md=3,
            ),
        ],
        className="mb-4",
    )

    fig_pie = go.Figure(
        go.Pie(
            labels=["À l'heure", "En retard"],
            values=[total - n_delayed, n_delayed],
            hole=0.65,
            marker_colors=[PALETTE["green"], PALETTE["red"]],
            textinfo="percent+label",
            textfont_color=PALETTE["text"],
        )
    )
    dark_layout(fig_pie, title="Répartition des vols", showlegend=False)
    fig_pie.update_layout(
        annotations=[
            dict(
                text=f"<b>{rate:.0f}%</b><br>retard",
                font_size=16,
                font_color=PALETTE["text"],
                showarrow=False,
            )
        ]
    )

    if C["hour"]:
        hourly = df.groupby(C["hour"])["is_delayed"].mean().reset_index()
        fig_hour = px.bar(
            hourly,
            x=C["hour"],
            y="is_delayed",
            color="is_delayed",
            color_continuous_scale=SCALE_ALERT,
            title="Taux de retard par heure d'arrivée",
        )
        dark_layout(fig_hour, xaxis_title="Heure", yaxis_title="Taux de retard", showlegend=False)
        fig_hour.update_coloraxes(showscale=False)
    else:
        fig_hour = dark_layout(go.Figure())

    fig_hist = px.histogram(
        df[df["delay_min"].between(-30, 120)],
        x="delay_min",
        nbins=80,
        color_discrete_sequence=[PALETTE["accent"]],
        title="Distribution des retards à l'arrivée (minutes)",
    )
    fig_hist.add_vline(
        x=15,
        line_dash="dash",
        line_color=PALETTE["red"],
        annotation_text="Seuil IATA 15 min",
        annotation_font_color=PALETTE["red"],
    )
    dark_layout(fig_hist, xaxis_title="Retard (min)", yaxis_title="Nb vols")

    return html.Div(
        [
            kpi_row,
            dbc.Row(
                [dbc.Col(wrap_graph(fig_pie), md=4), dbc.Col(wrap_graph(fig_hour), md=8)],
                className="mb-4",
            ),
            dbc.Row([dbc.Col(wrap_graph(fig_hist), md=12)]),
        ]
    )
