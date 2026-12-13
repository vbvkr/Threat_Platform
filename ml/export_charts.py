"""Export portable interactive evaluation charts from computed results."""
import json
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from ml.generate_dataset import ROOT

def export():
    folder=ROOT/'ml/results'; e=json.loads((folder/'model_evaluation.json').read_text()); df=pd.DataFrame(e['comparison_results'])
    def save(fig,name):
        fig.update_layout(template='plotly_dark',paper_bgcolor='#050708',plot_bgcolor='#050708',colorway=['#2dd4bf','#38bdf8','#a78bfa','#fb7185'])
        fig.write_html(folder/(name+'.html'),include_plotlyjs=True)
    fig=px.bar(df,x='Model',y='Accuracy',text=df.Accuracy.map(lambda x:f'{x:.2%}'),color=df.Model.eq(e['selected_model']).map({True:'Selected',False:'Compared'}),title='Synthetic held-out test accuracy'); fig.update_yaxes(tickformat='.0%'); save(fig,'accuracy_comparison')
    melted=df.melt(id_vars='Model',value_vars=['Precision','Recall','Macro F1'],var_name='Metric',value_name='Score')
    save(px.bar(melted,x='Model',y='Score',color='Metric',barmode='group',title='Macro metrics'),'precision_recall_f1')
    for col,name in [('Training seconds','training_time'),('Prediction seconds','prediction_time')]: save(px.bar(df,x='Model',y=col),name)
    counts=pd.read_csv(ROOT/'datasets/class_distribution.csv'); save(px.bar(counts,x='Label',y='Records'),'class_distribution')
    d=e['detailed_results'][e['selected_model']]
    save(px.imshow(d['confusion_matrix'],x=e['classes'],y=e['classes'],text_auto=True,labels={'x':'Predicted','y':'Actual'},title=e['selected_model']+' confusion matrix'),'confusion_matrix')
    for kind,x,y in [('roc','False positive rate','True positive rate'),('pr','Recall','Precision')]:
        fig=go.Figure()
        for label,curve in d['curves'][kind].items(): fig.add_trace(go.Scatter(x=curve['x'],y=curve['y'],name=label,mode='lines'))
        fig.update_layout(title=e['selected_model']+' '+kind.upper(),xaxis_title=x,yaxis_title=y); save(fig,kind+'_curves')
    print('Eight interactive evaluation charts exported')
if __name__=='__main__': export()
