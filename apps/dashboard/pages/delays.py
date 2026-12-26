import dash_bootstrap_components as dbc
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import html

from apps.dashboard.components import (
    CONDITIONS,
    DAY_NAMES,
    MONTH_NAMES,
    PALETTE,
    SCALE_ALERT,
    dark_layout,
    wrap_graph,
)
from apps.dashboard.data import C, df


def render_delays():
    rows = []

    if C["hour"] and C["dow"]:
        heat = (
            df.groupby([C["dow"], C["hour"]])["is_delayed"]
            .mean()
            .reset_index()
            .pivot(index=C["dow"], columns=C["hour"], values="is_delayed")
        )
        heat.index = [DAY_NAMES[int(i)] for i in heat.index]
        fig_heat = go.Figure(
            go.Heatmap(
                z=heat.values,
                x=[f"{h}h" for h in heat.columns],
                y=heat.index,
                colorscale=[[0, SCALE_ALERT[0]], [0.5, SCALE_ALERT[1]], [1, SCALE_ALERT[2]]],
                hovertemplate="%{y} %{x}<br>Retard : %{z:.1%}<extra></extra>",
            )
        )
        dark_layout(fig_heat, title="Taux de retard par jour et heure")
        rows.append(dbc.Row([dbc.Col(wrap_graph(fig_heat, 380), md=12)], className="mb-4"))

    if C["condition"]:
        cond = (
            df.groupby(C["condition"])
            .agg(taux=("is_delayed", "mean"), nb=("is_delayed", "count"))
            .reindex(CONDITIONS)
            .dropna()
            .reset_index()
        )
        cond["taux_pct"] = cond["taux"] * 100
        fig_cond = px.bar(
            cond,
            x=C["condition"],
            y="taux_pct",
            text="taux_pct",
            color="taux_pct",
            color_continuous_scale=SCALE_ALERT,
            title="Taux de retard par condition météo",
        )
        fig_cond.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        dark_layout(fig_cond, xaxis_title="", yaxis_title="% retards")
        fig_cond.update_coloraxes(showscale=False)
        rows.append(
            dbc.Row(
                [dbc.Col(wrap_graph(fig_cond), md=6), dbc.Col(wrap_graph(visibility_fig()), md=6)],
                className="mb-4",
            )
        )

    if C["month"]:
        monthly = df.groupby(C["month"])["is_delayed"].mean().reset_index()
        monthly["mois"] = monthly[C["month"]].apply(lambda m: MONTH_NAMES[int(m) - 1])
        fig_month = px.line(
            monthly,
            x="mois",
            y="is_delayed",
            markers=True,
            color_discrete_sequence=[PALETTE["accent"]],
            title="Évolution mensuelle du taux de retard",
        )
        dark_layout(fig_month, xaxis_title="", yaxis_title="Taux de retard")
        rows.append(
            dbc.Row(
                [dbc.Col(wrap_graph(fig_month), md=6), dbc.Col(wrap_graph(origin_fig()), md=6)],
                className="mb-4",
            )
        )

    return (
        html.Div(rows)
        if rows
        else html.P("Colonnes insuffisantes pour cette analyse", style={"color": PALETTE["muted"]})
    )


def visibility_fig():
    if not C["visibility"]:
        return dark_layout(go.Figure())
    bins = [0, 600, 1500, 3000, 5000, 8000, 100000]
    labels = ["< 600 m (LVP)", "600-1500", "1500-3000", "3000-5000", "5000-8000", "> 8000 m"]
    tmp = df.copy()
    tmp["vis_cat"] = pd.cut(tmp[C["visibility"]], bins=bins, labels=labels)
    vis = tmp.groupby("vis_cat")["is_delayed"].mean().reset_index()
    fig = px.bar(
        vis,
        x="vis_cat",
        y="is_delayed",
        color_discrete_sequence=[PALETTE["accent"]],
        title="Taux de retard selon la visibilité",
    )
    dark_layout(fig, xaxis_title="", yaxis_title="Taux de retard")
    return fig


def origin_fig():
    if not C["origin"]:
        return dark_layout(go.Figure())
    stats = (
        df.groupby(C["origin"])
        .agg(taux=("is_delayed", "mean"), nb=("is_delayed", "count"))
        .reset_index()
    )
    stats = stats[stats["nb"] >= 30].sort_values("taux", ascending=False).head(10)
    stats["taux_pct"] = stats["taux"] * 100
    fig = px.bar(
        stats,
        x="taux_pct",
        y=C["origin"],
        orientation="h",
        text="taux_pct",
        color="taux_pct",
        color_continuous_scale=SCALE_ALERT,
        title="Origines les plus touchées par les retards (min. 30 vols)",
    )
    fig.update_traces(texttemplate="%{text:.1f}%")
    dark_layout(fig, xaxis_title="% retards", yaxis_title="")
    fig.update_coloraxes(showscale=False)
    fig.update_yaxes(autorange="reversed")
    return fig
