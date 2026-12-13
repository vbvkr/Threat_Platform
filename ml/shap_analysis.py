"""Real multiclass SHAP explanations in predicted-class output space."""
import json
from functools import lru_cache
import joblib
import numpy as np
import pandas as pd
import shap
from ml.generate_dataset import ROOT

@lru_cache(maxsize=1)
def resources():
    bundle=joblib.load(ROOT/'backend/artifacts/best_model.pkl')
    pipe=bundle['model']; background=pd.read_csv(ROOT/'ml/results/shap_background.csv')
    transformed=pipe[:-1].transform(background)
    model=pipe[-1]; name=bundle['model_name']
    if name in ['Random Forest','Extra Trees','Decision Tree','XGBoost']:
        explainer=shap.TreeExplainer(model)
        units='raw margin' if name=='XGBoost' else 'probability'
    elif name=='Logistic Regression':
        explainer=shap.LinearExplainer(model,transformed); units='logit'
    else:
        explainer=shap.Explainer(model.predict_proba,shap.maskers.Independent(transformed),algorithm='permutation',seed=42)
        units='probability'
    return bundle,explainer,units

def values(frame):
    bundle,explainer,units=resources()
    x=bundle['model'][:-1].transform(frame[bundle['features']])
    explanation=explainer(x)
    v=np.asarray(explanation.values); base=np.asarray(explanation.base_values)
    if v.ndim!=3 or v.shape[1:]!=(len(bundle['features']),len(bundle['classes'])):
        raise ValueError('Unexpected multiclass SHAP shape')
    if base.ndim==1: base=np.tile(base,(len(frame),1))
    return v,base,x

def explain_record(record):
    bundle,_,units=resources(); frame=pd.DataFrame([record])[bundle['features']]
    v,base,x=values(frame); probabilities=bundle['model'].predict_proba(frame)[0]; c=int(probabilities.argmax())
    contributions=[{'Feature':f,'Value':None if pd.isna(record[f]) else float(record[f]),'SHAP contribution':float(v[0,j,c]),
                    'Direction':'Towards' if v[0,j,c]>=0 else 'Away'} for j,f in enumerate(bundle['features'])]
    contributions.sort(key=lambda a:abs(a['SHAP contribution']),reverse=True)
    return {'prediction':bundle['classes'][c],'confidence':float(probabilities[c]),'base_value':float(base[0,c]),
            'output_value':float(base[0,c]+v[0,:,c].sum()),'units':units,'features':contributions,
            'model_version':bundle['metadata']['model_version'],'model_name':bundle['model_name']}

def generate():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.style.use("dark_background")
    plt.rcParams.update({"figure.facecolor":"#101619", "axes.facecolor":"#101619", "savefig.facecolor":"#101619"})
    result=ROOT/'ml/results'; sample=pd.read_csv(result/'shap_sample.csv')
    bundle,_,units=resources(); v,base,x=values(sample)
    ranking=pd.DataFrame(np.abs(v).mean(axis=0),index=bundle['features'],columns=bundle['classes'])
    ranking['Mean absolute SHAP']=ranking.mean(axis=1); ranking.sort_values('Mean absolute SHAP',ascending=False).to_csv(result/'shap_importance.csv',index_label='Feature')
    pred=bundle['model'].predict_proba(sample).argmax(axis=1); c=int(pred[0])
    names=bundle['features']
    def save(name):
        for axis in plt.gcf().axes:
            axis.tick_params(colors='#dce5eb')
            axis.xaxis.label.set_color('#dce5eb')
            axis.yaxis.label.set_color('#dce5eb')
            for spine in axis.spines.values(): spine.set_color('#64748b')
        plt.tight_layout(); plt.savefig(result/name,dpi=160,bbox_inches='tight'); plt.close('all')
    # Fixed class for a scientifically interpretable beeswarm; label it explicitly.
    shap.summary_plot(v[:,:,c],sample,feature_names=names,show=False,max_display=16)
    plt.title('SHAP summary: '+bundle['classes'][c]); save('shap_summary.png')
    ranking['Mean absolute SHAP'].nlargest(16).sort_values().plot.barh(figsize=(9,6),color='#009da8')
    plt.xlabel('Mean |SHAP| across samples and classes ('+units+')'); save('shap_bar.png')
    explanation=shap.Explanation(values=v[0,:,c],base_values=base[0,c],data=sample.iloc[0].values,feature_names=names)
    shap.plots.waterfall(explanation,max_display=12,show=False); save('shap_waterfall.png')
    important=int(np.abs(v[:,:,c]).mean(axis=0).argmax())
    shap.dependence_plot(important,v[:,:,c],sample,interaction_index=None,show=False)
    plt.title('SHAP dependence: '+bundle['classes'][c]); save('shap_dependence.png')
    (result/'shap_example.json').write_text(json.dumps(explain_record(sample.iloc[0].to_dict()),indent=2),encoding='utf-8')
    (result/'shap_metadata.json').write_text(json.dumps({'sample_count':len(sample),'summary_class':bundle['classes'][c],'units':units,'model_name':bundle['model_name'],'background':'60 training rows; global explanations use 96 held-out rows'},indent=2),encoding='utf-8')
    print('SHAP plots generated',flush=True)

if __name__=='__main__': generate()
