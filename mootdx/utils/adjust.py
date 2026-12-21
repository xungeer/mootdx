import httpx
import pandas as pd
from tenacity import retry
from tenacity import stop_after_attempt
from tenacity import wait_fixed

from mootdx import get_config_path
from mootdx.cache import file_cache
from mootdx.consts import return_last_value
from mootdx.quotes import Quotes
from mootdx.tools.reversion import _OHLC
from mootdx.tools.reversion import _apply_factor
from mootdx.tools.reversion import _fund_code
from mootdx.tools.reversion import reversion
from mootdx.utils.factor import _fetch_factor


@retry(wait=wait_fixed(2), retry_error_callback=return_last_value, stop=stop_after_attempt(5))
def fq_factor(method: str, symbol: str) -> pd.DataFrame:
    """不读写缓存。返回日期和对应方向的因子，现金分红型基金另有 cash 列。"""
    method = 'hfq' if method == 'hfq' else 'qfq'
    with httpx.Client(verify=False) as client:
        data = _fetch_factor(client.get, symbol, method)
    return data.rename(columns={'factor': f'{method}_factor'}).reset_index()


def get_xdxr(symbol):
    @file_cache(filepath=get_config_path(f'xdxr/{symbol}.plk'), refresh_time=3600 * 24)
    def _xdxr(symbol):
        client = Quotes.factory('std')
        try:
            xdxr = client.xdxr(symbol=symbol)
        finally:
            client.close()
        if xdxr.empty:
            return xdxr

        xdxr['code'] = symbol
        xdxr['date'] = pd.to_datetime(xdxr[['year', 'month', 'day']])
        return xdxr.set_index('date')

    return _xdxr(symbol)


def to_adjust(temp_df, symbol=None, adjust=None):
    if temp_df.empty:
        return temp_df
    fund = _fund_code(symbol)
    xdxr = get_xdxr(fund) if fund else None
    return reversion(symbol, temp_df, xdxr, adjust)


def to_adjust2(temp_df, symbol=None, adjust=None):
    """Compatibility API returning a date column and no factor column."""
    data = temp_df.assign(volume=temp_df['vol'], date=pd.to_datetime(temp_df[['year', 'month', 'day']]))
    data = data.set_index('date')
    if adjust not in ('hfq', 'qfq'):
        return data
    data = data.astype(dict.fromkeys((*_OHLC, 'volume'), float))
    factors = fq_factor(symbol=symbol, method=adjust).set_index('date')
    result = _apply_factor(data, factors.rename(columns={f'{adjust}_factor': 'factor'}), adjust)
    return result.drop(columns='factor').reset_index()
