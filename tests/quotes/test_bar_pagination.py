from types import SimpleNamespace

import pandas as pd
import pytest

from mootdx import quotes


@pytest.mark.parametrize('method,size', [('bars', 800), ('index', 800), ('index_bars', 800),
                                         ('adjusted_bars', 800), ('extended', 700)])
@pytest.mark.parametrize('scenario', ['single', 'short', 'all'])
def test_requests_and_waits(monkeypatch, method, size, scenario):
    trace = []
    monkeypatch.setattr(quotes, 'time', SimpleNamespace(sleep=lambda s: trace.append(('wait', s))))

    def fetch(category, market, code, start, count, *unused):
        assert (category, market, code) == (9, 47 if method == 'extended' else 1, symbol)
        trace.append((start, count))
        if start > 4 and scenario == 'short':
            count = 2
        return [{'n': i} for i in reversed(range(start, start + count))]

    client = SimpleNamespace(
        get_security_bars=fetch, get_index_bars=fetch, get_instrument_bars=fetch, get_server_adjusted_bars=fetch,
        auto_retry=True, raise_exception=False, connect=lambda *a, **kw: True, close=lambda: None,
    )
    monkeypatch.setattr(quotes, 'ServerAdjustedTdxHqAPI', lambda **kw: client)
    cls = quotes.ExtQuotes if method == 'extended' else quotes.StdQuotes
    api = cls.__new__(cls)
    api.server = ('127.0.0.1', 7709)
    api.client = client
    symbol = '000001' if method.startswith('index') else '600036'
    options = {'market': 47} if cls is quotes.ExtQuotes else {}
    call = getattr(api, 'bars' if method == 'extended' else method)
    result = call(symbol=symbol, frequency=9, start=4, offset=size if scenario == 'single' else 2 * size + 3, **options)

    expected = [(4, size)]
    rows = size
    if scenario != 'single':
        expected.extend([('wait', 0.3), (4 + size, size)])
        rows += 2 if scenario == 'short' else size
    if scenario == 'all':
        expected.extend([('wait', 0.3), (4 + 2 * size, 3)])
        rows += 3
    assert trace == expected
    assert result.n.tolist() == list(reversed(range(4, 4 + rows)))


def test_extended_retries_whole_operation_on_error_or_empty():
    waits = []
    replies = iter([ValueError(), [], [{'close': 1}]])

    def fetch(**kwargs):
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply

    api = quotes.ExtQuotes.__new__(quotes.ExtQuotes)
    api.client = SimpleNamespace(get_instrument_bars=fetch)
    result = api.bars.retry_with(sleep=waits.append)(api, 9, 47, 'IFL0', offset=1)
    assert result.close.tolist() == [1]
    assert len(waits) == 2
    assert all(1 <= delay <= 10 for delay in waits)


def test_snapshot_metrics_use_one_response_and_keep_native_units():
    calls = []

    def snapshot(symbols):
        calls.append(symbols)
        book = {f'{side}_vol{i}': i * weight for side, weight in [('bid', 1), ('ask', 2)] for i in range(1, 6)}
        return [dict(book, price=11, last_close=10), dict(book, price=11, last_close=0, bid_vol1=None)]

    api = quotes.StdQuotes.__new__(quotes.StdQuotes)
    api.client = SimpleNamespace(get_security_quotes=snapshot)
    symbols = ['600036', '000001']
    before = api.quotes(symbols)
    result = api.quotes(symbols, include_metrics=True)
    assert len(calls) == 2 and calls[0] == calls[1]
    assert 'change' not in before
    pd.testing.assert_frame_equal(before, result[before.columns])
    assert result.change.iloc[0] == 1 and result.change_pct.iloc[0] == 10
    assert result.bid_total_vol.iloc[0] == 15 and result.ask_total_vol.iloc[0] == 30
    assert pd.isna(result.change_pct.iloc[1]) and pd.isna(result.bid_total_vol.iloc[1])


@pytest.mark.parametrize('mode', [None, 'none', 'bfq', ''])
def test_unadjusted_metadata(mode):
    api = quotes.StdQuotes.__new__(quotes.StdQuotes)
    api.client = SimpleNamespace(get_security_bars=lambda *args: [{'close': 10}])
    meta = api.bars('600036', adjust=mode).attrs['mootdx']
    assert meta['adjustment_basis'] == 'raw' and meta['fact_table_eligible']


def test_stock_all_stops_on_missing_first_market():
    api = quotes.StdQuotes.__new__(quotes.StdQuotes)
    calls = []
    api.stocks = calls.append
    with pytest.raises(ValueError):
        api.stock_all()
    assert calls == [0]
