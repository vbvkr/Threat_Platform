"""Verify Streamlit controls against real FastAPI handlers and an isolated database."""
import sys,json
from unittest.mock import patch
import pandas as pd
from fastapi.testclient import TestClient
from ml.generate_dataset import ROOT
sys.path.insert(0,str(ROOT/'backend')); sys.path.insert(0,str(ROOT/'app'))
import api
from app.database.temporary import temporary_environment
from app.main import create_app
from streamlit.testing.v1 import AppTest

def verify():
    with temporary_environment(): run_checks(create_app())

def run_checks(app):
    events=[]
    with TestClient(app,base_url="http://127.0.0.1") as client:
        class Upload:
            name='Synthetic integration validation.csv'
            def getvalue(self): return pd.read_csv(ROOT/'datasets/threatscope_dataset.csv',nrows=140).to_csv(index=False).encode()
        def request(method,endpoint,**kwargs):
            # Preserve the frontend transport shape while routing to isolated handlers.
            kwargs.pop('timeout',None)
            response=client.request(method,'/api'+endpoint,**kwargs)
            events.append({'method':method,'endpoint':endpoint,'status':response.status_code})
            if response.status_code>=400: raise api.APIError(response.text)
            return response.json()
        def get(url,**kwargs):
            kwargs.pop('timeout',None)
            response=client.get('/api'+url.split('/api',1)[1],**kwargs)
            events.append({'method':'GET','endpoint':url.split('/api',1)[1],'status':response.status_code})
            return response
        with patch.object(api,'_request',side_effect=request), patch('requests.get',side_effect=get):
            created=api.upload(Upload())
            ui=AppTest.from_file(str(ROOT/'app/Home.py'),default_timeout=60).run(); assert not ui.exception
            ui.switch_page('pages/1_Upload.py'); ui.session_state['upload_result']=created; ui.run(); assert not ui.exception
            next(b for b in ui.button if b.label=='Explain selected flow').click().run(); assert not ui.exception
            assert any(m.label=='Predicted category' for m in ui.metric)
            next(b for b in ui.button if b.label=='Prepare complete CSV export').click().run(); assert not ui.exception
            ui.switch_page('pages/2_Investigations.py').run(); assert not ui.exception
            next(n for n in ui.number_input if n.label=='Page').set_value(2).run(); assert not ui.exception
            next(s for s in ui.selectbox if s.label=='Filter flow category').select('DDoS').run(); assert not ui.exception
            ui.switch_page('pages/3_Threat_Analysis.py').run(); assert not ui.exception
            next(s for s in ui.selectbox if s.label=='Network characteristic').select('Flow Packets/s').run(); assert not ui.exception
            ui.switch_page('pages/4_ML_Performance.py').run(); assert not ui.exception
            next(b for b in ui.button if b.label=='Calculate individual SHAP explanation').click().run(); assert not ui.exception
            ui.switch_page('pages/5_Reports.py').run(); assert not ui.exception
            next(b for b in ui.button if b.label=='Generate PDF report').click().run(); assert not ui.exception
    assert all(e['status']<400 for e in events)
    result={'status':'passed','isolated_database':True,'http_events':events,'browser_visual_review':'Blocked: computer-use URL verification unavailable'}
    (ROOT/'ml/results/flow_ui_verification.json').write_text(json.dumps(result,indent=2)); print('Passed upload client, result panels, SHAP buttons, pagination, filters, feature comparisons, CSV export and PDF download controls:',len(events),'API calls')
if __name__=='__main__': verify()
