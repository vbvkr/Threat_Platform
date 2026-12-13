"""Integration verification uses an isolated temporary database, never user cases."""
import sys, json, tempfile, hashlib
from pathlib import Path
import numpy as np
import pandas as pd
import joblib
from ml.generate_dataset import ROOT
sys.path.insert(0,str(ROOT/'backend'))
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import db
from models import Base
from main import app
from services.predictor import predictor

def verify():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine); Session=sessionmaker(bind=engine)
    def test_db():
        with Session() as session: yield session
    app.dependency_overrides[db.get_db]=test_db
    # lifespan migration must target this isolated database too.
    original=db.engine; db.engine=engine
    checks=[]
    df=pd.read_csv(ROOT/'datasets/threatscope_dataset.csv')
    split=np.load(ROOT/'ml/results/split_indices.npz'); assert not set(split['train']) & set(split['test'])
    checks.append('Training/test split disjoint')
    e=json.loads((ROOT/'ml/results/model_evaluation.json').read_text())
    for row in e['comparison_results']:
        bundle=joblib.load(ROOT/'backend/artifacts'/(row['Model'].lower().replace(' ','_')+'.pkl'))
        X=df.iloc[split['test']][bundle['features']]; y=df.iloc[split['test']].Label
        predicted=np.asarray(bundle['classes'])[bundle['model'].predict(X).astype(int)]
        assert abs(np.mean(predicted==y)-row['Accuracy'])<1e-12
    checks.append('All six saved model accuracies independently reproduced')
    with TestClient(app) as client:
        assert client.get('/health').json()['total_features']==28
        records=df.head(120).drop(columns='Label'); content=records.to_csv(index=False)
        response=client.post('/api/investigations',files={'file':('test.csv',content,'text/csv')}); assert response.status_code==201,response.text
        inv=response.json(); identifier=inv['id']; assert inv['total_flows']==120 and inv['stored_flow_records']==120
        assert sum(inv['analysis_summary']['risk_distribution'].values())==120
        assert inv['analysis_summary']['feature_means']
        one=client.get(f'/api/investigations/{identifier}',params={'limit':25}).json()
        two=client.get(f'/api/investigations/{identifier}',params={'limit':25,'offset':25}).json()
        assert len(one['flows'])==25 and one['flows'][0]['id']!=two['flows'][0]['id']
        assert one['investigation']['total_flows']==two['investigation']['total_flows']==120
        category=one['flows'][0]['prediction']; filtered=client.get(f'/api/investigations/{identifier}',params={'category':category}).json()
        assert all(f['prediction']==category for f in filtered['flows'])
        checks.append('Upload, retained measurements, pagination and category filtering')
        record=records.iloc[0].to_dict(); single=client.post('/api/prediction',json={'features':record}); assert single.status_code==200,single.text
        batch=client.post('/api/prediction/batch',json={'records':[record]}); assert batch.status_code==200 and batch.json()['predictions'][0]['prediction']==single.json()['prediction']
        shuffled=records[list(reversed(records.columns))]; assert np.array_equal(predictor.predict(records)[0],predictor.predict(shuffled)[0])
        missing=records.astype(float).copy(); missing.iloc[0,0]=np.nan; missing.iloc[1,1]=np.inf; assert len(predictor.predict(missing)[0])==120
        invalid=client.post('/api/prediction',json={'features':{'bad':1}}); assert invalid.status_code==400
        checks.append('Single/batch parity, feature ordering, missing/infinite values and invalid-input rejection')
        explained=client.get(f"/api/investigations/{identifier}/flows/{one['flows'][0]['id']}/explanation")
        assert explained.status_code==200,explained.text
        explanation=explained.json(); assert explanation['prediction']==single.json()['prediction']
        assert len(explanation['features'])==28
        assert abs(explanation['base_value']+sum(f['SHAP contribution'] for f in explanation['features'])-explanation['output_value'])<1e-6
        if explanation['units']=='probability': assert abs(explanation['output_value']-explanation['confidence'])<1e-4
        elif explanation['units']=='raw margin':
            from ml.shap_analysis import resources,values
            bundle,_,_=resources(); vals,bases,_=values(records.iloc[:1]); margin=bases[0]+vals[0].sum(axis=0); prob=np.exp(margin-margin.max()); prob/=prob.sum()
            assert np.allclose(prob,bundle['model'].predict_proba(records.iloc[:1])[0],atol=1e-4)
        checks.append('Predicted-class SHAP mapping and output additivity')
        csv=client.get(f'/api/investigations/{identifier}/export'); import io
        assert len(pd.read_csv(io.BytesIO(csv.content)))==120
        pdf=client.get(f'/api/reports/{identifier}/pdf'); assert pdf.status_code==200 and pdf.content.startswith(b'%PDF'),pdf.text[:200] if pdf.status_code!=200 else ''
        out=ROOT/'output/pdf'; out.mkdir(parents=True,exist_ok=True); (out/'verification_report.pdf').write_bytes(pdf.content)
        import fitz
        document=fitz.open(stream=pdf.content,filetype='pdf'); assert len(document)>=2
        assert 'THREATPLATFORM' in document[0].get_text()
        for i,page in enumerate(document): page.get_pixmap(matrix=fitz.Matrix(1.2,1.2)).save(out/f'verification_page_{i+1}.png')
        checks.append('Complete CSV export, PDF generation and rendered report pages')
        assert client.delete(f'/api/investigations/{identifier}').status_code==200
        assert client.get(f'/api/investigations/{identifier}').status_code==404
        checks.append('Investigation deletion and not-found response')
    db.engine=original; app.dependency_overrides.clear()
    report={'status':'passed','checks':checks,'user_database_modified':False}
    (ROOT/'ml/results/verification.json').write_text(json.dumps(report,indent=2)); print(json.dumps(report,indent=2))
if __name__=='__main__': verify()
