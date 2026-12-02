"""Charts reshape emitted values only; calculations remain in the engine."""

import plotly.graph_objects as go

COLORS = {"own": "#087F72", "commit": "#D59635", "on_demand": "#566BC4", "unavailable": "#D7DDE3"}


def policy_label(value):
    if not isinstance(value, str) or not value:
        return "Unavailable"
    family, nodes = value.split(":")
    if family == "on_demand":
        return "Rent capacity as needed"
    action = "Own" if family == "own" else "Reserve capacity on"
    servers = "GPU server" if nodes == "1" else "GPU servers"
    return f"{action} {nodes} {servers} and rent extra capacity as needed"


def finish(fig, title, x, y, height=400):
    fig.update_layout(
        title=dict(text=title, font_size=17),
        xaxis_title=x,
        yaxis_title=y,
        height=height,
        margin=dict(l=10, r=15, t=50, b=25),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Arial", color="#162A3A", size=12),
        legend=dict(orientation="h", y=-0.2),
        hovermode="closest",
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="#E4E9EF", zerolinecolor="#ABB8C4")
    return fig


def frontier_chart(analysis, axis):
    points = analysis["frontier"][axis]["points"]
    if not points:
        return None
    fig = go.Figure()
    for family in ["on_demand", "commit", "own"]:
        # Minimum over emitted feasible policy costs is presentation of the family envelope.
        values = []
        for p in points:
            costs = [
                v for k, v in p["costs"].items() if k.startswith(family + ":") and v is not None
            ]
            values.append(min(costs) if costs else None)
        fig.add_trace(
            go.Scatter(
                x=[p["value"] for p in points],
                y=values,
                name={
                    "own": "Own and rent extra",
                    "commit": "Reserve and rent extra",
                    "on_demand": "Rent as needed",
                }[family],
                mode="lines+markers",
                line=dict(color=COLORS[family], width=2, shape="linear"),
                marker_size=4,
                connectgaps=False,
                hovertemplate="%{x:.3g}<br>Discounted cost: %{y:$,.0f}<extra>%{fullData.name}</extra>",
            )
        )
    xlabel = {
        "demand": "Demand multiplier",
        "acquisition_cost_multiplier": "Acquisition-cost multiplier",
        "commitment_price_usd_node_hour": "Reserved price ($ per server-hour)",
    }[axis]
    return finish(fig, "Feasible cost at tested points", xlabel, "Present-value cost · USD", 350)


def capacity_chart(frame):
    monthly = frame.groupby("period")[
        ["demand_tokens", "baseline_tokens", "overflow_tokens", "unmet_tokens"]
    ].sum()
    fig = go.Figure()
    for field, label, color in [
        ("baseline_tokens", "Served by owned or reserved capacity", "#087F72"),
        ("overflow_tokens", "Served by on-demand rental", "#8799D0"),
    ]:
        fig.add_trace(go.Bar(x=monthly.index, y=monthly[field], name=label, marker_color=color))
    fig.add_trace(
        go.Scatter(
            x=monthly.index,
            y=monthly["demand_tokens"],
            name="Demand",
            line=dict(color="#162A3A", width=2),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=monthly.index,
            y=monthly["unmet_tokens"],
            name="Unmet demand",
            line=dict(color="#C04444", width=3, dash="dot"),
        )
    )
    fig.update_layout(barmode="stack")
    return finish(fig, "Delivered work and visible service gaps", "Month", "Output tokens")
