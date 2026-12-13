
"""
THREATPLATFORM
Dashboard KPI Components
"""


def safe_number(value, default=0):
    try:
        if value is None:
            return default

        number = float(value)

        if number != number:
            return default

        return number

    except (TypeError, ValueError):
        return default


def calculate_summary(investigations):

    total_investigations = len(investigations)

    total_flows = 0
    malicious_flows = 0
    risks = []
    high_risk = 0

    for item in investigations:

        if not isinstance(item, dict):
            continue

        total_flows += int(
            safe_number(item.get("total_flows"))
        )

        malicious_flows += int(
            safe_number(item.get("malicious_count"))
        )

        risk = item.get("risk_score")

        if risk is not None:
            risk = safe_number(risk)
            risks.append(risk)

            if risk >= 70:
                high_risk += 1

    benign_flows = max(
        total_flows - malicious_flows,
        0,
    )

    average_risk = (
        sum(risks) / len(risks)
        if risks else None
    )

    return {
        "investigations": total_investigations,
        "total_flows": total_flows,
        "malicious_flows": malicious_flows,
        "benign_flows": benign_flows,
        "average_risk": average_risk,
        "high_risk": high_risk,
    }


def render_metric_cards(summary):

    import streamlit as st

    columns = st.columns(4)

    cards = [
        (
            "INVESTIGATIONS",
            f'{summary["investigations"]:,}',
        ),
        (
            "FLOWS ANALYSED",
            f'{summary["total_flows"]:,}',
        ),
        (
            "MALICIOUS PREDICTIONS",
            f'{summary["malicious_flows"]:,}',
        ),
        (
            "AVERAGE RISK",
            (
                f'{summary["average_risk"]:.1f}%'
                if summary["average_risk"] is not None
                else "N/A"
            ),
        ),
    ]

    for column, (label, value) in zip(columns, cards):

        with column:
            st.metric(
                label,
                value,
            )


def render_secondary_metrics(summary):

    import streamlit as st

    first, second, third = st.columns(3)

    first.metric(
        "Benign predictions",
        f'{summary["benign_flows"]:,}',
    )

    second.metric(
        "High-risk investigations",
        f'{summary["high_risk"]:,}',
    )

    third.metric(
        "Stored investigations",
        f'{summary["investigations"]:,}',
    )
