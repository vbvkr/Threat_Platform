"""Reproducible six-model comparison; selection uses training CV only."""
import json, time, hashlib
from datetime import datetime, timezone
import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_val_score
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler, label_binarize
from sklearn.ensemble import RandomForestClassifier, ExtraTreesClassifier, GradientBoostingClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, classification_report, confusion_matrix, roc_curve, precision_recall_curve, auc, average_precision_score
from xgboost import XGBClassifier
from ml.common import finite_transformer
from ml.generate_dataset import ROOT, SEED
from ml.dataset_analysis import analyze


def train():
    analyze()
    result=ROOT/'ml'/'results'; result.mkdir(exist_ok=True)
    artifacts=ROOT/'backend'/'artifacts'; artifacts.mkdir(exist_ok=True)
    path=ROOT/'datasets'/'threatscope_dataset.csv'
    df=pd.read_csv(path); features=list(df.drop(columns='Label')); classes=sorted(df.Label.unique())
    X=df[features]; y=df.Label.map({c:i for i,c in enumerate(classes)})
    tr,te=train_test_split(np.arange(len(df)),test_size=.2,stratify=y,random_state=SEED)
    np.savez(result/'split_indices.npz',train=tr,test=te)
    Xtr,Xte,ytr,yte=X.iloc[tr],X.iloc[te],y.iloc[tr],y.iloc[te]
    specs={
      'Random Forest':RandomForestClassifier(n_estimators=120,max_depth=16,min_samples_leaf=3,n_jobs=2,random_state=SEED),
      'Extra Trees':ExtraTreesClassifier(n_estimators=120,max_depth=18,min_samples_leaf=3,n_jobs=2,random_state=SEED),
      'Decision Tree':DecisionTreeClassifier(max_depth=10,min_samples_leaf=15,random_state=SEED),
      'Gradient Boosting':GradientBoostingClassifier(n_estimators=65,max_depth=2,learning_rate=.1,random_state=SEED),
      'XGBoost':XGBClassifier(n_estimators=130,max_depth=4,learning_rate=.08,n_jobs=2,tree_method='hist',random_state=SEED),
      'Logistic Regression':LogisticRegression(max_iter=2000,C=.5)}
    pipelines={}; cv_scores={}; timings={}
    for name, estimator in specs.items():
        steps=[('finite',finite_transformer()),('imputer',SimpleImputer(strategy='median'))]
        if name=='Logistic Regression': steps.append(('scale',StandardScaler()))
        pipe=Pipeline(steps+[('classifier',estimator)])
        t=time.perf_counter()
        cv=cross_val_score(pipe,Xtr,ytr,cv=StratifiedKFold(3,shuffle=True,random_state=SEED),scoring='f1_macro',n_jobs=1)
        cv_scores[name]=cv.tolist(); cvtime=time.perf_counter()-t
        t=time.perf_counter(); pipe.fit(Xtr,ytr); timings[name]=(time.perf_counter()-t,cvtime)
        pipelines[name]=pipe
        print(name,'CV macro F1:',cv.mean(),flush=True)
    selected=max(cv_scores,key=lambda n:np.mean(cv_scores[n]))
    rows=[]; details={}
    for name,pipe in pipelines.items():
        t=time.perf_counter(); pred=pipe.predict(Xte); prob=pipe.predict_proba(Xte); elapsed=time.perf_counter()-t
        row={'Model':name,'Accuracy':accuracy_score(yte,pred),'Precision':precision_score(yte,pred,average='macro',zero_division=0),
             'Recall':recall_score(yte,pred,average='macro',zero_division=0),'F1':f1_score(yte,pred,average='macro'),
             'Weighted F1':f1_score(yte,pred,average='weighted'),'Macro F1':f1_score(yte,pred,average='macro'),
             'Training seconds':timings[name][0],'Prediction seconds':elapsed,'CV seconds':timings[name][1],
             'CV macro F1':float(np.mean(cv_scores[name])),'CV std':float(np.std(cv_scores[name]))}
        rows.append(row)
        report=classification_report(yte,pred,target_names=classes,output_dict=True,zero_division=0)
        curves={'roc':{},'pr':{}}; binary=label_binarize(yte,classes=np.arange(8)); grid=np.linspace(0,1,151)
        tprs=[]; precisions=[]
        for i,c in enumerate(classes):
            fpr,tpr,_=roc_curve(binary[:,i],prob[:,i]); precision,recall,_=precision_recall_curve(binary[:,i],prob[:,i])
            tprs.append(np.interp(grid,fpr,tpr)); precisions.append(np.interp(grid,recall[::-1],precision[::-1]))
            curves['roc'][c]={'x':grid.tolist(),'y':tprs[-1].tolist(),'auc':auc(fpr,tpr)}
            curves['pr'][c]={'x':grid.tolist(),'y':precisions[-1].tolist(),'average_precision':average_precision_score(binary[:,i],prob[:,i])}
        fpr,tpr,_=roc_curve(binary.ravel(),prob.ravel())
        curves['roc']['Micro average']={'x':fpr[::max(1,len(fpr)//200)].tolist(),'y':tpr[::max(1,len(tpr)//200)].tolist(),'auc':auc(fpr,tpr)}
        curves['roc']['Macro average']={'x':grid.tolist(),'y':np.mean(tprs,axis=0).tolist()}
        curves['pr']['Macro average']={'x':grid.tolist(),'y':np.mean(precisions,axis=0).tolist()}
        details[name]={'confusion_matrix':confusion_matrix(yte,pred).tolist(),'classification_report':report,'curves':curves}
        bundle={'model':pipe,'features':features,'classes':classes,'encoded_classes':True,'model_name':name}
        target=artifacts/(name.lower().replace(' ','_')+'.pkl'); joblib.dump(bundle,target,compress=3)
        loaded=joblib.load(target); assert np.array_equal(loaded['model'].predict(Xte.iloc[:16]),pred[:16])
    evaluation={'status':'evaluated','synthetic':True,'selected_model':selected,'selection':'3-fold training CV macro F1; test set not used for selection',
                'training_samples':len(tr),'testing_samples':len(te),'classes':classes,'comparison_results':rows,'detailed_results':details}
    (result/'model_evaluation.json').write_text(json.dumps(evaluation,indent=2),encoding='utf-8')
    pd.DataFrame(rows).to_csv(result/'model_comparison.csv',index=False)
    pd.DataFrame([{ 'Model':name,'Class':c,**d['classification_report'][c]} for name,d in details.items() for c in classes]).to_csv(result/'classification_report.csv',index=False)
    selected_row=next(r for r in rows if r['Model']==selected)
    metadata={'model_name':selected,'model_version':'2.0.0','training_date':datetime.now(timezone.utc).isoformat(),'features':features,'classes':classes,
              'training_samples':len(tr),'testing_samples':len(te),'training_dataset':path.name,'synthetic':True,
              'dataset_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'evaluation':selected_row,'selection':evaluation['selection']}
    source=artifacts/(selected.lower().replace(' ','_')+'.pkl')
    metadata['model_version']='2.0.0-'+hashlib.sha256(source.read_bytes()).hexdigest()[:12]
    bundle=joblib.load(source); bundle['metadata']=metadata
    joblib.dump(bundle,artifacts/'best_model.pkl',compress=3)
    (artifacts/'best_model_metadata.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    Xtr.sample(60,random_state=SEED).to_csv(result/'shap_background.csv',index=False)
    Xte.sample(96,random_state=SEED).to_csv(result/'shap_sample.csv',index=False)
    print('Selected:',selected,selected_row,flush=True)

if __name__=='__main__': train()
