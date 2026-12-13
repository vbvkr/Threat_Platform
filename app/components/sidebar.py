
"""
THREATPLATFORM
Professional SOC Dashboard — Sidebar Navigation

Features:
- ThreatPlatform branding
- Custom navigation
- Active page indicator
- System status panel
- Model information
- Consistent navigation across pages
"""

import streamlit as st
from pathlib import Path


# ============================================================
# CONFIGURATION
# ============================================================

APP_ROOT = Path(__file__).resolve().parents[1]

NAVIGATION = [
    {
        "section": "MAIN",
        "items": [
            {
                "label": "Command Center",
                "icon": "▦",
                "page": "Home.py",
                "key": "home",
            },
            {
                "label": "Dataset Upload",
                "icon": "⇧",
                "page": "pages/1_Upload.py",
                "key": "upload",
            },
            {
                "label": "Threat Analysis",
                "icon": "⬡",
                "page": "pages/3_Threat_Analysis.py",
                "key": "threat",
            },
            {
                "label": "Investigation Center",
                "icon": "⌕",
                "page": "pages/2_Investigations.py",
                "key": "investigations",
            },
            {
                "label": "ML Performance",
                "icon": "▥",
                "page": "pages/4_ML_Performance.py",
                "key": "performance",
            },
            {
                "label": "Reports",
                "icon": "▤",
                "page": "pages/5_Reports.py",
                "key": "reports",
            },
        ],
    },
    {
        "section": "SYSTEM",
        "items": [
            {
                "label": "Settings",
                "icon": "⚙",
                "page": None,
                "key": "settings",
            },
            {
                "label": "About ThreatPlatform",
                "icon": "ⓘ",
                "page": None,
                "key": "about",
            },
        ],
    },
]


# ============================================================
# SIDEBAR STYLING
# ============================================================

def _sidebar_css():
    st.markdown(
        """
        <style>

        /* Hide Streamlit's automatic page navigation.
           We use our own navigation below. */

        [data-testid="stSidebarNav"] {
            display: none !important;
        }

        section[data-testid="stSidebar"] {
            background: #080D10 !important;
            border-right: 1px solid #26343B !important;
            min-width: 275px !important;
            max-width: 275px !important;
        }

        section[data-testid="stSidebar"] > div {
            background: #080D10 !important;
            padding-top: 1.2rem;
        }

        .ts-brand {
            padding: 15px 7px 25px 7px;
            border-bottom: 1px solid #26343B;
            margin-bottom: 27px;
        }

        .ts-brand-name {
            font-size: 23px;
            font-weight: 800;
            letter-spacing: -0.8px;
            color: #F5F7FA;
            white-space: nowrap;
        }

        .ts-brand-accent {
            color: #00E5F0;
        }

        .ts-brand-subtitle {
            color: #A7B0BA;
            font-size: 9px;
            letter-spacing: 2px;
            margin-top: 5px;
            font-weight: 600;
        }

        .ts-section-label {
            font-size: 10px;
            font-weight: 700;
            color: #788791;
            letter-spacing: 2px;
            margin: 22px 0 12px 4px;
        }

        .ts-nav-item {
            display: flex;
            align-items: center;
            gap: 13px;
            padding: 12px 13px;
            margin: 5px 0;
            border-radius: 9px;
            color: #C9D2D8;
            text-decoration: none;
            font-size: 14px;
            font-weight: 550;
            border: 1px solid transparent;
            transition: background 0.12s ease,
                        border-color 0.12s ease,
                        color 0.12s ease;
        }

        .ts-nav-icon {
            font-size: 18px;
            width: 22px;
            text-align: center;
            color: #A7B0BA;
        }

        .ts-nav-item:hover {
            background: #111B20;
            color: #FFFFFF;
            border-color: #26343B;
        }

        .ts-sidebar-divider {
            height: 1px;
            background: #26343B;
            margin: 22px 0;
        }

        .ts-status-card {
            background: #101619;
            border: 1px solid #26343B;
            border-radius: 11px;
            padding: 15px;
            margin-top: 35px;
        }

        .ts-status-title {
            color: #F5F7FA;
            font-size: 13px;
            font-weight: 650;
        }

        .ts-status-detail {
            color: #A7B0BA;
            font-size: 11px;
            margin-top: 6px;
        }

        .ts-status-dot {
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #00D6A0;
            margin-right: 8px;
        }

        </style>
        """,
        unsafe_allow_html=True,
    )


# ============================================================
# NAVIGATION
# ============================================================

def _render_navigation(active_page: str):
    for group in NAVIGATION:

        st.markdown(
            f'<div class="ts-section-label">{group["section"]}</div>',
            unsafe_allow_html=True,
        )

        for item in group["items"]:

            if item["page"] is not None:
                page_path = str(APP_ROOT / item["page"])

                st.page_link(
                    page_path,
                    label=f'{item["icon"]}   {item["label"]}',
                    use_container_width=True,
                )

            else:
                # Settings and About are informational placeholders.
                # They are deliberately not presented as working navigation.
                if item["key"] == "settings":
                    with st.expander("Settings"):
                        st.caption(
                            "CSV uploads: 50 MB / 20,000 rows maximum. Risk uses the predicted malicious share. API location is configured with THREATSCOPE_API_URL."
                        )

                elif item["key"] == "about":
                    with st.expander("About ThreatPlatform"):
                        st.caption(
                            "ThreatPlatform — AI-Based Network "
                            "Threat Detection and Investigation."
                        )


# ============================================================
# SIDEBAR ENTRY POINT
# ============================================================

def render_sidebar(
    active_page: str = "home",
    model_name: str = "Random Forest",
    backend_online: bool = True,
):
    """
    Render the shared ThreatPlatform sidebar.

    Parameters
    ----------
    active_page:
        Current page key.

    model_name:
        Name of the loaded prediction model.

    backend_online:
        Current backend connectivity state.
    """

    from api import _request, APIError
    import html
    try:
        info = _request("GET", "/prediction/model-info")
        model_name = info["model_name"]
        backend_online = True
    except APIError:
        model_name = "Unavailable"
        backend_online = False
    model_name = html.escape(model_name)
    _sidebar_css()

    with st.sidebar:

        # Branding
        st.markdown(
            """
            <div class="ts-brand">
                <div class="ts-brand-name">
                    THREAT<span class="ts-brand-accent">SCOPE</span>
                </div>
                <div class="ts-brand-subtitle">
                    NETWORK THREAT INTELLIGENCE
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Navigation
        _render_navigation(active_page)

        # Divider
        st.markdown(
            '<div class="ts-sidebar-divider"></div>',
            unsafe_allow_html=True,
        )

        # System status
        if backend_online:
            status_text = "Analysis Engine Online"
            status_color = "#00D6A0"
        else:
            status_text = "Backend Offline"
            status_color = "#FF5B64"

        st.markdown(
            f"""
            <div class="ts-status-card">
                <div class="ts-status-title">
                    <span class="ts-status-dot"
                    style="background:{status_color};"></span>
                    {status_text}
                </div>
                <div class="ts-status-detail">
                    Model: {model_name}
                </div>
                <div class="ts-status-detail">
                    ThreatPlatform Security Platform
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
