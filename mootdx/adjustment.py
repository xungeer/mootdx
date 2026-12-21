"""用已有的不复权日线和权息记录计算股票复权价格，不联网、不读写缓存。"""

import numpy as np
import pandas as pd

from mootdx.adjusted import normalize_anchor_date

__all__ = ['adjustment_factors', 'local_adjusted_bars']

_PRICES = ['open', 'high', 'low', 'close']
_TERMS = ['fenhong', 'songzhuangu', 'peigu', 'peigujia']
_FACTORS = ['qfq_scale', 'qfq_offset', 'hfq_scale', 'hfq_offset']


def _symbol(frame):
    """仅在表提供证券标识时核对，避免把多只证券的事件累加在一起。"""
    symbol = frame.attrs.get('mootdx', {}).get('symbol')
    if 'code' in frame and len(frame):
        codes = frame['code'].dropna().unique()
        if len(codes) > 1:
            raise ValueError('请按单只证券分别计算复权')
        if len(codes):
            code = str(codes[0])[-6:].zfill(6)
            if symbol and code != symbol:
                raise ValueError('证券代码与来源不一致')
            symbol = code
    return symbol


def _dates(frame):
    """统一按交易所当地日期对齐，保留原表中 15:00 等时间信息。"""
    if isinstance(frame.index, pd.DatetimeIndex):
        days = frame.index
    elif 'date' in frame or 'datetime' in frame:
        values = frame['date' if 'date' in frame else 'datetime']
        if pd.api.types.is_numeric_dtype(values):
            values = values.astype(str)
        days = pd.DatetimeIndex(pd.to_datetime(values))
    elif {'year', 'month', 'day'}.issubset(frame):
        days = pd.DatetimeIndex(pd.to_datetime(frame[['year', 'month', 'day']]))
    else:
        raise ValueError('需要 DatetimeIndex、date、datetime 或 year/month/day 日期列')
    if days.hasnans:
        raise ValueError('日期不能缺失')
    if days.tz is not None:
        days = days.tz_convert('Asia/Shanghai').tz_localize(None)
    return days.normalize().rename('date')


def adjustment_factors(xdxr, *, start_date=None, anchor_date=None):
    """计算单只股票的累计复权系数，返回按事件日期升序排列的 DataFrame。

    只使用 category=1 的除权除息记录。同日多条按输入顺序复合成一行。
    start_date 和 anchor_date 限定有效事件的闭区间，缺省端点不限。
    价格 = 原价 × scale + offset。前复权取交易日之后首行的 qfq 系数，
    后复权取交易日或之前末行的 hfq 系数。找不到对应行时保持原价。
    """
    start = normalize_anchor_date(start_date)
    end = normalize_anchor_date(anchor_date)
    if start and end and start > end:
        raise ValueError('start_date 不能晚于 anchor_date')
    if not isinstance(xdxr, pd.DataFrame):
        raise TypeError('xdxr 必须是单只股票的权息 DataFrame')
    symbol = _symbol(xdxr)
    events = xdxr
    if len(xdxr):
        if 'category' not in xdxr:
            raise ValueError('权息表缺少 category')
        category = pd.to_numeric(xdxr['category'])
        if category.isna().any():
            raise ValueError('权息类别 category 不能缺失')
        events = xdxr.loc[category == 1]
    if len(events):
        days = _dates(events)
        keep = np.ones(len(days), dtype=bool)
        if start:
            keep &= days >= pd.Timestamp(str(start))
        if end:
            keep &= days <= pd.Timestamp(str(end))
        events = events.loc[keep]
        days = days[keep]
    if not len(events):
        return pd.DataFrame(index=pd.DatetimeIndex([], name='date'), columns=_FACTORS, dtype=float)
    if not set(_TERMS).issubset(events):
        raise ValueError('除权除息记录需要 fenhong、songzhuangu、peigu、peigujia')
    order = days.argsort(kind='stable')
    days = days[order]
    terms = events[_TERMS].to_numpy(dtype=float, na_value=np.nan)[order]
    if not np.isfinite(terms).all() or (terms < 0).any():
        raise ValueError('除权除息参数必须是非负有限数值')
    cash, bonus, rights, price = terms.T
    # 每十股分派。单次前复权为 (原价 - c) / m，后复权为其逆运算。
    m = 1 + (bonus + rights) / 10
    c = (cash - rights * price) / 10
    # 前复权按日期倒序累积，后复权按正序累积。同日分别取首行和末行。
    front = 1 / m[::-1].cumprod()[::-1]
    front_offset = -(front * c)[::-1].cumsum()[::-1]
    back = m.cumprod()
    back_offset = (np.r_[1., back[:-1]] * c).cumsum()
    first = ~days.duplicated(keep='first')
    last = ~days.duplicated(keep='last')
    values = np.column_stack((front[first], front_offset[first], back[last], back_offset[last]))
    result = pd.DataFrame(values, index=days[first], columns=_FACTORS)
    if symbol:
        result.attrs['mootdx'] = {'symbol': symbol}
    return result


def local_adjusted_bars(bars, xdxr, adjust='qfq', *, start_date=None, anchor_date=None):
    """为单只股票的原始日线计算前复权（qfq）或后复权（hfq），返回新表。

    默认只使用首末交易日之间（含两端）的 category=1 权息记录。显式指定
    start_date 和 anchor_date 只筛选事件，不裁剪 K 线。按日期而非行号应用，
    只改开高低收，不舍入，不补交易日。没有权息记录时需传空 DataFrame。
    不处理基金份额折算，结果并非历史时点可见数据。
    """
    if adjust not in ('qfq', 'hfq'):
        raise ValueError("adjust 仅支持 'qfq' 或 'hfq'")
    if not isinstance(bars, pd.DataFrame):
        raise TypeError('bars 必须是单只股票的日线 DataFrame')
    meta = bars.attrs.get('mootdx', {})
    if meta.get('adjustment_basis', 'raw') != 'raw' or meta.get('adjust_mode') not in (None, 'none', 'bfq'):
        raise ValueError('不能对已经复权的行情再次复权')
    if meta.get('category') not in (None, 4, 9) or meta.get('period_param') not in (None, 1):
        raise ValueError('仅支持单日 K 线')
    if len(bars):
        if not set(_PRICES).issubset(bars):
            raise ValueError('日线需要 open、high、low、close')
        days = _dates(bars)
        if days.has_duplicates:
            raise ValueError('单只股票每天只能有一条日线')
        if start_date is None:
            start_date = days.min()
        if anchor_date is None:
            anchor_date = days.max()

    factors = adjustment_factors(xdxr, start_date=start_date, anchor_date=anchor_date)
    symbol = _symbol(bars)
    event_symbol = _symbol(factors)
    if symbol and event_symbol and symbol != event_symbol:
        raise ValueError('日线与权息记录的证券代码不一致')
    result = bars.copy()
    if len(bars) and len(factors):
        # 在有序事件日中批量定位。末尾的恒等变换兼顾越界的前复权和 -1 的后复权。
        pos = factors.index.searchsorted(days, side='right')
        if adjust == 'hfq':
            pos -= 1
        coeff = factors[[f'{adjust}_scale', f'{adjust}_offset']].to_numpy()
        scale, offset = np.vstack((coeff, [1., 0.]))[pos].T
        prices = bars[_PRICES].to_numpy(dtype=float, na_value=np.nan)
        result[_PRICES] = prices * scale[:, None] + offset[:, None]

    result.attrs['mootdx'] = dict(
        meta, adjustment_basis='local_xdxr', adjust_mode=adjust, fact_table_eligible=False,
        start_date=normalize_anchor_date(start_date) or None, anchor_date=normalize_anchor_date(anchor_date) or None,
        anchor_date_semantics='event_cutoff', point_in_time=False,
    )
    return result
