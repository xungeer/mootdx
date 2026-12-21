import json

import httpx
import pandas as pd

from mootdx.cache import file_cache
from mootdx.logger import logger
from mootdx.utils import _client_adjustment
from mootdx.utils import get_config_path
from mootdx.utils import get_stock_market


def _direction(method):
    direction = _client_adjustment(method)
    if direction:
        return direction
    raise ValueError(f'Unknown adjustment method: {method!r}')


def _fetch_factor(get, symbol, method):
    """Read the JSON assignment only. Sina may append a comment on the next line."""
    response = get(f'https://finance.sina.com.cn/realstock/company/{symbol}/{method}.js')
    if response.is_error:
        response.raise_for_status()
    line = response.text.strip().partition('\n')[0]
    payload = json.loads(line.split('=', 1)[-1].strip().removesuffix(';'))
    rows = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError(f'sina {method} factor not available')

    if payload.get('total') is not None and int(payload['total']) != len(rows):
        raise ValueError(f'incomplete sina {method} factors')

    data = pd.DataFrame(rows)
    if isinstance(rows[0], dict):
        data = data.rename(columns={'d': 'date', 'f': 'factor', 'u': 'cash'})
        columns = ['date', 'factor']
        if 's' in data or 'cash' in data:
            # 510300 的现金分红单列为 u。非单位份额系数与通达信折算可能重叠。
            if 's' not in data or 'cash' not in data:
                raise ValueError('incomplete sina fund adjustment')
            scale = pd.to_numeric(data['s'].astype(str))
            cash = pd.to_numeric(data['cash'].astype(str))
            if not scale.eq(1).all() or not cash.between(0, float('inf'), inclusive='left').all():
                raise ValueError('invalid or unsupported sina fund adjustment')
            columns.append('cash')
        data = data.reindex(columns=columns)
    else:
        data.columns = ['date', 'factor']
    data['date'] = pd.to_datetime(data['date'], format='%Y-%m-%d')
    values = pd.to_numeric(data['factor'].astype(str))
    if data.date.isna().any() or not values.between(0, float('inf'), inclusive='neither').all():
        raise ValueError(f'invalid sina {method} factor')
    if 'cash' in data and not values.eq(1).all():
        raise ValueError('unsupported mixed sina price and cash factors')
    return data.set_index('date', verify_integrity=True)


def fq_factor(symbol: str, method: str) -> pd.DataFrame:
    """Cache Sina's original factor strings by exchange, security and direction for 24 hours."""
    method = _direction(method)
    symbol = symbol.lower()
    if not symbol.isalnum():
        raise ValueError(f'Invalid symbol: {symbol!r}')
    market = get_stock_market(symbol, string=True)
    if not symbol.startswith(market):
        symbol = market + symbol

    # The legacy symbol-only cache cannot identify its direction. Leave it untouched.
    cache_file = get_config_path(f'caches/factor/{symbol}_{method}.plk')

    @file_cache(filepath=cache_file, refresh_time=3600 * 24)
    def _factor():
        return _fetch_factor(httpx.get, symbol, method)

    try:
        return _factor()
    except (json.JSONDecodeError, httpx.ConnectError) as ex:
        # A transient failure must not become a 24-hour negative cache entry.
        logger.error(ex)
        return pd.DataFrame()


if __name__ == '__main__':
    print(fq_factor('600036', 'qfq'))
