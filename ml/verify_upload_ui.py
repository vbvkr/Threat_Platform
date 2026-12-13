"""Check upload-page selection, validation, and submission without a browser."""
import io
import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
import api


def verify():
    payload = pd.read_csv(ROOT / 'datasets/threatscope_dataset.csv', nrows=8).to_csv(index=False).encode()
    selected = io.BytesIO(payload)
    selected.name = 'upload-check.csv'
    with patch.object(api, '_request', return_value={'model_name': 'Test model'}), \
         patch('components.soc.inspect_case') as inspect, \
         patch.object(api, 'upload', return_value={'id': 123, 'filename': selected.name}) as upload, \
         patch('streamlit.file_uploader', return_value=selected) as picker:
        ui = AppTest.from_file(str(ROOT / 'app/Home.py'), default_timeout=30).run()
        ui.switch_page('pages/1_Upload.py').run()
        assert not ui.exception
        assert any('Selected: upload-check.csv' in item.value for item in ui.success)
        assert any(item.label == 'Uploaded records' and item.value == '8' for item in ui.metric)
        next(button for button in ui.button if button.label == 'Analyse traffic').click().run()
        assert not ui.exception
        assert upload.call_args.args[0].getvalue() == payload
        inspect.assert_called_with(123)

        ui.radio[0].set_value('Use included dataset').run()
        assert not ui.exception
        assert 'upload_result' not in ui.session_state
        assert any('Selected: threatscope_dataset.csv' in item.value for item in ui.success)
        assert any(item.label == 'Uploaded records' and item.value == '16000' for item in ui.metric)

        empty = io.BytesIO(b'')
        empty.name = 'empty.csv'
        picker.return_value = empty
        ui.radio[0].set_value('Upload CSV').run()
        assert not ui.exception
        assert any('empty' in item.value for item in ui.error)
        assert not any(button.label == 'Analyse traffic' for button in ui.button)
    print('PASS: selected filename, preview, submission bytes, included dataset, stale-result clearing, empty-file validation. Browser file-picker transport is not covered.')


if __name__ == '__main__':
    verify()
