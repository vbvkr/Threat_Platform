"""
ThreatPlatform UI Components Package.

Contains reusable frontend components:
- Charts
- Metrics
- Sidebar navigation
- Data tables
"""

from .metrics import (
    calculate_summary,
    render_metric_cards,
    render_secondary_metrics,
)

from .sidebar import render_sidebar

from .tables import (
    render_investigation_table,
    render_flow_table,
)

__all__ = [
    "calculate_summary",
    "render_metric_cards",
    "render_secondary_metrics",
    "render_sidebar",
    "render_investigation_table",
    "render_flow_table",
]