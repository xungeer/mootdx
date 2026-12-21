"""本地文件的精度、旧格式兼容性及异常边界。"""
from collections import OrderedDict
import struct

import numpy as np
import pandas as pd
import pytest

from mootdx._protocol.reader import BlockReader, TdxDailyBarReader, TdxExHqDailyBarReader
from mootdx._protocol.reader import TdxFileNotFoundException, TdxLCMinBarReader, TdxMinBarReader
from mootdx.contrib.compat import MooTdxDailyBarReader
from mootdx.reader import Reader


COLUMNS = ['open', 'high', 'low', 'close', 'amount', 'volume']


def _path(root, symbol, folder, suffix):
    path = root / 'vipdoc' / ('ds' if '#' in symbol else symbol[:2]) / folder / f'{symbol}.{suffix}'
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@pytest.mark.parametrize('symbol,price,volume', [
    ('sh688001', 0.01, 0.01), ('bj920001', 0.01, 0.01), ('sh000001', 0.01, 1.0),
    ('sh526070', 0.001, 1.0), ('sz159915', 0.001, 0.01),
    ('sh110001', 0.001, 1.0), ('sh150001', 0.001, 1.0), ('sz127021', 0.001, 0.01),
])
def test_daily_scales_and_invalid_date(tmp_path, symbol, price, volume):
    path = _path(tmp_path, symbol, 'lday', 'day')
    prices = (1001, 1050, 998, 1010)
    path.write_bytes(b''.join(
        struct.pack('<IIIIIfII', date, *prices, 125.5, 4294967295, 0) for date in (20240229, 20240230)
    ))
    result = Reader.factory(tdxdir=tmp_path).daily(symbol)
    values = [*(x * price for x in prices), 125.5, 4294967295 * volume]
    index = pd.to_datetime(['2024-02-29', '2024-02-30'], errors='coerce').rename('date')
    expected = pd.DataFrame([values, values], columns=COLUMNS, index=index)
    pd.testing.assert_frame_equal(result, expected, check_exact=True)


def test_extended_amount_keeps_integer_and_float_views(tmp_path):
    path = _path(tmp_path, '4#TEST', 'lday', 'day')
    path.write_bytes(struct.pack('<IfffffIf', 20240229, 1, 2, 0.5, 1.25, 123.5, 4294967295, 1.5))
    reader = Reader.factory('ext', tdxdir=tmp_path)
    (amount,) = struct.unpack('<I', struct.pack('<f', 123.5))
    expected = pd.DataFrame(
        [[1.0, 2.0, 0.5, 1.25, amount, 4294967295, 1.5, 123.5]],
        index=pd.to_datetime(['2024-02-29']).rename('date'), columns=[*COLUMNS, 'jiesuan', 'hk_stock_amount'],
    )
    pd.testing.assert_frame_equal(reader.daily('4#TEST'), expected, check_exact=True)
    assert reader.daily('4#MISSING') is None
    assert reader.minute('4#MISSING') is None
    with pytest.raises(TdxFileNotFoundException):
        reader.fzline('4#MISSING')


def test_signaling_nan_in_float_fields_preserves_integer_amount(tmp_path):
    path = tmp_path / 'sh688001.day'
    bits = 0x7F800001
    payload = struct.pack('<7I', bits, 6, 4, 5, bits, 4, bits)
    with np.errstate(invalid='raise'):
        path.write_bytes(struct.pack('<I', 20260630) + payload)
        assert pd.isna(TdxDailyBarReader().get_df(path).amount.iloc[0])
        ext = TdxExHqDailyBarReader().get_df(path)
        assert ext.amount.iloc[0] == bits
        assert ext[['open', 'jiesuan', 'hk_stock_amount']].isna().all().all()
        path.write_bytes(struct.pack('<HH', 20 * 2048 + 102, 580) + payload)
        assert pd.isna(TdxMinBarReader().get_df(path).amount.iloc[0])
        assert TdxLCMinBarReader().get_df(path)[['open', 'amount']].isna().all().all()
        assert np.geterr()['invalid'] == 'raise'


@pytest.mark.parametrize('suffix,folder', [('1', 'minline'), ('5', 'fzline')])
def test_minute_format_priority_and_row_order(tmp_path, suffix, folder):
    reader = Reader.factory(tdxdir=tmp_path)
    assert reader.minute('688001', suffix=suffix) is None
    times = [(301, 571), (229, 890), (229, 890)]
    index = pd.to_datetime(['2024-03-01 09:31', '2024-02-29 14:50', '2024-02-29 14:50']).rename('date')
    for extension, cls, fmt, raw, prices in [
        (suffix, TdxMinBarReader, '<HHIIIIfII', (35, 58, 29, 33), [0.35, 0.58, 0.29, 0.33]),
        ('lc' + suffix, TdxLCMinBarReader, '<HHfffffII', (1.25, 2, 0.5, 1.5), [1.25, 2.0, 0.5, 1.5]),
    ]:
        path = _path(tmp_path, 'sh688001', folder, extension)
        path.write_bytes(b''.join(
            struct.pack(fmt, 20 * 2048 + date, minutes, *raw, 128.25, 4294967295, 0) for date, minutes in times
        ))
        expected = pd.DataFrame([[*prices, 128.25, 4294967295]] * 3, columns=COLUMNS, index=index)
        pd.testing.assert_frame_equal(reader.minute('688001', suffix=suffix), expected, check_exact=True)
        rows = cls().parse_data_by_file(path)
        assert isinstance(rows[0], OrderedDict)
        assert list(rows[0]) == ['date', 'year', 'month', 'day', 'hour', 'minute', *COLUMNS]
        assert rows[0]['date'] == '2024-03-01 09:31'
        assert [rows[0][field] for field in COLUMNS] == [*prices, 128.25, 4294967295]


@pytest.mark.parametrize('cls', [TdxDailyBarReader, MooTdxDailyBarReader, TdxExHqDailyBarReader,
                                 TdxMinBarReader, TdxLCMinBarReader])
def test_missing_empty_and_incomplete_files(tmp_path, cls):
    reader = cls()
    path = tmp_path / 'sh688001.day'
    with pytest.raises(TdxFileNotFoundException):
        reader.get_df(str(path))
    path.write_bytes(b'')
    if cls in (TdxMinBarReader, TdxLCMinBarReader):
        with pytest.raises(AttributeError, match='date'):
            reader.get_df(str(path))
    else:
        result = reader.get_df(str(path))
        assert result.empty and result.index.name == 'date' and (result.dtypes == object).all()
    path.write_bytes(bytes(33))
    with pytest.raises(struct.error, match='offset 32'):
        reader.get_df(str(path))


@pytest.mark.parametrize('group', [0, 1])
def test_block_dataframe_and_raw_bytearray(group):
    header = bytes(384) + struct.pack('<H9sHH', 1, '行业'.encode('gbk'), 2, 7)
    data = bytearray(header + b'000001\0' + b'600036\0')
    if group:
        columns = ['blockname', 'block_type', 'stock_count', 'code_list']
        values = [['行业', 7, 2, '000001,600036']]
    else:
        columns = ['blockname', 'block_type', 'code_index', 'code']
        values = [['行业', 7, 0, '000001'], ['行业', 7, 1, '600036']]
    pd.testing.assert_frame_equal(BlockReader().get_df(data, group), pd.DataFrame(values, columns=columns))
    rows = BlockReader.get_data(data, group)
    assert isinstance(rows[0], OrderedDict)
    assert rows == [OrderedDict(zip(columns, row)) for row in values]


def test_custom_blocks_keep_source_line_numbers(tmp_path):
    folder = tmp_path / 'T0002' / 'blocknew'
    folder.mkdir(parents=True)
    (folder / 'blocknew.cfg').write_bytes(struct.pack('<50s70s', '自选'.encode('gbk'), b'zx'))
    (folder / 'zx.blk').write_text('0000001\n\n1600036\n')
    reader = Reader.factory(tdxdir=tmp_path)
    assert reader.block_new().values.tolist() == [['自选', 'zx', 0, '000001'], ['自选', 'zx', 2, '600036']]
    assert reader.block_new(group=True).values.tolist() == [['自选', 'zx', 2, '000001,600036']]
    assert sorted(reader.block_new(name='自选')) == ['000001', '600036']
