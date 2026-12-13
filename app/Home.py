import pandas as pd
import streamlit as st
from api import list_investigations, APIError, _request
from components.soc import setup, overview, distribution, chart, severity, NOTICE
import plotly.express as px
setup('Command Center','Network activity, investigation priorities and deployed model status.','home')
try:
    investigations=list_investigations(); model=_request('GET','/prediction/model-info')
except APIError as exc: st.error(str(exc)); st.stop()
total=sum(i['total_flows'] for i in investigations); malicious=sum(i['malicious_count'] for i in investigations)
overview({'total_flows':total,'malicious_count':malicious,'risk_score':100*malicious/total if total else 0})
a,b,c=st.columns(3); a.metric('Investigations',len(investigations)); b.metric('High-risk investigations',sum(i['risk_score']>=60 for i in investigations)); c.metric('Deployed model',model['model_name'])
st.caption(NOTICE)
breakdown={}
for inv in investigations:
    for label,count in inv['breakdown'].items(): breakdown[label]=breakdown.get(label,0)+count
distribution(breakdown)
if investigations:
    frame=pd.DataFrame(investigations); frame['Date']=pd.to_datetime(frame.created_at).dt.date
    activity=frame.groupby('Date')[['total_flows','malicious_count']].sum().reset_index().rename(columns={'total_flows':'Analysed flows','malicious_count':'Malicious flows'})
    chart(px.line(activity,x='Date',y=['Analysed flows','Malicious flows'],markers=True,title='Recent threat activity by upload date',color_discrete_sequence=['#38bdf8','#fb7185']))
    st.subheader('Recent investigations')
    st.dataframe(frame[['id','filename','created_at','total_flows','malicious_count','risk_score']].head(10).rename(columns={'id':'Investigation ID','filename':'Dataset','created_at':'Created','total_flows':'Analysed flows','malicious_count':'Malicious flows','risk_score':'Risk score (%)'}),hide_index=True,use_container_width=True)
else: st.info('Upload a CSV to start your first investigation.')
