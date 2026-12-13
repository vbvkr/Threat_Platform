"""Shared SOC UI: consistent category colours, summaries and explanations."""
import json
import requests
from pathlib import Path
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from components.charts import style_chart
from styles.theme import apply_theme, page_header
from components.sidebar import render_sidebar
from api import _request, APIError

ROOT=Path(__file__).resolve().parents[2]
PALETTE={'Normal Traffic':'#2dd4bf','DDoS':'#fb7185','DoS':'#f59e0b','Brute Force':'#a78bfa',
         'Port Scanning':'#38bdf8','Web Attacks':'#f472b6','Botnet':'#818cf8','Infiltration':'#facc15'}
NOTICE='Synthetic-data research model. Performance does not establish real-world detection effectiveness. Confidence is not verified accuracy.'

def setup(title,subtitle,active):
    st.set_page_config(page_title=title+' | ThreatPlatform',page_icon='T',layout='wide')
    apply_theme(); render_sidebar(active)
    page_header(title,subtitle,'THREATPLATFORM / SECURITY OPERATIONS')

def chart(fig,key=None,height=380):
    style_chart(fig,height); st.plotly_chart(fig,use_container_width=True,key=key)

def distribution(breakdown,title='Threat category distribution'):
    frame=pd.DataFrame(list(breakdown.items()),columns=['Threat category','Flows'])
    if frame.empty: st.info('No traffic has been analysed yet.'); return
    chart(px.bar(frame,x='Threat category',y='Flows',color='Threat category',color_discrete_map=PALETTE,title=title))

def severity(score):
    return 'Critical' if score>=80 else 'High' if score>=60 else 'Medium' if score>=35 else 'Low' if score>0 else 'No Risk'

def overview(inv):
    total=int(inv.get('total_flows',0)); malicious=int(inv.get('malicious_count',0)); score=float(inv.get('risk_score',0))
    cols=st.columns(5)
    for col,label,value in zip(cols,['Analysed flows','Malicious predictions','Normal traffic','Malicious share','Risk level'],[f'{total:,}',f'{malicious:,}',f'{total-malicious:,}',f'{score:.1f}%',severity(score)]): col.metric(label,value)
    st.caption('Risk is a heuristic based on malicious share: Low >0%, Medium ≥35%, High ≥60%, Critical ≥80%.')

def explanation_panel(result):
    a,b=st.columns(2); a.metric('Predicted category',result['prediction']); b.metric('Prediction confidence',f"{result['confidence']:.1%}")
    if result.get('recomputed_with_current_model'): st.warning('Explanation recomputed with the current model; the stored prediction used an earlier model.')
    frame=pd.DataFrame(result['features'])
    chart(px.bar(frame.head(14).iloc[::-1],x='SHAP contribution',y='Feature',orientation='h',color='Direction',
                 color_discrete_map={'Towards':'#2dd4bf','Away':'#fb7185'},title='Features pushing towards or away from the predicted class'),height=480)
    selected=frame.head(12)
    remainder=frame.iloc[12:]['SHAP contribution'].sum()
    fig=go.Figure(go.Waterfall(x=['Baseline']+selected.Feature.tolist()+['Other features','Model output'],
        y=[result['base_value']]+selected['SHAP contribution'].tolist()+[remainder,0],
        measure=['absolute']+['relative']*(len(selected)+1)+['total'],increasing={'marker':{'color':'#2dd4bf'}},decreasing={'marker':{'color':'#fb7185'}}))
    fig.update_layout(title='SHAP waterfall ('+result['units']+')',xaxis_tickangle=-45)
    chart(fig,height=500)
    st.dataframe(frame,use_container_width=True,hide_index=True)
    st.caption(f"SHAP output space: {result['units']}. Baseline {result['base_value']:.4f}; explained output {result['output_value']:.4f}. Correlated flow features can share attribution; explanations are not causal evidence.")

def inspect_case(inv_id):
    try:
        initial=_request('GET',f'/investigations/{inv_id}')
        inv=initial['investigation']; overview(inv); distribution(inv.get('breakdown',{}),title=f'Investigation #{inv_id}: category breakdown')
        st.caption(f"Investigation #{inv_id} · Created {inv.get('created_at','Unknown')} · {inv.get('filename','')}")
        analysis = inv.get('analysis_summary', {})
        if analysis.get('risk_distribution'):
            risk_frame = pd.DataFrame(list(analysis['risk_distribution'].items()), columns=['Risk level', 'Flows'])
            chart(px.bar(risk_frame, x='Risk level', y='Flows', color='Risk level', title='Flow risk-level distribution (triage heuristic)',
                         color_discrete_map={'Critical':'#fb7185','High':'#f59e0b','Medium':'#facc15','Low':'#38bdf8','No Risk':'#2dd4bf'}))
            st.caption(analysis['risk_method'])
        if analysis.get('feature_means'):
            with st.expander('Compare network characteristics across predicted categories'):
                means = pd.DataFrame(analysis['feature_means']).T
                feature = st.selectbox('Network characteristic', means.columns.tolist())
                compare = means[[feature]].reset_index().rename(columns={'index':'Threat category'})
                chart(px.bar(compare, x='Threat category', y=feature, color='Threat category', color_discrete_map=PALETTE, title='Mean ' + feature))
                st.caption('Means cover all retained measurements in this complete upload; missing measurements are excluded.')
        category=st.selectbox('Filter flow category',['All']+list(PALETTE))
        size=st.selectbox('Rows per page',[25,50,100],index=1)
        # Query filtered count before bounding the page selector.
        first=_request('GET',f'/investigations/{inv_id}',params={'limit':size,'category':'' if category=='All' else category})
        pages=max(1,(first['filtered_count']+size-1)//size)
        page=st.number_input('Page',min_value=1,max_value=pages,value=1,key=f'page_{inv_id}_{category}_{size}')
        detail=first if page==1 else _request('GET',f'/investigations/{inv_id}',params={'limit':size,'offset':(page-1)*size,'category':'' if category=='All' else category})
        flows=detail['flows']; st.caption(f"{first['filtered_count']:,} matching stored flows · Page {page} of {pages}. Summary above covers the complete investigation.")
        if flows:
            st.dataframe(pd.DataFrame(flows)[['row','prediction','confidence']].rename(columns={'row':'CSV row (zero-based)','prediction':'Threat category','confidence':'Confidence'}),use_container_width=True,hide_index=True)
            chosen=st.selectbox('Inspect an individual flow',range(len(flows)),format_func=lambda i:f"Row {flows[i]['row']} · {flows[i]['prediction']}")
            flow=flows[chosen]
            if flow.get('features'):
                with st.expander('Network-flow measurements'):
                    st.dataframe(pd.DataFrame(list(flow['features'].items()),columns=['Feature','Value']),hide_index=True,use_container_width=True)
                if st.button('Explain selected flow',type='primary'):
                    with st.spinner('Calculating predicted-class SHAP contributions…'):
                        explanation_panel(_request('GET',f"/investigations/{inv_id}/flows/{flow['id']}/explanation"))
            else: st.info('Legacy flow: original measurements were not retained. Upload its CSV again to enable explanations.')
        from api import API_BASE_URL
        if st.button('Prepare complete CSV export'):
            response=requests.get(f'{API_BASE_URL}/api/investigations/{inv_id}/export',timeout=120)
            response.raise_for_status(); st.download_button('Download CSV',response.content,f'investigation_{inv_id}.csv','text/csv')
    except (APIError,requests.RequestException) as exc: st.error(str(exc))

def global_shap():
    folder=ROOT/'ml/results'
    if not (folder/'shap_importance.csv').exists(): st.info('SHAP analysis is not yet available.'); return
    rank=pd.read_csv(folder/'shap_importance.csv'); meta=json.loads((folder/'shap_metadata.json').read_text())
    st.caption(f"{meta['model_name']} · {meta['sample_count']} held-out flows · output space: {meta['units']}")
    chart(px.bar(rank.head(16).iloc[::-1],x='Mean absolute SHAP',y='Feature',orientation='h',title='Global SHAP feature impact'))
    chart(px.imshow(rank.set_index('Feature')[list(PALETTE)],aspect='auto',color_continuous_scale='Teal',labels={'x':'Threat category','y':'Feature','color':'Mean |SHAP|'},title='Feature impact across all eight classes'),height=700)
    for filename,label in [('shap_summary.png','Summary beeswarm'),('shap_dependence.png','Feature dependence'),('shap_waterfall.png','Held-out example waterfall')]:
        with st.expander(label): st.image(str(folder/filename),use_container_width=True)
    st.caption('The beeswarm and dependence plots explain '+meta['summary_class']+'. Individual flow panels always explain their own predicted class.')
