
import html
import streamlit as st

COLORS = {
    "background": "#050708",
    "sidebar": "#080D10",
    "card": "#101619",
    "secondary": "#151D22",
    "border": "#26343B",
    "cyan": "#00E5F0",
    "cyan_secondary": "#00BFD0",
    "purple": "#7779FF",
    "critical": "#FF5B64",
    "warning": "#FFAA45",
    "safe": "#00D6A0",
    "text": "#F5F7FA",
    "muted": "#A7B0BA",
}


def render_html(content):
    """Render trusted project HTML inside Streamlit."""
    st.markdown(content, unsafe_allow_html=True)


def apply_theme():
    """Apply the global ThreatPlatform dark SOC theme."""

    st.markdown(
        """
        <style>
        [data-testid="stMetric"] { background: #101619; border: 1px solid #26343B; border-top: 2px solid #00BFD0; border-radius: 12px; padding: 18px; }

        :root {
            color-scheme: dark;
            --bg: #050708;
            --sidebar: #080D10;
            --card: #101619;
            --secondary: #151D22;
            --border: #26343B;
            --cyan: #00E5F0;
            --purple: #7779FF;
            --red: #FF5B64;
            --orange: #FFAA45;
            --green: #00D6A0;
            --text: #F5F7FA;
            --muted: #A7B0BA;
        }

        html, body, [data-testid="stAppViewContainer"],
        [data-testid="stApp"] {
            background: var(--bg) !important;
            color: var(--text) !important;
            font-family: 'Inter', sans-serif !important;
        }

        [data-testid="stHeader"] {
            background: var(--bg) !important;
            border-bottom: 1px solid var(--border) !important;
        }

        [data-testid="stToolbar"],
        [data-testid="stDeployButton"],
        [data-testid="stDecoration"],
        #MainMenu,
        footer {
            display: none !important;
        }

        [data-testid="stSidebar"] {
            background: var(--sidebar) !important;
            border-right: 1px solid var(--border) !important;
        }

        [data-testid="stSidebar"] > div {
            background: var(--sidebar) !important;
        }

        [data-testid="stSidebarNav"] {
            padding-top: 12px;
        }

        [data-testid="stSidebarNav"] a {
            color: var(--muted) !important;
            border-radius: 8px !important;
            margin: 4px 10px !important;
        }

        [data-testid="stSidebarNav"] a:hover {
            background: #142126 !important;
            color: var(--cyan) !important;
        }

        [data-testid="stSidebarNav"] a[aria-current="page"] {
            background: #102629 !important;
            color: var(--cyan) !important;
            border-left: 3px solid var(--cyan) !important;
        }

        .block-container {
            max-width: 1600px !important;
            padding: 2rem 3rem 3rem 3rem !important;
        }

        h1, h2, h3, h4, h5, h6 {
            color: var(--text) !important;
            font-family: 'Inter', sans-serif !important;
        }

        p, label, span, li {
            font-family: 'Inter', sans-serif;
        }

        [data-testid="stMarkdownContainer"] p {
            color: var(--muted);
        }

        [data-testid="stWidgetLabel"] p {
            color: var(--muted) !important;
        }

        input, textarea,
        [data-baseweb="select"] > div {
            background: var(--card) !important;
            color: var(--text) !important;
            border-color: var(--border) !important;
            border-radius: 9px !important;
        }

        .stButton > button,
        .stDownloadButton > button {
            background: #102126 !important;
            color: var(--cyan) !important;
            border: 1px solid #31505A !important;
            border-radius: 9px !important;
            font-weight: 600 !important;
        }

        .stButton > button:hover,
        .stDownloadButton > button:hover {
            background: #153138 !important;
            border-color: var(--cyan) !important;
            color: white !important;
        }

        [data-testid="stFileUploader"] {
            background: var(--card) !important;
            border: 1px dashed #31505A !important;
            border-radius: 12px !important;
            padding: 15px !important;
        }

        [data-testid="stMetric"] {
            background: var(--card) !important;
            border: 1px solid var(--border) !important;
            border-radius: 12px !important;
            padding: 18px !important;
        }

        [data-testid="stMetricLabel"] {
            color: var(--muted) !important;
        }

        [data-testid="stMetricValue"] {
            color: var(--text) !important;
        }

        [data-testid="stDataFrame"],
        [data-testid="stTable"] {
            border: 1px solid var(--border);
            border-radius: 10px;
        }

        hr {
            border-color: var(--border) !important;
        }

        a {
            color: var(--cyan) !important;
        }

        /* ThreatPlatform brand */
        .ts-brand {
            padding: 20px 5px;
            border-bottom: 1px solid var(--border);
            margin-bottom: 25px;
        }

        .ts-brand-name {
            font-size: 23px;
            font-weight: 800;
            color: white;
        }

        .ts-brand-name span {
            color: var(--cyan);
        }

        .ts-brand-subtitle {
            color: var(--muted);
            font-size: 9px;
            letter-spacing: 2px;
            margin-top: 7px;
        }

        .ts-section-label {
            color: #71818B;
            font-size: 10px;
            font-weight: 700;
            letter-spacing: 2px;
            margin: 22px 0 10px 0;
        }

        .ts-system-status {
            background: #0D171A;
            border: 1px solid #244047;
            padding: 14px;
            border-radius: 11px;
            margin-top: 24px;
        }

        .ts-online-dot {
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: var(--green);
            margin-right: 8px;
        }

        /* Page heading */
        .ts-page-header {
            display: flex;
            align-items: center;
            gap: 18px;
            margin: 10px 0 30px 0;
        }

        .ts-page-icon {
            width: 66px;
            height: 66px;
            display: flex;
            align-items: center;
            justify-content: center;
            background: #0B2023;
            border: 1px solid #006C75;
            border-radius: 13px;
            color: var(--cyan);
            font-size: 28px;
            flex-shrink: 0;
        }

        .ts-eyebrow {
            color: var(--cyan);
            font-size: 10px;
            font-weight: 800;
            letter-spacing: 2px;
            margin-bottom: 6px;
        }

        .ts-page-title {
            color: var(--text);
            font-size: 35px;
            font-weight: 800;
            margin: 0;
            line-height: 1.2;
        }

        .ts-page-subtitle {
            color: var(--muted);
            font-size: 14px;
            margin-top: 8px;
        }

        /* Metric cards */
        .ts-metric-card {
            background: var(--card);
            border: 1px solid var(--border);
            border-top: 2px solid var(--metric-accent, var(--cyan));
            border-radius: 13px;
            padding: 20px;
            min-height: 145px;
        }

        .ts-metric-title {
            color: var(--muted);
            font-size: 13px;
            font-weight: 600;
        }

        .ts-metric-value {
            color: var(--text);
            font-size: 32px;
            font-weight: 800;
            margin-top: 12px;
        }

        .ts-metric-description {
            color: var(--muted);
            font-size: 11px;
            margin-top: 5px;
        }

        .ts-panel {
            background: var(--card);
            border: 1px solid var(--border);
            border-radius: 13px;
            padding: 20px;
            margin-bottom: 20px;
        }

        .ts-panel-title {
            color: var(--text);
            font-size: 18px;
            font-weight: 700;
            margin-bottom: 15px;
        }

        @media(max-width: 900px) {
            .block-container {
                padding: 1.2rem !important;
            }

            .ts-page-title {
                font-size: 27px;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def page_header(
    title,
    subtitle="",
    eyebrow="THREAT INTELLIGENCE",
    icon="⌕",
):
    """Render a consistent page heading."""

    render_html(
        f"""
        <div class="ts-page-header">
            <div class="ts-page-icon">{html.escape(str(icon))}</div>
            <div>
                <div class="ts-eyebrow">
                    {html.escape(str(eyebrow))}
                </div>
                <h1 class="ts-page-title">
                    {html.escape(str(title))}
                </h1>
                <p class="ts-page-subtitle">
                    {html.escape(str(subtitle))}
                </p>
            </div>
        </div>
        """
    )


def metric_card(
    title,
    value,
    description="",
    accent="#00E5F0",
    icon="",
):
    """Render a reusable metric card."""

    allowed = [
        "#00E5F0",
        "#00BFD0",
        "#7779FF",
        "#FF5B64",
        "#FFAA45",
        "#00D6A0",
    ]

    if accent not in allowed:
        accent = COLORS["cyan"]

    render_html(
        f"""
        <div class="ts-metric-card"
             style="--metric-accent:{accent};">
            <div style="display:flex;align-items:center;gap:10px;">
                <span style="color:{accent};font-size:20px;">
                    {html.escape(str(icon))}
                </span>
                <div class="ts-metric-title">
                    {html.escape(str(title))}
                </div>
            </div>

            <div class="ts-metric-value">
                {html.escape(str(value))}
            </div>

            <div class="ts-metric-description">
                {html.escape(str(description))}
            </div>
        </div>
        """
    )


def section_title(title, description=None):
    """Render a section title."""

    st.markdown(f"### {title}")

    if description:
        st.caption(description)


def risk_badge(level):
    """Return an HTML risk badge."""

    value = str(level).strip().lower()

    classes = {
        "critical": "ts-risk-critical",
        "high": "ts-risk-high",
        "medium": "ts-risk-medium",
        "low": "ts-risk-low",
    }

    css_class = classes.get(value, "ts-risk-medium")

    return (
        f'<span class="ts-risk {css_class}">'
        f'{html.escape(value.title())}</span>'
    )
