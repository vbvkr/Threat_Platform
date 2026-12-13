import io
import pandas as pd
import streamlit as st
from api import upload, APIError
from components.soc import setup, overview, distribution, inspect_case, ROOT, NOTICE
setup('Traffic Analysis Upload','Create an investigation from numerical network-flow measurements.','upload')
st.caption('UTF-8 CSV · Maximum 50 MB and 20,000 rows · 28 required numerical flow features. Extra columns, including Label, are ignored for prediction.')
st.caption(NOTICE)
with st.expander('Download a compatible synthetic example'):
    source=ROOT/'datasets/threatscope_dataset.csv'
    if source.exists(): st.download_button('Download sample CSV',pd.read_csv(source,nrows=100).to_csv(index=False),'threatscope_sample.csv','text/csv')
def clear_upload_result():
    st.session_state.pop('upload_result', None)


source_mode = st.radio(
    'Dataset source', ['Upload CSV', 'Use included dataset'],
    horizontal=True, key='dataset_source', on_change=clear_upload_result,
)
file = None
if source_mode == 'Upload CSV':
    file = st.file_uploader(
        'Network traffic CSV', type=['csv'], key='network_traffic_csv',
        on_change=clear_upload_result,
    )
    if file is None:
        st.info('Choose a .csv file and click Open, or drag it here. The filename and preview will appear below once it has uploaded.')
        st.caption('If the file picker does not return a file in an embedded preview, open this app in Chrome or Edge. You can also select Use included dataset above.')
else:
    source = ROOT / 'datasets/threatscope_dataset.csv'
    if source.exists():
        file = io.BytesIO(source.read_bytes())
        file.name = source.name
    else:
        st.error('The included dataset is missing. Select Upload CSV to choose another file.')

if file is not None:
    st.success(f'Selected: {file.name}')
    try:
        if not file.getvalue():
            st.error('The selected CSV file is empty. Choose a file containing network-flow records.')
            st.stop()
        if len(file.getvalue()) > 50 * 1024 * 1024:
            st.error('Maximum file size is 50 MB. Choose a smaller CSV.')
            st.stop()
        preview=pd.read_csv(io.BytesIO(file.getvalue()),nrows=20001)
        if preview.empty:
            st.error('The selected CSV contains column names but no records. Choose a dataset with at least one row.')
            st.stop()
        st.metric('Uploaded records',len(preview)); st.dataframe(preview.head(20),use_container_width=True,hide_index=True)
        if len(preview)>20000: st.error('Maximum 20,000 records per upload.'); st.stop()
        if st.button('Analyse traffic',type='primary'):
            with st.spinner('Classifying flows and saving the investigation…'):
                result=upload(file); st.session_state['upload_result']=result
    except (ValueError,pd.errors.ParserError,APIError) as exc: st.error(str(exc))
result=st.session_state.get('upload_result')
if result:
    st.success(f"Investigation #{result['id']} saved: {result['filename']}")
    inspect_case(result['id'])
