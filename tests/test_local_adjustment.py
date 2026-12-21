"""手算除权样例，与在线行情和第三方因子无关。"""

import numpy as np
import pandas as pd
import pytest

from mootdx.adjustment import adjustment_factors, local_adjusted_bars


def _bars(dates, close):
    index = pd.to_datetime(dates) + pd.Timedelta(hours=15)
    data = {key: np.array(close, dtype=float) + diff
            for key, diff in [('open', 0.5), ('high', 1), ('low', -1), ('close', 0)]}
    data.update(vol=12, volume=12, amount=1234.5)
    return pd.DataFrame(data, index=index)


def _events(*rows):
    return pd.DataFrame(rows, columns=['date', 'fenhong', 'songzhuangu', 'peigu', 'peigujia']).assign(category=1)


def test_ex_date_and_no_phantom_trading_rows():
    # 10 股派 2 元、送 3 股、配 2 股（每股 6 元）。14 元调整为 (140 - 2 + 12) / 15 = 10。
    bars = _bars(['2024-01-02', '2024-01-05'], [14, 10])
    bars.attrs['mootdx'] = {'category': 9, 'symbol': '600000', 'fact_table_eligible': True}
    original = bars.copy()
    events = _events(('2024-01-03', 2, 3, 2, 6)).set_index('date')
    events.index = pd.to_datetime(events.index)
    qfq = local_adjusted_bars(bars, events)
    hfq = local_adjusted_bars(bars, events, 'hfq')
    np.testing.assert_allclose(qfq.close, [10, 10])
    np.testing.assert_allclose(hfq.close, [14, 14])
    np.testing.assert_allclose(qfq.high, [16 / 1.5, 11])
    np.testing.assert_allclose(hfq.low, [13, 12.5])
    np.testing.assert_allclose(hfq.open, [14.5, 14.75])
    for output in (qfq, hfq):
        pd.testing.assert_frame_equal(output[['vol', 'volume', 'amount']], bars[['vol', 'volume', 'amount']])
        meta = output.attrs['mootdx']
        assert (meta['adjustment_basis'], meta['symbol']) == ('local_xdxr', '600000')
        assert not meta['point_in_time'] and not meta['fact_table_eligible']
    pd.testing.assert_frame_equal(bars, original)
    assert bars.attrs['mootdx']['fact_table_eligible'] is True


def test_same_day_composition_stays_in_wire_order_and_uses_unrounded_prices():
    # 21 → 20（现金）→ 10（送股）→ 8.8（配股）→ 8.4（现金）。送、配同日。
    events = _events((20240105, 4, 0, 0, 0), (20240104, 0, 10, 0, 0),
                     (20240103, 10, 0, 0, 0), (20240104, 0, 0, 2.5, 4))
    factors = adjustment_factors(events)
    assert factors.index.strftime('%Y%m%d').tolist() == ['20240103', '20240104', '20240105']
    np.testing.assert_allclose(factors[['qfq_scale', 'qfq_offset']], [[.4, 0], [.4, .4], [1, -.4]], atol=1e-14)
    np.testing.assert_allclose(factors[['hfq_scale', 'hfq_offset']], [[1, 1], [2.5, -1], [2.5, 0]], atol=1e-14)
    dates = ['2024-01-05', '2024-01-02', '2024-01-04', '2024-01-03']
    bars = _bars(dates, [8.4, 21, 8.8, 20])
    np.testing.assert_allclose(local_adjusted_bars(bars, events).close, [8.4] * 4)
    np.testing.assert_allclose(local_adjusted_bars(bars, events, 'hfq').close, [21] * 4)


def test_event_window_and_protocol_calendar_columns():
    events = pd.DataFrame(dict(
        year=2024, month=1, day=[1, 2, 3, 4, 5], category=[1, 1, 11, 1, 1],
        fenhong=[10, 20, None, 30, 40], songzhuangu=0, peigu=0, peigujia=0,
    ))
    bars = _bars(['2024-01-02', '2024-01-03', '2024-01-04'], [15, 16, 13])
    bars = bars.rename_axis('datetime').reset_index()
    np.testing.assert_allclose(local_adjusted_bars(bars, events).close, [12, 13, 13])
    np.testing.assert_allclose(local_adjusted_bars(bars, events, 'hfq').close, [17, 18, 18])
    first = local_adjusted_bars(bars, events, 'hfq', start_date=20240103)
    assert first.close.tolist() == [15, 16, 16]
    last = local_adjusted_bars(bars, events, anchor_date='2024-01-03')
    assert last.close.tolist() == [15, 16, 13]
    assert last.attrs['mootdx']['anchor_date'] == 20240103
    # 若要与全历史口径对照，允许显式指定超出行情片段的事件窗口。
    np.testing.assert_allclose(local_adjusted_bars(bars, events, anchor_date=20240105).close, [8, 9, 9])


def test_non_trading_anchor_and_local_calendar_preserve_missing_prices():
    bars = _bars(['2024-01-05', '2024-01-08'], [13, 10])
    bars.index = bars.index.normalize().tz_localize('Asia/Shanghai').tz_convert('UTC')
    bars.loc[bars.index[0], 'open'] = np.nan
    events = _events((20240105, 10, 0, 0, 0), (20240106, 30, 0, 0, 0), (20240108, 20, 0, 0, 0))
    qfq = local_adjusted_bars(bars, events, anchor_date='2024-01-07')
    hfq = local_adjusted_bars(bars, events, 'hfq', start_date=20240106, anchor_date=20240107)
    assert qfq.close.tolist() == [10, 10]
    assert hfq.close.tolist() == [13, 13]
    assert np.isnan(qfq.open.iloc[0])
    pd.testing.assert_index_equal(qfq.index, bars.index)


@pytest.mark.parametrize('events', [pd.DataFrame(), pd.DataFrame({'category': [11]})])
def test_no_dividend_events_and_no_prices(events):
    bars = _bars(['2024-01-02'], [15])
    pd.testing.assert_frame_equal(local_adjusted_bars(bars, events), bars)
    assert adjustment_factors(events).empty
    assert local_adjusted_bars(pd.DataFrame(), events).empty


def test_invalid_inputs_are_not_interpreted_as_no_action():
    bars = _bars(['2024-01-02', '2024-01-03'], [15, 13])
    events = _events(('2024-01-03', 20, 0, 0, 0))
    with pytest.raises(ValueError, match='start_date'):
        adjustment_factors(events, start_date='2024-01-04', anchor_date='2024-01-03')
    with pytest.raises(ValueError, match='日期'):
        adjustment_factors(events.assign(date=pd.NaT))
    with pytest.raises(ValueError, match='category'):
        adjustment_factors(events.assign(category=None))
    with pytest.raises(ValueError, match='peigujia'):
        adjustment_factors(events.drop(columns=['peigujia']))
    for invalid in (None, -1, np.inf):
        with pytest.raises(ValueError, match='非负有限'):
            adjustment_factors(events.assign(fenhong=invalid))
    with pytest.raises(TypeError, match='xdxr'):
        local_adjusted_bars(bars, None)
    with pytest.raises(TypeError, match='bars'):
        local_adjusted_bars(None, events)
    with pytest.raises(ValueError, match='open'):
        local_adjusted_bars(bars.drop(columns=['open']), events)
    with pytest.raises(ValueError, match='每天'):
        local_adjusted_bars(pd.concat([bars, bars]), events)
    with pytest.raises(ValueError, match='已经复权'):
        local_adjusted_bars(local_adjusted_bars(bars, events), events)
    bars.attrs['mootdx'] = {'category': 5}
    with pytest.raises(ValueError, match='单日'):
        local_adjusted_bars(bars, events)


def test_reject_mixed_or_inconsistent_security_codes():
    bars = _bars(['2024-01-02', '2024-01-04'], [12, 11]).assign(code='600036')
    events = _events(('2024-01-03', 10, 0, 0, 0), ('2024-01-03', 40, 0, 0, 0))
    events['code'] = ['600036', '000001']
    with pytest.raises(ValueError, match='单只证券'):
        adjustment_factors(events)
    with pytest.raises(ValueError, match='证券代码不一致'):
        local_adjusted_bars(bars, events.iloc[1:])
