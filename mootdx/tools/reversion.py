import pandas as pd

from mootdx.adjustment import _dates
from mootdx.utils.factor import _direction
from mootdx.utils.factor import fq_factor

_OHLC = ('open', 'high', 'low', 'close')


def _days(frame):
    # 兼容历史调用方以日期字符串作为索引的表。
    if (not isinstance(frame.index, pd.DatetimeIndex) and not pd.api.types.is_numeric_dtype(frame.index.dtype)
            and not {'datetime', 'date', 'year'}.intersection(frame.columns)):
        frame = frame.set_axis(pd.DatetimeIndex(frame.index))
    return _dates(frame)


def _adjust_prices(raw, values, method):
    result = raw.copy()
    for col in _OHLC:
        result[col] = raw[col] / values if method == 'qfq' else raw[col] * values
    return result


def _apply_factor(raw, factors, method):
    # Sina d is the first effective day, even when it precedes the first requested bar.
    if factors.empty or 'factor' not in factors:
        raise ValueError(f'sina {method} factor not available')
    aligned = factors.astype(float).sort_index().reindex(_days(raw), method='ffill')
    if aligned.isna().to_numpy().any():
        raise ValueError(f'sina {method} factor does not cover the requested dates')
    values = aligned['factor'].to_numpy()
    if 'cash' in aligned:
        # 已校验价格与份额乘数均为 1，前复权扣除后续分红，后复权加回累计分红。
        cash = aligned['cash'].to_numpy()
        offset = -cash if method == 'qfq' else cash
        result = raw.copy()
        for col in _OHLC:
            result[col] = raw[col] + offset
    else:
        result = _adjust_prices(raw, values, method)
    result['factor'] = values
    result.attrs['mootdx'] = dict(
        raw.attrs.get('mootdx', {}), adjustment_basis='client_legacy', adjust_mode=method,
        fact_table_eligible=False, point_in_time=False,
    )
    return result


def factor_reversion(symbol: str, method: str = 'qfq', raw: pd.DataFrame = None) -> pd.DataFrame:
    """按生效日复权 OHLC，保留原始 factor 列。基金现金分红另按对应方向加减。"""
    if raw is None or raw.empty:
        return raw
    method = _direction(method)
    return _apply_factor(raw, fq_factor(symbol, method), method)


def _reversion(bfq_data, xdxr_data, type_):
    if len(xdxr_data) <= 0:
        return bfq_data

    """使用数据库数据进行复权"""
    info = xdxr_data.query('category==1')
    bfq_data = bfq_data.assign(if_trade=1)

    if len(info) > 0:
        # 有除权数据
        data = pd.concat([bfq_data, info.loc[bfq_data.index[0]: bfq_data.index[-1], ['category']]], axis=1)
        data['if_trade'] = data['if_trade'].fillna(0)

        data = data.ffill()
        data = pd.concat(
            [data, info.loc[bfq_data.index[0]: bfq_data.index[-1], ['fenhong', 'peigu', 'peigujia', 'songzhuangu']]],
            axis=1)
    else:
        data = pd.concat([bfq_data, info.loc[:, ['category', 'fenhong', 'peigu', 'peigujia', 'songzhuangu']]], axis=1)

    # 数据补全
    data = data.fillna(0)

    # 计算前日收盘
    data['preclose'] = (data['close'].shift(1) * 10 - data['fenhong'] + data['peigu'] * data['peigujia']) / (
        10 + data['peigu'] + data['songzhuangu'])

    # 前复权
    if type_.lower() in ['01', 'qfq']:
        data['adj'] = (data['preclose'].shift(-1) / data['close']).fillna(1)[::-1].cumprod()
        # ohlc 数据进行复权计算
        for col in ['open', 'high', 'low', 'close', 'preclose']:
            data[col] = data[col] * data['adj']

    # 后复权
    if type_.lower() in ['02', 'hfq']:
        data['adj'] = (data['preclose'].shift(-1) / data['close']).fillna(1).cumprod()
        for col in ['open', 'high', 'low', 'close', 'preclose']:
            data[col] = data[col] / data['adj']

    # data["volume"] = data.get("volume", data.get("vol"))
    data['volume'] = data['volume'] / data['adj']
    # data['volume'] = data['volume'] / data['adj'] if 'volume' in data.columns else data['vol'] / data['adj']

    try:
        # 大该是涨跌幅
        data['high_limit'] = data['high_limit'] * data['adj']
        data['low_limit'] = data['low_limit'] * data['adj']
    except Exception:
        pass

    data = data.query('if_trade==1 and open != 0')
    data = data.drop(['fenhong', 'peigu', 'peigujia', 'songzhuangu', 'if_trade', 'category'], axis=1, errors='ignore')

    return data


def etf_reversion(data, xdxr, adjust='01'):
    """Apply category 11 splits to existing bars, including multiple splits per window."""
    if data.empty or xdxr is None or xdxr.empty:
        return data
    events = xdxr.loc[xdxr['category'] == 11]
    if events.empty:
        return data

    days = _days(data)
    ratios = events['suogu'].astype(float).set_axis(_days(events))
    ratios = ratios.loc[(ratios.index >= days.min()) & (ratios.index <= days.max())]
    if ratios.empty:
        return data
    if not ((ratios > 0) & (ratios < float('inf'))).all():
        raise ValueError('invalid ETF split ratio')

    cumulative = ratios.groupby(level=0).prod().cumprod()
    effective = cumulative.reindex(days, method='ffill', fill_value=1.).to_numpy()
    method = _direction(adjust)
    # The split is already reflected in the bar on its effective day.
    values = cumulative.iloc[-1] / effective if method == 'qfq' else effective
    return _adjust_prices(data, values, method)


def _fund_code(symbol):
    code = symbol[2:] if symbol[:2].lower() in ('sh', 'sz', 'bj') else symbol
    return code if code.startswith(('15', '16', '50', '51')) else None


def reversion(symbol, stock_data, xdxr, type_='01'):
    if xdxr is not None and _fund_code(symbol):
        stock_data = etf_reversion(stock_data, xdxr, type_)
    return factor_reversion(symbol=symbol, raw=stock_data, method=type_)


def baoli_qfq(df, xdxr):
    """Apply the historical per-event formula in place, in the supplied event order."""
    columns = list(_OHLC)
    for event in xdxr.itertuples():
        before = df.index < event.Index
        prices = df.loc[before, columns]
        df.loc[before, columns] = (prices * 10 - event.fenhong + event.peigu * event.peigujia) / (
            10 + event.peigu + event.songzhuangu
        )
    return df
