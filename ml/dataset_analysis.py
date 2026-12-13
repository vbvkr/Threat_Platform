"""Validate actual CSV contents and persist full descriptive statistics."""
import json
import numpy as np
import pandas as pd
from ml.generate_dataset import ROOT, CLASSES

def analyze(path=None):
    path=path or ROOT/'datasets'/'threatscope_dataset.csv'
    df=pd.read_csv(path)
    x=df.drop(columns='Label')
    counts=df.Label.value_counts().sort_index()
    assert len(df)==16000 and set(counts.index)==set(CLASSES) and (counts==2000).all()
    assert not df.isna().any().any() and not df.duplicated().any() and not x.duplicated().any()
    assert all(pd.api.types.is_numeric_dtype(t) for t in x.dtypes) and np.isfinite(x).all().all()
    assert np.allclose(x['Flow Bytes/s'],(x['Total Forward Bytes']+x['Total Backward Bytes'])/(x['Flow Duration']/1e6))
    assert np.allclose(x['Average Packet Size'],(x['Total Forward Bytes']+x['Total Backward Bytes'])/(x['Total Forward Packets']+x['Total Backward Packets']))
    summary={'synthetic':True,'rows':len(df),'columns':len(df.columns),'features':len(x.columns),
             'class_distribution':counts.to_dict(),'missing_values':int(df.isna().sum().sum()),
             'duplicate_records':int(df.duplicated().sum()),'duplicate_feature_rows':int(x.duplicated().sum()),
             'feature_types':df.dtypes.astype(str).to_dict(),'statistics':x.describe().to_dict(),
             'validation_status':'passed'}
    counts.rename_axis('Label').to_csv(ROOT/'datasets'/'class_distribution.csv',header=['Records'])
    (ROOT/'datasets'/'dataset_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k not in ['statistics','feature_types']},indent=2))
    return summary

if __name__=='__main__': analyze()
