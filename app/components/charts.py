
"""
THREATPLATFORM
Interactive Plotly Charts
"""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st


BACKGROUND = "#050505"
SURFACE = "#111111"
BORDER = "#262626"
CYAN = "#00D4FF"
PURPLE = "#8B5CF6"
RED = "#FF4545"
GREEN = "#22C55E"
TEXT = "#F5F5F5"
MUTED = "#A1A1AA"


def safe_number(value):

    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def style_chart(fig, height=350):

    fig.update_layout(
        height=height,
        paper_bgcolor=BACKGROUND,
        plot_bgcolor=BACKGROUND,
        font=dict(
            family="Inter",
            color=TEXT,
            size=12,
        ),
        margin=dict(
            l=15,
            r=15,
            t=45,
            b=15,
        ),
        hoverlabel=dict(
            bgcolor=SURFACE,
            bordercolor=BORDER,
            font_color=TEXT,
        ),
    )

    fig.update_xaxes(
        gridcolor=BORDER,
        zerolinecolor=BORDER,
        tickfont=dict(color=MUTED),
    )

    fig.update_yaxes(
        gridcolor=BORDER,
        zerolinecolor=BORDER,
        tickfont=dict(color=MUTED),
    )

    return fig


def render_threat_distribution(investigations):

    st.markdown("### Traffic classification")

    total = 0
    malicious = 0

    for item in investigations:

        if not isinstance(item, dict):
            continue

        total += int(
            safe_number(item.get("total_flows"))
        )

        malicious += int(
            safe_number(item.get("malicious_count"))
        )

    benign = max(total - malicious, 0)

    if total == 0:
        st.info("Traffic classification will appear after analysis.")
        return

    df = pd.DataFrame({
        "Traffic": [
            "Malicious predictions",
            "Benign predictions",
        ],
        "Flows": [
            malicious,
            benign,
        ],
    })

    fig = px.pie(
        df,
        names="Traffic",
        values="Flows",
        hole=0.70,
        color="Traffic",
        color_discrete_map={
            "Malicious predictions": RED,
            "Benign predictions": GREEN,
        },
    )

    fig.update_traces(
        textposition="inside",
        textinfo="percent",
        marker=dict(
            line=dict(
                color=BACKGROUND,
                width=3,
            )
        ),
        hovertemplate=(
            "<b>%{label}</b><br>"
            "Flows: %{value:,}<br>"
            "Share: %{percent}"
            "<extra></extra>"
        ),
    )

    style_chart(fig, 370)

    fig.update_layout(
        showlegend=True,
        annotations=[
            dict(
                text=f"<b>{total:,}</b><br><sup>Flows</sup>",
                x=0.5,
                y=0.5,
                font=dict(
                    size=22,
                    color=TEXT,
                ),
                showarrow=False,
            )
        ],
    )

    st.plotly_chart(
        fig,
        use_container_width=True,
        config={"displayModeBar": False},
    )


def render_risk_history(investigations):

    st.markdown("### Investigation risk history")

    records = []

    for item in investigations:

        if not isinstance(item, dict):
            continue

        risk = item.get("risk_score")

        if risk is None:
            continue

        records.append({
            "Investigation": str(item.get("id", "Unknown")),
            "Date": item.get("created_at"),
            "Risk": safe_number(risk),
        })

    if not records:
        st.info("No investigation risk scores are available yet.")
        return

    df = pd.DataFrame(records)

    df["Parsed date"] = pd.to_datetime(
        df["Date"],
        errors="coerce",
    )

    if df["Parsed date"].notna().all():
        df = df.sort_values("Parsed date")
        x_values = df["Parsed date"]
        x_title = "Investigation date"
    else:
        x_values = df["Investigation"]
        x_title = "Investigation ID"

    fig = go.Figure()

    fig.add_trace(
        go.Scatter(
            x=x_values,
            y=df["Risk"],
            mode="lines+markers",
            name="Risk score",
            line=dict(
                color=PURPLE,
                width=3,
            ),
            marker=dict(
                color=CYAN,
                size=8,
            ),
            hovertemplate=(
                "Investigation: %{x}<br>"
                "Risk: %{y:.1f}%"
                "<extra></extra>"
            ),
        )
    )

    style_chart(fig, 370)

    fig.update_layout(
        xaxis_title=x_title,
        yaxis_title="Risk score",
        showlegend=False,
    )

    fig.update_yaxes(
        range=[0, 100],
        ticksuffix="%",
    )

    st.plotly_chart(
        fig,
        use_container_width=True,
        config={"displayModeBar": False},
    )


def render_attack_category_chart(flows):

    st.markdown("### Attack category distribution")

    if not flows:
        st.info("No individual flow predictions are available.")
        return

    df = pd.DataFrame(flows)

    if "prediction" not in df.columns:
        st.info("Prediction categories were not returned by the backend.")
        return

    counts = (
        df["prediction"]
        .astype(str)
        .value_counts()
        .rename_axis("Category")
        .reset_index(name="Flows")
    )

    counts = counts.sort_values(
        "Flows",
        ascending=True,
    )

    fig = px.bar(
        counts,
        x="Flows",
        y="Category",
        orientation="h",
        color="Flows",
        color_continuous_scale=[
            "#173344",
            CYAN,
            PURPLE,
        ],
    )

    style_chart(
        fig,
        max(300, len(counts) * 45),
    )

    fig.update_layout(
        xaxis_title="Number of flows",
        yaxis_title="",
        coloraxis_showscale=False,
    )

    st.plotly_chart(
        fig,
        use_container_width=True,
        config={"displayModeBar": False},
    )
