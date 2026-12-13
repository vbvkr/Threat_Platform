import pandas as pd
import streamlit as st
from api import list_investigations, APIError, _request
from components.soc import setup, severity, inspect_case, PALETTE
setup('Investigation Center','Search cases, inspect retained measurements and explain individual predictions.','investigations')
try: records=list_investigations()
except APIError as exc: st.error(str(exc)); st.stop()
a,b,c=st.columns(3)
search=a.text_input('Search case ID or filename'); risk=b.selectbox('Risk level',['All','No Risk','Low','Medium','High','Critical']); threat=c.selectbox('Threat category',['All']+list(PALETTE))
filtered=[i for i in records if search.lower() in (str(i['id'])+' '+i['filename']).lower() and (risk=='All' or severity(i['risk_score'])==risk) and (threat=='All' or i['breakdown'].get(threat,0)>0)]
if not filtered: st.info('No investigations match these filters.'); st.stop()
frame=pd.DataFrame(filtered)
st.dataframe(frame[['id','filename','created_at','total_flows','malicious_count','risk_score']].rename(columns={'id':'Investigation ID','filename':'Dataset','created_at':'Created','total_flows':'Analysed flows','malicious_count':'Malicious flows','risk_score':'Risk score (%)'}),use_container_width=True,hide_index=True)
selected=st.selectbox('Open investigation',[i['id'] for i in filtered])
inspect_case(selected)
with st.expander('Delete investigation'):
    confirm=st.checkbox('Permanently delete this investigation and its retained flows')
    if st.button('Delete case',disabled=not confirm):
        try: _request('DELETE',f'/investigations/{selected}'); st.rerun()
        except APIError as exc: st.error(str(exc))
