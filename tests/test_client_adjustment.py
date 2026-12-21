import os
import time

import httpx
import pandas as pd
import pytest

from mootdx.reader import Reader
from mootdx.tools import reversion
from mootdx.utils import adjust
from mootdx.utils import factor
from mootdx.utils import to_data


def _prices(dates, prices):
    frame = pd.DataFrame({col: prices for col in ('open', 'high', 'low', 'close')},
                         index=pd.to_datetime(dates))
    return frame.assign(volume=100, amount=1234.5)


@pytest.fixture
def factor_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(factor, 'get_config_path', lambda name: tmp_path / name)
    return tmp_path / 'caches' / 'factor'


def test_factor_cache_separates_directions(factor_cache, monkeypatch):
    requests = []
    factor_cache.mkdir(parents=True)
    legacy = factor_cache / 'sh600036.plk'
    pd.DataFrame({'factor': ['999']}).to_pickle(legacy)
    old = legacy.read_bytes()

    def get(url):
        requests.append(url)
        value = '0.75' if url.endswith('/qfq.js') else '1.25'
        return httpx.Response(200, text='var factor={"data":[["2024-01-02","%s"]]}' % value)

    monkeypatch.setattr(httpx, 'get', get)
    assert factor.fq_factor('600036', 'qfq').factor.iloc[0] == '0.75'
    assert factor.fq_factor('sh600036', 'hfq').factor.iloc[0] == '1.25'
    assert factor.fq_factor('SH600036', 'before').factor.iloc[0] == '0.75'
    assert len(requests) == 2
    assert legacy.read_bytes() == old
    expired = time.time() - 86401
    os.utime(factor_cache / 'sh600036_qfq.plk', (expired, expired))
    factor.fq_factor('600036', '01')
    factor.fq_factor('600036', '02')
    factor.fq_factor('sh000001', 'hfq')
    factor.fq_factor('000001', 'hfq')
    assert [url.split('/company/')[1] for url in requests] == [
        'sh600036/qfq.js', 'sh600036/hfq.js', 'sh600036/qfq.js', 'sh000001/hfq.js', 'sz000001/hfq.js'
    ]


@pytest.mark.parametrize('payload', [
    '{"total":2,"data":[["1900-01-01","1"]]}',
    '{"data":[{"d":"1900-01-01","f":"1","s":"2","u":"0"}]}',
    '{"data":[{"d":"1900-01-01","f":"1","s":"1","u":"NaN"}]}',
    '{"data":[{"d":"1900-01-01","f":"1","u":"0.123"}]}',
    '{"data":[{"d":"1900-01-01","f":"2","s":"1","u":"0.123"}]}',
    '{"data":[]}', '{"data":[["2024-01-02","0"]]}', '{"data":[["2024-01-02","inf"]]}',
    '{"data":[["2024-01-02",null]]}', '{"data":[["bad","1"]]}',
    '{"data":[{"d":"2024-01-02"}]}', '{"data":[{"d":"2024-01-02","f":true}]}',
    '{"data":[["2024-01-02",1],["2024-01-02",2]]}',
])
def test_invalid_factors_are_never_cached(factor_cache, monkeypatch, payload):
    monkeypatch.setattr(httpx, 'get', lambda url: httpx.Response(200, text='var factor=' + payload))
    with pytest.raises(ValueError):
        factor.fq_factor('600036', 'qfq')
    assert not list(factor_cache.glob('*.plk'))


def test_failed_factor_request_does_not_mask_raw_prices_or_poison_cache(factor_cache, monkeypatch):
    raw = _prices(['2024-01-02'], [10.])
    marker = factor_cache / 'unexpected'
    responses = iter([
        httpx.ConnectError('offline'),
        httpx.Response(200, text=f'var factor=open({str(marker)!r}, "w")'),
        httpx.Response(200, text='var factor={"data":[{"f":"2","d":"2024-01-02"}]};\n/* comment */'),
    ])

    def get(url):
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(httpx, 'get', get)
    for _ in range(2):
        with pytest.raises(ValueError, match='factor not available'):
            reversion.factor_reversion('600036', 'qfq', raw)
        assert not marker.exists() and not list(factor_cache.glob('*.plk'))
    assert reversion.factor_reversion('600036', 'qfq', raw).close.tolist() == [5.]


def test_intraday_prices_use_same_day_factor_without_inserting_rows(monkeypatch):
    days = pd.to_datetime(['2024-01-02', '2024-01-03'])
    factors = pd.DataFrame({'factor': ['0.75', '1']}, index=days)
    monkeypatch.setattr(reversion, 'fq_factor', lambda *_: factors)
    raw = _prices(days + pd.Timedelta(hours=15), [12., 9.])
    adjusted = reversion.factor_reversion('600036', 'qfq', raw)
    assert adjusted.index.equals(raw.index)
    assert adjusted.close.tolist() == [16., 9.]


@pytest.mark.parametrize('method,expected', [('before', 8.), ('02', 12.)])
def test_sparse_factors_take_effect_at_start_of_day(monkeypatch, method, expected):
    days = pd.to_datetime(['2024-01-04', '1900-01-01'])
    values = ['1', '1.5'] if method == 'before' else ['1.5', '1']
    factors = pd.DataFrame({'factor': values}, index=days)
    monkeypatch.setattr(reversion, 'fq_factor', lambda *_: factors)
    monkeypatch.setattr(adjust, 'get_xdxr', lambda _: pytest.fail('unused stock XDXR request'))
    raw = _prices(['2024-01-04 09:31', '2024-01-02 15:00', '2024-01-04 09:31', '2024-01-05 14:00'],
                  [8., 12., 8., 8.])
    original = raw.copy()
    result = to_data(raw, symbol='600036', adjust=method)
    pd.testing.assert_frame_equal(raw, original)
    pd.testing.assert_frame_equal(result.drop(columns='factor'), _prices(raw.index, [expected] * 4))
    assert result.factor.tolist() == [float(values[i]) for i in (0, 1, 0, 0)]
    # A narrow historical window must retain the effective value from before the window.
    partial = to_data(raw.iloc[[1]], symbol='600036', adjust=method)
    pd.testing.assert_frame_equal(partial, result.iloc[[1]])


def test_no_future_factor_or_network_on_empty_input(monkeypatch):
    raw = _prices(['2024-01-02'], [10.])
    prices = pd.DataFrame({'factor': [2.]}, index=pd.to_datetime(['2024-01-03']))
    monkeypatch.setattr(reversion, 'fq_factor', lambda *_: prices)
    with pytest.raises(ValueError, match='cover'):
        reversion.factor_reversion('600036', 'hfq', raw)
    monkeypatch.setattr(adjust, 'get_xdxr', lambda _: pytest.fail('empty fund XDXR request'))
    monkeypatch.setattr(reversion, 'fq_factor', lambda *_: pytest.fail('empty factor request'))
    assert to_data(raw.iloc[:0], symbol='510300', adjust='qfq').empty


@pytest.mark.parametrize('method,expected', [('qfq', 2.), ('hfq', 12.)])
def test_fund_splits_use_existing_bars_and_skip_unrelated_events(monkeypatch, method, expected):
    raw = _prices(['2024-01-02', '2024-01-04', '2024-01-05'], [12., 6., 2.])
    events = pd.DataFrame({
        'year': 2024, 'month': 1, 'day': [5, 4, 3, 1, 6],
        'category': [11, 12, 11, 11, 11], 'suogu': [3., 99., 2., 5., 7.],
    })
    requests = []

    def get_xdxr(symbol):
        requests.append(symbol)
        return events

    monkeypatch.setattr(adjust, 'get_xdxr', get_xdxr)
    factors = pd.DataFrame({'factor': ['1']}, index=pd.to_datetime(['1900-01-01']))
    monkeypatch.setattr(reversion, 'fq_factor', lambda *_: factors)
    result = to_data(raw, symbol='sh510300', adjust=method)
    assert requests == ['510300']
    pd.testing.assert_frame_equal(result.drop(columns='factor'), _prices(raw.index, [expected] * 3))


def test_reader_daily_uses_same_price_rule_without_extra_tdx_requests(monkeypatch):
    reader = Reader.factory(market='std', tdxdir='tests/fixtures')
    monkeypatch.setattr(adjust, 'get_xdxr', lambda _: pytest.fail('unused stock XDXR request'))
    factors = pd.DataFrame({'factor': ['2']}, index=pd.to_datetime(['1900-01-01']))
    monkeypatch.setattr(reversion, 'fq_factor', lambda *_: factors)
    raw = reader.daily('688001')
    result = reader.daily('688001', adjust='QFQ')
    assert not raw.empty
    pd.testing.assert_series_equal(result.close, raw.close / 2)
    pd.testing.assert_frame_equal(result[['volume', 'amount']], raw[['volume', 'amount']])


def test_uncached_factor_preserves_retry_interval_and_attempts(monkeypatch):
    requests = []
    sleeps = []

    def handler(request):
        requests.append(request.url.path)
        if len(requests) < 5:
            raise httpx.ConnectError('offline')
        return httpx.Response(200, text='var factor={"data":[{"d":"2024-01-02","f":"2"}]}')

    client = httpx.Client
    monkeypatch.setattr(httpx, 'Client', lambda **kw: client(transport=httpx.MockTransport(handler), **kw))
    factors = adjust.fq_factor.retry_with(sleep=sleeps.append)('hfq', 'sh600036')
    assert sleeps == [2.] * 4
    assert requests == ['/realstock/company/sh600036/hfq.js'] * 5
    assert factors.columns.tolist() == ['date', 'hfq_factor']
    assert factors.hfq_factor.tolist() == ['2']


@pytest.mark.parametrize('method,expected', [('qfq', 5.), ('hfq', 20.)])
def test_legacy_to_adjust2_preserves_bars_and_date_column(monkeypatch, method, expected):
    prices = _prices(['2024-01-02', '2024-01-03'], ['10', '10'])
    prices = prices.assign(year=2024, month=1, day=[2, 3], vol=100)
    factors = pd.DataFrame({'date': pd.to_datetime(['1900-01-01']), f'{method}_factor': ['2']})
    monkeypatch.setattr(adjust, 'fq_factor', lambda **_: factors)
    result = adjust.to_adjust2(prices, 'sh600036', method)
    assert result.close.tolist() == [expected] * 2
    assert result.date.tolist() == prices.index.tolist()
    assert 'factor' not in result.columns


def test_baoli_qfq_preserves_event_order_and_inplace_api():
    raw = _prices(['2024-01-02', '2024-01-03', '2024-01-04'], [12., 11., 6.])
    events = pd.DataFrame({'peigu': [0., 2.], 'peigujia': [0., 5.], 'fenhong': [10., 0.],
                           'songzhuangu': [0., 8.]}, index=raw.index[1:])
    assert reversion.baoli_qfq(raw, events) is raw
    pd.testing.assert_frame_equal(raw, _prices(raw.index, [6.] * 3))


def test_failed_xdxr_is_not_cached_as_no_events(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from mootdx.quotes import StdQuotes
    from mootdx.exceptions import MootdxDataException

    responses = iter([None, []])
    api = StdQuotes.__new__(StdQuotes)
    api.client = SimpleNamespace(get_xdxr_info=lambda *a: next(responses), close=lambda: None)
    monkeypatch.setattr(adjust.Quotes, 'factory', lambda *a: api)
    cache = tmp_path / 'events.plk'
    monkeypatch.setattr(adjust, 'get_config_path', lambda name: cache)
    with pytest.raises(MootdxDataException, match='除权除息'):
        adjust.get_xdxr('510300')
    assert not cache.exists()
    assert adjust.get_xdxr('510300').empty
    assert cache.exists()


def test_client_dates_are_shanghai_calendar_days_and_guard_repeat_adjustment(monkeypatch):
    from mootdx.adjustment import local_adjusted_bars

    factors = pd.DataFrame({'factor': ['2', '1']}, index=pd.to_datetime(['1900-01-01', '2024-01-05']))
    monkeypatch.setattr(reversion, 'fq_factor', lambda *_: factors)
    raw = _prices(['2024-01-04 16:00+00:00'], [12.])
    result = reversion.factor_reversion('600036', 'qfq', raw)
    assert result.close.iloc[0] == 12
    with pytest.raises(ValueError, match='已经复权'):
        local_adjusted_bars(result, pd.DataFrame())
    raw = raw.reset_index(drop=True).assign(date=20240105)
    assert reversion.factor_reversion('600036', 'qfq', raw).close.iloc[0] == 12
    with pytest.raises(ValueError, match='日期'):
        reversion.factor_reversion('600036', 'qfq', raw.assign(date=pd.NaT))


@pytest.mark.parametrize('method,cash,expected', [
    ('qfq', ('0.123', '0'), [4.736, 4.738]),
    ('hfq', ('0.757', '0.880'), [5.616, 5.618]),
])
def test_etf_cash_dividend_is_not_lost_when_factor_is_one(factor_cache, monkeypatch, method, cash, expected):
    import json

    rows = [{'d': date, 'f': '1', 's': '1', 'u': value}
            for date, value in zip(['2025-06-18', '2026-01-19'], cash)]
    response = httpx.Response(200, text='var fund=' + json.dumps({'data': rows[::-1]}))
    monkeypatch.setattr(httpx, 'get', lambda url: response)
    monkeypatch.setattr(adjust, 'get_xdxr', lambda symbol: pd.DataFrame())
    prices = _prices(['2026-01-16 15:00', '2026-01-19 15:00'], [4.859, 4.738])
    for _ in range(2):
        result = to_data(prices, symbol='510300', adjust=method)
        assert result.close.tolist() == pytest.approx(expected)
        assert result.factor.tolist() == [1., 1.]
        pd.testing.assert_frame_equal(prices[['volume', 'amount']], result[['volume', 'amount']])
