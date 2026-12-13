import requests
import streamlit as st
from api import list_investigations, APIError, API_BASE_URL
from components.soc import setup, overview, distribution, NOTICE
setup('Investigation Reports','Review a complete case summary and export a presentation-ready PDF.','reports')
try: records=list_investigations()
except APIError as exc: st.error(str(exc)); st.stop()
if not records: st.info('Create an investigation before generating a report.'); st.stop()
selected=st.selectbox('Investigation',range(len(records)),format_func=lambda i:f"#{records[i]['id']} · {records[i]['filename']}")
inv=records[selected]; overview(inv); distribution(inv['breakdown']); st.caption(NOTICE)
if st.button('Generate PDF report',type='primary'):
    try:
        with st.spinner('Building report with evidence and explanations…'):
            response=requests.get(f"{API_BASE_URL}/api/reports/{inv['id']}/pdf",timeout=120); response.raise_for_status()
        st.download_button('Download investigation report',response.content,f"ThreatPlatform_Investigation_{inv['id']}.pdf",'application/pdf')
    except requests.RequestException as exc: st.error(f'Report generation failed: {exc}')
