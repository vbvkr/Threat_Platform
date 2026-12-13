import pandas as pd
import plotly.express as px
import streamlit as st
from api import list_investigations, APIError
from components.soc import setup, distribution, chart, severity, global_shap, inspect_case
setup('Threat Intelligence','Compare observed categories, case risk and model feature impact.','threat')
try: records=list_investigations()
except APIError as exc: st.error(str(exc)); st.stop()
activity,explain=st.tabs(['Traffic & investigations','Global model explanations'])
with activity:
    breakdown={}
    for inv in records:
        for label,count in inv['breakdown'].items(): breakdown[label]=breakdown.get(label,0)+count
    distribution(breakdown)
    if records:
        frame=pd.DataFrame(records); frame['Risk level']=frame.risk_score.map(severity)
        chart(px.histogram(frame,x='Risk level',title='Risk-level distribution (investigations)'))
        total=sum(breakdown.values()); normal=breakdown.get('Normal Traffic',0)
        chart(px.pie(names=['Normal Traffic','Malicious'],values=[normal,total-normal],hole=.65,color_discrete_sequence=['#2dd4bf','#fb7185'],title='Normal versus malicious traffic'))
        frame['Date']=pd.to_datetime(frame.created_at).dt.date
        chart(px.bar(frame.groupby('Date').malicious_count.sum().reset_index(),x='Date',y='malicious_count',labels={'malicious_count':'Malicious flows'},title='Threat frequency by investigation date'))
        selected=st.selectbox('Inspect threat investigation',[i['id'] for i in records]); inspect_case(selected)
    else: st.info('Upload traffic to populate observed threat analytics.')
with explain: global_shap()
