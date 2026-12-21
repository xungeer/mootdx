import asyncio
import struct
from contextlib import closing
from hashlib import md5
from io import BytesIO
from shutil import ReadError
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest

from mootdx import config
from mootdx._protocol.crawler.history_financial_crawler import HistoryFinancialCrawler, HistoryFinancialListCrawler
from mootdx._protocol.exceptions import ValidationException
from mootdx._protocol.reader.history_financial_reader import HistoryFinancialReader
from mootdx.affair import Affair
from mootdx.financial.columns import columns
from mootdx.financial.financial import Financial, FinancialList


def report(width=2):
    header = struct.pack('<hIHIII', 0, 20231231, 2, 0, width * 4, 0)
    # Absolute offsets need not match the index order, or even be aligned.
    start = len(header) + 2 * 11 + 1
    index = struct.pack('<6scI', b'000001', b'\0', start + width * 4)
    index += struct.pack('<6scI', b'600300', b'\1', start)
    return header + index + b' ' + struct.pack('<ff', -1.25, 3.5) * width


@pytest.mark.parametrize('zipped', [False, True])
def test_local_frames_and_tuple_readers_agree(tmp_path, monkeypatch, zipped):
    monkeypatch.setattr(config, 'setup', lambda: pytest.fail('local reads must not select servers'))
    if zipped:
        file = tmp_path / 'gpcw20231231.zip'
        with ZipFile(file, 'w') as archive:
            archive.writestr('./gpcw20231231.dat', report(3))
            archive.writestr('other/ignore.dat', b'')
    else:
        file = tmp_path / 'gpcw20231231.dat'
        file.write_bytes(report(3))

    expected = [('000001', 20231231, 3.5, -1.25, 3.5), ('600300', 20231231, -1.25, 3.5, -1.25)]
    with file.open('rb') as src:
        assert HistoryFinancialCrawler().parse(src) == expected
        assert not src.closed
    with file.open('rb') as src:
        assert Financial.__new__(Financial).parse(src) == expected
        assert src.closed
    frame = pd.DataFrame(expected, columns=['code', 'report_date', 'col1', 'col2', 'col3']).set_index('code')
    pd.testing.assert_frame_equal(Affair.parse(tmp_path, file.name, header='raw'), frame)
    frame.columns = ['report_date', 'col001', 'col002', 'col003']
    pd.testing.assert_frame_equal(HistoryFinancialReader().get_df(file), frame)
    with pytest.raises(ValueError):
        Affair.parse(tmp_path, file.name)


def test_stream_without_fileno_and_mapping_records():
    payload = BytesIO(report())
    stream = SimpleNamespace(name='report.dat', read=payload.read, seek=payload.seek)
    assert HistoryFinancialCrawler().parse(stream)[0] == ('000001', 20231231, -1.25, 3.5)
    record = {'code': '000001', 'report_date': 20231231, 'col1': -1.25}
    frame = Financial.to_df([record], header='raw')
    pd.testing.assert_frame_equal(frame, pd.DataFrame([record]).set_index('code'))


def test_chinese_header_does_not_leak_between_reports(tmp_path):
    labels = columns.copy()
    file = tmp_path / 'gpcw20231231.dat'
    file.write_bytes(report(len(labels)))
    assert Affair.parse(tmp_path, file.name).columns.tolist() == [*labels, f'col{len(labels)}']
    assert columns == labels
    file.write_bytes(report(len(labels) - 1))
    assert Affair.parse(tmp_path, file.name).columns.tolist() == labels
    assert Financial.to_df([('000001', 20231231, *range(len(labels) - 1))]).columns.tolist() == labels


def test_missing_float_remains_nan_with_strict_numpy_errors(tmp_path):
    file = tmp_path / 'signal.dat'
    file.write_bytes(report()[:-4] + struct.pack('<I', 0x7f800001))
    with np.errstate(invalid='raise'):
        frame = Affair.parse(tmp_path, file.name, header='raw')
    assert pd.isna(frame.loc['000001', 'col2'])


def test_empty_and_invalid_reports(tmp_path):
    path = tmp_path / 'empty.dat'
    path.write_bytes(struct.pack('<hIHIII', 0, 20231231, 0, 0, 8, 0))
    assert Affair.parse(tmp_path, path.name).empty
    assert HistoryFinancialReader().get_df(path) is None
    for data in (b'', report()[:21], report()[:-1]):
        path.write_bytes(data)
        with pytest.raises(struct.error):
            Affair.parse(tmp_path, path.name)

    path = tmp_path / 'bad.zip'
    path.write_bytes(b'bad')
    with pytest.raises(ReadError):
        Affair.parse(tmp_path, path.name)
    with ZipFile(path, 'w') as archive:
        archive.writestr('dir/nested.dat', report())
    with pytest.raises(Exception, match='no dat file'):
        Affair.parse(tmp_path, path.name)
    with pytest.raises(ValidationException, match='no dat file'):
        HistoryFinancialReader().get_df(path)


def test_manifest_fields_and_errors():
    content = b'a.zip,hash,11\r\nb.zip,hash2,15,ignored\n'
    expected = [{'filename': 'a.zip', 'hash': 'hash', 'filesize': 11},
                {'filename': 'b.zip', 'hash': 'hash2', 'filesize': 15}]
    public = FinancialList.__new__(FinancialList)
    protocol = HistoryFinancialListCrawler()
    assert public.parse(BytesIO(content)) == protocol.parse(BytesIO(content)) == expected
    assert public.parse(BytesIO()) is None
    with pytest.raises(IndexError):
        protocol.parse(BytesIO())


def test_missing_report_downloads_once_with_original_options(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'setup', lambda: True)
    api = MagicMock()
    monkeypatch.setattr('mootdx.financial.financial.TdxHq_API', lambda: api)
    api.get_report_file_by_size.return_value = report()
    folder = tmp_path / 'output'
    data = Affair.parse(folder, 'test.dat', header='raw')
    assert data.shape == (2, 3)
    assert api.need_setup is False
    api.connect.assert_called_once()
    api.get_report_file_by_size.assert_called_once()
    args, kwargs = api.get_report_file_by_size.call_args
    assert args == ('tdxfin/test.dat',)
    assert kwargs['filesize'] == 0 and callable(kwargs['reporthook'])
    api.get_report_file_by_size.side_effect = OSError('download failed')
    with pytest.raises(OSError, match='download failed'):
        Affair.parse(folder, 'missing.zip')
    assert not (folder / 'missing.zip').exists()


def test_sync_verifies_entire_file_before_skipping(tmp_path, monkeypatch):
    payload = b'x' * (512 * 1024)
    path = tmp_path / 'report.zip'
    path.write_bytes(payload)
    item = {'filename': path.name, 'hash': md5(payload).hexdigest()}
    monkeypatch.setattr(Affair, 'files', lambda: [item])
    with closing(asyncio.new_event_loop()) as loop, patch('mootdx.affair.financial.Financial') as client:
        monkeypatch.setattr(asyncio, 'get_event_loop', lambda: loop)
        assert Affair.fetch(tmp_path) is None
        client.assert_not_called()
        path.write_bytes(payload[:-1] + b'y')
        assert Affair.fetch(tmp_path) is None
        client.return_value.fetch_only.assert_called_once_with(report_hook=None, filename=path.name, downdir=tmp_path)
