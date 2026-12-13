
"""
THREATPLATFORM
Data Tables and Search
"""

import pandas as pd
import streamlit as st


def render_investigation_table(investigations):

    if not investigations:
        st.info("No investigation records found.")
        return

    df = pd.DataFrame(investigations)

    preferred = [
        "id",
        "filename",
        "created_at",
        "total_flows",
        "malicious_count",
        "risk_score",
    ]

    columns = [
        column for column in preferred
        if column in df.columns
    ]

    if not columns:
        st.warning("The backend returned no recognised investigation fields.")
        return

    display_df = df[columns].copy()

    search = st.text_input(
        "Search investigation records",
        placeholder="Search by ID or dataset filename...",
        key="investigation_table_search",
    )

    if search.strip():

        mask = display_df.astype(str).apply(
            lambda column: column.str.contains(
                search,
                case=False,
                na=False,
            )
        ).any(axis=1)

        display_df = display_df[mask]

    st.caption(f"{len(display_df)} matching records")

    st.dataframe(
        display_df,
        use_container_width=True,
        hide_index=True,
    )

    st.download_button(
        "Export investigation history CSV",
        data=display_df.to_csv(index=False).encode("utf-8"),
        file_name="threatscope_investigations.csv",
        mime="text/csv",
    )


def render_flow_table(flows, key="flow_table"):

    if not flows:
        st.info("No individual flow records are available.")
        return

    df = pd.DataFrame(flows)

    search = st.text_input(
        "Search flow predictions",
        placeholder="Search prediction category...",
        key=f"{key}_search",
    )

    if search.strip():

        mask = df.astype(str).apply(
            lambda column: column.str.contains(
                search,
                case=False,
                na=False,
            )
        ).any(axis=1)

        df = df[mask]

    if "prediction" in df.columns:

        categories = sorted(
            df["prediction"].dropna().astype(str).unique().tolist()
        )

        selected = st.multiselect(
            "Filter prediction categories",
            categories,
            default=categories,
            key=f"{key}_categories",
        )

        df = df[
            df["prediction"].astype(str).isin(selected)
        ]

    st.caption(f"{len(df)} matching flow records")

    st.dataframe(
        df,
        use_container_width=True,
        hide_index=True,
    )

    st.download_button(
        "Export flow predictions CSV",
        data=df.to_csv(index=False).encode("utf-8"),
        file_name="threatscope_flow_predictions.csv",
        mime="text/csv",
        key=f"{key}_download",
    )
