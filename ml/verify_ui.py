"""Streamlit page smoke tests with isolated API fixtures."""
import sys,json
from unittest.mock import patch
from ml.generate_dataset import ROOT
sys.path.insert(0,str(ROOT/'app'))
from streamlit.testing.v1 import AppTest
import api

def verify():
    evaluation=json.loads((ROOT/'ml/results/model_evaluation.json').read_text())
    inv={'id':1,'filename':'UI verification fixture.csv','created_at':'2026-11-16T00:00:00','total_flows':10,'malicious_count':7,'risk_score':70.,'breakdown':{'Normal Traffic':3,'DDoS':7}}
    def fake(method,endpoint,**kwargs):
        if endpoint=='/prediction/model-info': return {'model_name':evaluation['selected_model'],'status':'loaded'}
        if endpoint=='/investigations': return [inv]
        if endpoint=='/investigations/1': return {'investigation':inv,'flows':[],'filtered_count':0,'offset':0,'limit':100}
        raise AssertionError(endpoint)
    results=[]
    with patch.object(api,'_request',side_effect=fake):
        for path in [ROOT/'app/Home.py',*sorted((ROOT/'app/pages').glob('*.py'))]:
            app=AppTest.from_file(str(ROOT/'app/Home.py'),default_timeout=60).run()
            if path.name != 'Home.py':
                app.switch_page('pages/'+path.name).run()
            assert len(app.exception)==0,[(x.message,x.stack_trace) for x in app.exception]
            results.append({'page':path.name,'status':'passed','metrics':len(app.metric)})
            if path.name=='4_ML_Performance.py':
                app.selectbox[0].select('Decision Tree').run(); assert not app.exception
    (ROOT/'ml/results/ui_verification.json').write_text(json.dumps({'fixture_only':True,'pages':results},indent=2))
    print(json.dumps(results,indent=2))
if __name__=='__main__': verify()
