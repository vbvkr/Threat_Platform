import json
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from components.soc import setup, chart, global_shap, ROOT, NOTICE, distribution, explanation_panel, PALETTE
setup('Model Intelligence','Held-out evaluation, training-only model selection and explainable predictions.','performance')
path=ROOT/'ml/results/model_evaluation.json'
if not path.exists():
    st.info('No completed evaluation. Run python -m ml.train.'); st.stop()
e=json.loads(path.read_text()); df=pd.DataFrame(e['comparison_results']); selected=e['selected_model']; row=df.set_index('Model').loc[selected]
st.caption(NOTICE)
st.success(f"Deployment model: {selected} · Evaluation complete · Selected by training CV macro F1")
cols=st.columns(6)
for col,label,value in zip(cols,['Test accuracy','Macro precision','Macro recall','Macro F1','Threat classes','Training samples'],[f"{row['Accuracy']:.2%}",f"{row['Precision']:.2%}",f"{row['Recall']:.2%}",f"{row['Macro F1']:.2%}",len(e['classes']),f"{e['training_samples']:,}"]): col.metric(label,value)
st.caption(f"Untouched test set: {e['testing_samples']:,} flows. Highest test accuracy (descriptive only): {df.loc[df.Accuracy.idxmax(),'Model']}. {e['selection']}.")
comparison,diagnostics,explain,data=st.tabs(['Model comparison','Class diagnostics','Explainable AI','Dataset & provenance'])
with comparison:
    fig=px.bar(df,x='Model',y='Accuracy',text=df.Accuracy.map(lambda x:f'{x:.2%}'),color=df.Model.eq(selected).map({True:'Deployment model',False:'Comparison model'}),color_discrete_map={'Deployment model':'#2dd4bf','Comparison model':'#337b92'},title='Held-out test accuracy')
    fig.update_yaxes(tickformat='.0%',range=[0,1]); chart(fig)
    melted=df.melt(id_vars='Model',value_vars=['Precision','Recall','Macro F1'],var_name='Metric',value_name='Score')
    fig=px.bar(melted,x='Model',y='Score',color='Metric',barmode='group',color_discrete_sequence=['#2dd4bf','#38bdf8','#a78bfa'],title='Macro precision, recall and F1'); fig.update_yaxes(tickformat='.0%'); chart(fig)
    a,b=st.columns(2)
    with a: chart(px.bar(df,x='Model',y='Training seconds',title='Final training time (CV excluded)'))
    with b: chart(px.bar(df,x='Model',y='Prediction seconds',title='Test batch prediction + probability time'))
    st.dataframe(df.style.format({c:'{:.4f}' for c in df.columns if c!='Model'}),hide_index=True,use_container_width=True)
    st.download_button('Download comparison CSV',df.to_csv(index=False),'model_comparison.csv','text/csv')
with diagnostics:
    name=st.selectbox('Inspect model',df.Model.tolist(),index=df.Model.tolist().index(selected)); d=e['detailed_results'][name]
    chart(px.imshow(d['confusion_matrix'],x=e['classes'],y=e['classes'],text_auto=True,aspect='auto',color_continuous_scale='Teal',labels={'x':'Predicted category','y':'Actual category','color':'Flows'},title='Held-out confusion matrix'),height=560)
    report=pd.DataFrame(d['classification_report']).T.loc[e['classes']]
    st.dataframe(report.style.format({'precision':'{:.2%}','recall':'{:.2%}','f1-score':'{:.2%}','support':'{:.0f}'}),use_container_width=True)
    for kind,title,xlabel,ylabel in [('roc','One-vs-rest ROC curves','False positive rate','True positive rate'),('pr','Precision-recall curves','Recall','Precision')]:
        fig=go.Figure()
        for label,curve in d['curves'][kind].items():
            suffix=f" · AUC {curve['auc']:.3f}" if 'auc' in curve else f" · AP {curve['average_precision']:.3f}" if 'average_precision' in curve else ''
            fig.add_trace(go.Scatter(x=curve['x'],y=curve['y'],mode='lines',name=label+suffix,line={'color':PALETTE.get(label,'#e2e8f0'),'dash':'dash' if 'average' in label else 'solid'}))
        fig.update_layout(title=title,xaxis_title=xlabel,yaxis_title=ylabel); chart(fig,height=500)
with explain:
    global_shap()
    with st.expander('Explain an individual held-out flow'):
        sample_path = ROOT/'ml/results/shap_sample.csv'
        if sample_path.exists():
            sample = pd.read_csv(sample_path)
            index = st.number_input('Held-out sample index', min_value=0, max_value=len(sample)-1, value=0)
            st.dataframe(sample.iloc[[index]], use_container_width=True, hide_index=True)
            if st.button('Calculate individual SHAP explanation'):
                from api import _request, APIError
                try:
                    with st.spinner('Explaining the predicted category?'):
                        explanation_panel(_request('POST', '/prediction/explain', json={'features':sample.iloc[index].to_dict()}))
                except APIError as exc: st.error(str(exc))
    st.caption('Use Investigation Center or Upload to explain any retained individual flow.')
with data:
    summary=json.loads((ROOT/'datasets/dataset_summary.json').read_text()); distribution(summary['class_distribution'],'Synthetic training dataset: class balance')
    st.dataframe(pd.DataFrame(summary['statistics']).T,use_container_width=True)
    st.caption(f"Validation: {summary['rows']:,} rows · {summary['features']} numerical features · {summary['missing_values']} missing values · {summary['duplicate_records']} duplicates.")
    st.warning('Flow metadata cannot reliably identify SQL injection or XSS. Web Attacks labels represent simulated aggregate behaviour, not verified payload attacks.')
