"""Stable, importable preprocessing for serialized pipelines."""
import numpy as np
from sklearn.preprocessing import FunctionTransformer

def finite_values(x):
    a=np.asarray(x,dtype=float).copy()
    a[~np.isfinite(a)]=np.nan
    return a

def finite_transformer():
    return FunctionTransformer(finite_values,feature_names_out='one-to-one')
