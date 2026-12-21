"""真实主站响应体回放。采集日期、单位与独立校验依据见 fixtures/README.md。"""
import base64
import json
import math
import struct
import zlib
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from mootdx._protocol import exhq, hq
from mootdx.protocol import TdxResponseError
from mootdx.quotes import ExtQuotes, StdQuotes
from mootdx.utils import get_stock_markets


SAMPLES = json.loads((Path(__file__).parent / 'fixtures' / 'quotes_20261221.json').read_text(encoding='utf-8'))


def packet(key):
    market, name, args, block = SAMPLES[key]
    parser = getattr(hq if market == 'std' else exhq, name)(None)
    parser.setParams(*args)
    return parser, zlib.decompress(base64.b64decode(block, validate=True))


def replay(key):
    parser, body = packet(key)
    return parser.parseResponse(body)


def test_explicit_exchange_and_index_routing():
    symbols = ['899050', 'SH000300', 'sz000001', 'Sh000001']
    rows = replay('quotes')
    assert get_stock_markets(symbols) == [[r['market'], r['code']] for r in rows]
    assert [r['price'] for r in rows] == pytest.approx([829.65, 3987.46, 11.77, 3624.26])
    assert get_stock_markets(['BJ899050', '000001', '810011', '821001', '910000']) == [
        [2, '899050'], [0, '000001'], [2, '810011'], [2, '821001'], [2, '910000']
    ]
    calls = []

    def capture(*args):
        calls.append(args[1:3])
        return []

    api = StdQuotes.__new__(StdQuotes)
    api.client = SimpleNamespace(get_index_bars=capture, get_security_bars=capture)
    api.index('899050')
    api.index_bars('000001')
    api.index('SZ399006')
    api.bars('sh157999')
    api.bars('SZ520000')
    assert calls == [(2, '899050'), (1, '000001'), (0, '399006'), (1, '157999'), (0, '520000')]


@pytest.mark.parametrize('symbol,market,code', [
    ('920001', 2, '920001'), ('BJ821001', 2, '821001'),
    ('SZ520000', 0, '520000'), ('126001', 1, '126001'),
])
def test_legacy_daily_helper_routes_every_page(symbol, market, code):
    calls = []

    def capture(category, exchange, security, start, count):
        calls.append((category, exchange, security, start, count))
        return replay('fund_day') if start == 0 else []

    api = hq.TdxHq_API()
    api.get_security_bars = capture
    api.get_k_data(symbol, '2026-10-14', '2026-12-21')
    assert calls == [(9, market, code, page * 800, 800) for page in reversed(range(10))]


def test_batch_rejects_a_reordered_snapshot_even_if_all_codes_exist():
    parser, body = packet('quotes')
    parser.setParams([(1, '000300'), (2, '899050'), (0, '000001'), (1, '000001')])
    with pytest.raises(TdxResponseError, match='identity mismatch'):
        parser.parseResponse(body)


@pytest.mark.parametrize('name', ['wrong_bj', 'wrong_index'])
def test_zero_quote_for_different_security_is_not_a_valid_response(name):
    parser, body = packet(name)
    assert body[5:11] == b'600839'
    with pytest.raises(TdxResponseError, match='identity mismatch'):
        parser.parseResponse(body)
    assert parser.parseResponse(bytes(4)) == []


def test_bond_snapshot_price_scale_and_market_overlap():
    bj = replay('bj_bond')
    assert [r['last_close'] for r in bj] == pytest.approx([99.80, 100.744, 100.1545])
    assert bj[0]['price'] == 0  # 不用昨收填无成交的现价
    rows = replay('sh_sz_bond')
    assert [r['price'] for r in rows] == pytest.approx([
        100, 76.541, 100.5245, 100, 100, 100, 89, 100, 100, 100, 100, 99.903, 99.756
    ])


def test_fund_quote_preserves_small_turnover_even_with_zero_whole_lots():
    quote, = replay('small_quote')
    assert quote['code'] == '501186' and quote['vol'] == 0
    assert quote['amount'] == 62
    for key in ('small_day', 'small_minute', 'small_five'):
        assert sum(row['amount'] for row in replay(key)) == quote['amount']


@pytest.mark.parametrize('code,total', [('118078', 147279), ('127109', 12212)])
def test_small_bond_volumes_match_history_and_all_five_minute_bars(code, total):
    bars = replay(f'bars_{code}_8')
    five = replay(f'bars_{code}_0')
    history = replay('history_' + code)
    assert len(bars) == len(history) == 240
    assert len(five) == 48
    assert sum(row['vol'] for row in bars) == total
    assert [r['vol'] for r in bars] == [r['vol'] for r in history]
    for i, row in enumerate(five):
        group = bars[i * 5:i * 5 + 5]
        assert group[-1]['datetime'] == row['datetime']
        assert sum(r['vol'] for r in group) == row['vol']


def test_small_bj_amount_and_daily_fund_volume():
    bars = replay('bars_920001_8')
    row = next(r for r in bars if r['datetime'].endswith('10:44'))
    assert row['amount'] == pytest.approx(9.28)
    assert sum(r['amount'] for r in bars) == pytest.approx(7336842, abs=0.01)
    five = replay('bars_920001_0')
    assert len(five) == 48
    for i, row in enumerate(five):
        # 分钟和五分钟独立舍入。允许五分钟合计的一个 float32 最小间距。
        ulp = math.ldexp(1.0, math.frexp(row['amount'])[1] - 24) if row['amount'] else 0.0
        assert abs(sum(r['amount'] for r in bars[i * 5:i * 5 + 5]) - row['amount']) <= ulp
    fund = replay('fund_day')
    assert fund[0]['datetime'] == '2026-10-14 15:00'
    assert [r['vol'] for r in fund[:2]] == [1, 42]
    assert fund[0]['amount'] == pytest.approx(120.90)


def test_adjusted_and_standard_bars_decode_the_same_etf_payload():
    cmd, body = packet('etf_adjusted')
    minutes = cmd.parseResponse(body)
    ordinary = hq.GetSecurityBarsCmd(None)
    ordinary.setParams(8, 1, '560050', 10080, 720)
    assert ordinary.parseResponse(body) == minutes
    for mode in ('qfq', 'hfq'):
        cmd.setParams(8, 1, '560050', 10080, 720, mode)
        assert cmd.parseResponse(body) == minutes
    five = replay('etf_five')
    assert len(five) == 144 and len(minutes) == 720
    for i, row in enumerate(five):
        group = minutes[5 * i:5 * i + 5]
        assert group[-1]['datetime'] == row['datetime']
        assert sum(r['amount'] for r in group) == row['amount']


def test_second_bar_volume_matches_last_minute():
    last = [r for r in replay('bond_seconds') if r['datetime'] > '2026-12-21 14:59:00']
    assert len(last) == 12
    assert sum(r['vol'] for r in last) == replay('bars_118078_8')[-1]['vol'] == 495


@pytest.mark.parametrize('code,close', [
    ('118078', 138.042), ('127109', 136.26), ('131810', 1.305), ('204001', 1.325),
    ('019930', 100), ('113052', 110.833), ('110085', 97.74), ('131801', 1.35),
    ('204007', 1.355), ('821001', 100.744), ('910000', 100.154), ('020863', 99.756),
    ('520000', 100.524),
])
def test_historical_bond_and_repo_prices(code, close):
    assert replay('tick_' + code)[-1]['price'] == pytest.approx(close)


@pytest.mark.parametrize('code,close,last_num', [
    ('118078', 138.042, 2), ('127109', 136.260, 7),
    ('204001', 1.325, 439), ('131810', 1.305, 29),
    ('821001', 100.744, 0),  # 仅有一条零量记录
    ('600000', 10.50, 1), ('000001', 11.77, 2), ('920001', 9.42, 0),
    ('510300', 4.065, 4064), ('159915', 2.381, 2382),
    ('560050', 0.919, 919), ('501186', 0.773, 1),
])
def test_after_close_ticks_match_dated_history_and_independent_close(code, close, last_num):
    current = replay('current_tick_' + code)
    history = replay('tick_' + code)
    assert len(current) == len(history) == (1 if code in ('821001', '501186') else 120)
    assert current[-1]['price'] == pytest.approx(close)
    assert current[-1]['num'] == last_num
    for tick, dated in zip(current, history):
        assert {k: v for k, v in tick.items() if k != 'num'} == dated


@pytest.mark.parametrize('code,close', [
    ('600000', 10.5), ('920000', 9.72), ('510300', 4.065), ('118078', 138.042), ('127109', 136.26),
])
def test_native_minute_header_is_variable_length(code, close):
    native, history = replay('minute_' + code), replay('history_' + code)
    assert len(native) == len(history) == 240
    assert [r['price'] for r in native] == [r['price'] for r in history]
    assert native[-1]['price'] == pytest.approx(close)
    assert native[-1]['vol'] == history[-1]['vol']


def test_minute_header_mismatch_and_truncation():
    cmd, body = packet('minute_600000')
    with pytest.raises(TdxResponseError):
        cmd.parseResponse(body[:-1])
    cmd.setParams(1, '600001')
    with pytest.raises(TdxResponseError):
        cmd.parseResponse(body)


@pytest.mark.parametrize('market', [4, 5, 6, 7, 8, 9, 27, 28, 29, 30, 31, 43, 44, 47, 48, 49, 62, 71, 102])
def test_extended_current_and_historical_ticks_match_close(market):
    today = replay(f'ext_tick_{market}')
    history = replay(f'ext_history_{market}')
    day, = replay(f'ext_day_{market}')
    assert [t['price'] for t in today] == [t['price'] for t in history]
    assert today[-1]['price'] == pytest.approx(day['close'], abs=0.00051)
    scale = 10000 if market in (8, 9) else 1000
    for tick in today + history:
        assert tick['price'] == tick['price_raw'] / scale
    if market in (4, 5, 6, 7, 8, 9, 28, 29, 30, 47):
        assert day['amount'] is None
        quote, = replay(f'ext_quote_{market}')
        assert day['position'] == quote['chicang']
    else:
        assert day['position'] is None


@pytest.mark.parametrize('market,code', [(47, 'IC2701'), (62, '932000')])
def test_extended_range_and_single_minute(market, code):
    cmd, body = packet('range_' + code)
    assert cmd.client is None
    rows = cmd.parseResponse(body)
    last, = replay(f'ext_last_{market}')
    assert len(rows) == 240
    missing = 'amount' if market == 47 else 'position'
    assert all(row[missing] is None for row in rows)
    for field in ('datetime', 'close', 'open', 'high', 'low', 'trade', 'amount', 'position'):
        assert rows[-1][field] == last[field]


@pytest.mark.parametrize('sample,market,code,missing', [
    ('future_three', 47, 'IC2701', 'amount'),
    ('ext_day_62', 62, '932000', 'position'),
])
def test_extended_bars_missing_numeric_column(sample, market, code, missing):
    rows = replay(sample)
    api = ExtQuotes.__new__(ExtQuotes)
    api.client = SimpleNamespace(get_instrument_bars=lambda **kwargs: rows)
    data = api.bars(9, market, code, offset=len(rows))

    assert all(row[missing] is None for row in rows)
    assert data[missing].dtype == 'float64' and data[missing].isna().all()
    assert data.groupby(data.index.date)[missing].cumsum().isna().all()
    assert (data[missing] * 10000).isna().all()
    expected = pd.DataFrame(rows).assign(**{missing: math.nan})
    pd.testing.assert_frame_equal(data.reset_index(drop=True), expected)


def test_extended_bars_preserve_partial_and_typed_missing_columns():
    expected = pd.DataFrame({
        'amount': pd.Series([None, 0], dtype=object),
        'position': pd.Series([None, None], dtype='Int64'),
        'other': [None, None],
    })
    api = ExtQuotes.__new__(ExtQuotes)
    api.client = SimpleNamespace(get_instrument_bars=lambda **kwargs: expected.copy())
    pd.testing.assert_frame_equal(api.bars(9, 62, '932000', offset=2), expected)


def test_extended_quote_missing_amount():
    cmd, body = packet('ext_quote_62')
    # 用市场 27 的证券标识合成未核定成交额的快照，保留原报文的非零金额字节。
    cmd.setParams(27, 'CES100')
    rows = cmd.parseResponse(struct.pack('<B9s', 27, b'CES100') + body[10:])
    api = ExtQuotes.__new__(ExtQuotes)
    api.client = SimpleNamespace(get_instrument_quote=lambda market, code: rows)
    data = api.quote(27, 'CES100')

    assert rows[0]['amount'] is None
    assert data['amount'].dtype == 'float64' and data['amount'].isna().all()
    assert data.groupby('market')['amount'].cumsum().isna().all()
    assert (data['amount'] * 10000).isna().all()
    pd.testing.assert_frame_equal(data, pd.DataFrame(rows).assign(amount=math.nan))


@pytest.mark.parametrize('market', [47, 62])
def test_extended_quote_keeps_reported_amount_and_chicang(market):
    rows = replay(f'ext_quote_{market}')
    api = ExtQuotes.__new__(ExtQuotes)
    api.client = SimpleNamespace(get_instrument_quote=lambda market, code: rows)
    data = api.quote(market, rows[0]['code'])
    pd.testing.assert_frame_equal(data, pd.DataFrame(rows))


def test_extended_amount_units_and_day_trade_are_not_interchangeable():
    future, = replay('ext_quote_47')
    assert future['amount'] == pytest.approx(54986812240)
    assert future['zongliang'] == sum(row['trade'] for row in replay('range_IC2701')) == 42126
    assert replay('future_three')[-1]['trade'] == 421
    assert replay('ext_day_47')[0]['trade'] == 37
    assert replay('ext_quote_8')[0]['amount'] == pytest.approx(4943277.65)
    for m in (62, 102, 31):
        amount = replay(f'ext_day_{m}')[0]['amount']
        assert replay(f'ext_quote_{m}')[0]['amount'] == pytest.approx(amount * (1 if m == 31 else 1e6))


def test_quote_list_uses_response_market_and_advances_to_next_record():
    rows = replay('list_47')
    assert [r['code'] for r in rows] == ['IC2701', 'IC2702', 'IC2703']
    assert [r['MaiChu'] for r in rows] == pytest.approx([6539.8, 6492, 6445])
    assert rows[0]['ZongJinE'] == replay('ext_quote_47')[0]['amount']
    assert [r['code'] for r in replay('list_28')] == ['AP2701', 'AP2703', 'AP2704']
    assert [r['market'] for r in replay('list_60')] == [47] * 3
    assert [r['market'] for r in replay('list_31')] == [71] * 3


def test_index_sources_and_windows_preserve_wire_values():
    for first, second in [('399006', '399102'), ('399001', '399106')]:
        a, b = replay('index_day_' + first), replay('index_day_' + second)
        assert [r['amount'] for r in a] == [r['amount'] for r in b]
        assert a[-1]['close'] != b[-1]['close']
    assert replay('index_short')[-1]['close'] == 10833.03
    assert replay('index_full')[-1]['close'] == 10833.043
    assert replay('minute_000300')[-1]['price'] == pytest.approx(3987.43)
    assert replay('history_000300')[-1]['price'] == pytest.approx(3987.46)
