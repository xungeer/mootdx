import hashlib
from collections import OrderedDict
from pathlib import Path
from struct import Struct
from typing import TYPE_CHECKING, Any

from tqdm import tqdm

from mootdx._protocol.constants import BJ_A_STOCK_PREFIXES, BJ_BOND_PREFIXES
from mootdx.consts import FREQUENCY
from mootdx.consts import MARKET_BJ
from mootdx.consts import MARKET_SH
from mootdx.consts import MARKET_SZ
from mootdx.logger import logger

if TYPE_CHECKING:
    from pandas import DataFrame as _Frame
else:
    _Frame = Any


def get_stock_markets(symbols=None):
    assert isinstance(symbols, list), 'stock code need list type'
    return [list(split_stock_symbol(code)) for code in symbols]


_MARKETS = {'sh': MARKET_SH, 'sz': MARKET_SZ, 'bj': MARKET_BJ}
_BJ_PREFIXES = BJ_A_STOCK_PREFIXES | BJ_BOND_PREFIXES


def get_stock_market(symbol='', string=False):
    """优先使用显式市场前缀，其次按代码推断。返回市场 ID 或小写市场名。"""
    assert isinstance(symbol, str), 'stock code need str type'
    if symbol[:2].lower() in _MARKETS:
        market = symbol[:2].lower()
    elif symbol[:2] in _BJ_PREFIXES or symbol.startswith('899'):
        market = 'bj'
    elif symbol.startswith(('132', '204')):
        market = 'sh'
    elif symbol.startswith(('00', '12', '13', '18', '15', '16', '20', '30', '39', '115')):
        market = 'sz'
    else:
        market = 'sh'
    return _MARKETS[market] if string is False else market


def split_stock_symbol(symbol, *, index=False):
    """显式市场前缀只移除一次。裸 000001 在证券与指数接口含义不同。"""
    market = get_stock_market(symbol)
    if symbol[:2].lower() in _MARKETS:
        return market, symbol[2:]
    if index and not symbol.startswith('899'):
        market = MARKET_SH if symbol.startswith(('00', '88', '99', '89')) else MARKET_SZ
    return market, symbol


def gpcw(filepath):
    """兼容旧的 264 字段格式，仅返回第一只证券的代码和数据。"""
    header, entry, fields = Struct('<3h1H3L'), Struct('<6s1c1L'), Struct('<264f')
    with open(filepath, 'rb') as source:
        if not header.unpack(source.read(header.size))[3]:
            return None
        code, _, offset = entry.unpack(source.read(entry.size))
        source.seek(offset)
        return code.decode(), fields.unpack(source.read(fields.size))


def _file_md5(path):
    digest = hashlib.md5()
    with path.open('rb') as source:
        while block := source.read(256 * 1024):
            digest.update(block)
    return digest.hexdigest()


def md5sum(downfile):
    """计算本地文件的 MD5，读取失败时保留兼容接口的空返回。"""
    try:
        return _file_md5(Path(downfile))
    except OSError as error:
        logger.warning(error)
        return None


def _client_adjustment(adjust):
    """仅识别普通 K 线接受的客户端复权别名。"""
    key = (adjust or '').lower()
    if key in ('01', 'qfq', 'before'):
        return 'qfq'
    if key in ('02', 'hfq', 'after'):
        return 'hfq'
    return None


def to_data(v, **kwargs):
    """
    数值转换为 pd.DataFrame

    :param v: mixed
    :return: pd.DataFrame
    """
    import pandas as pd

    symbol = kwargs.get('symbol')
    adjust = _client_adjustment(kwargs.get('adjust'))

    if isinstance(v, pd.DataFrame):
        result = v
    elif isinstance(v, list) and v:
        # K 线通常为同列的有序记录。按位置建表，异构行仍交给 pandas 按列名对齐。
        columns = tuple(v[0]) if isinstance(v[0], OrderedDict) and 'datetime' in v[0] else ()
        if columns and all(isinstance(row, dict) and tuple(row) == columns for row in v):
            result = pd.DataFrame.from_records([tuple(row.values()) for row in v], columns=columns)
        else:
            result = pd.DataFrame(v)
    elif isinstance(v, dict) and v:
        result = pd.DataFrame([v])
    else:
        return pd.DataFrame()

    if 'datetime' in result.columns:
        try:
            result.index = pd.to_datetime(result.datetime, format='%Y-%m-%d %H:%M')
        except (ValueError, TypeError):
            # 自定义解析器和秒线的时间格式与普通 K 线不同。
            result.index = pd.to_datetime(result.datetime)
    if 'date' in result.columns:
        result.index = pd.to_datetime(result.date)

    if 'vol' in result.columns:
        result['volume'] = result.vol

    if adjust and symbol:
        from mootdx.utils.adjust import to_adjust

        result = to_adjust(result, symbol=symbol, adjust=adjust)

    return result


def to_file(df, filename=None):
    """
    根据扩展名输出文件

    :param df: pd.DataFrame
    :param filename: 要输出的文件，支持 csv, xlsx, xls, json, h5
    :return: bool
    """
    if filename is None or df is None:
        return None

    path = Path(filename)
    extension = path.suffix
    if not path.parent.is_dir():
        path.parent.mkdir(parents=True, exist_ok=True)

    if extension == '.csv':
        return df.to_csv(filename, encoding='utf-8', index=False)

    if extension == '.xlsx' or extension == '.xls':
        # openpyxl, xlwt
        return df.to_excel(filename, index=False)

    if extension == '.h5':
        # tables
        return df.to_hdf(filename, 'df', index=False)

    if extension == '.json':
        return df.to_json(filename, orient='records')

    return None


class TqdmUpTo(tqdm):
    """
    Provides `update_to(n)` which uses `tqdm.update(delta_n)`.

    """

    total: object = 0

    def update_to(self, downloaded=0, total_size=None):
        """
        b  : int, optional
            Number of blocks transferred so far [default: 1].
        bsize  : int, optional
            Size of each block (in tqdm units) [default: 1].
        tsize  : int, optional
            Total size (in tqdm units). If [default: None] remains unchanged.
        """
        if total_size is not None:
            self.total = total_size

        self.update(downloaded - self.n)  # will also set self.n = b * bsize


def get_config_path(config='config.json'):
    """
    获取配置文件路径

    :param config: 配置文件名称
    :return: filename
    """
    filename = Path.home() / '.mootdx' / config
    if not filename.parent.exists():
        filename.parent.mkdir(parents=True, exist_ok=True)
    return str(filename)


def get_frequency(frequency) -> int:
    if not isinstance(frequency, str):
        return frequency
    try:
        return FREQUENCY.index(frequency)
    except ValueError:
        return 0


def stock_bj_a() -> _Frame:
    """
    东方财富网-京 A 股-实时行情
    http://quote.eastmoney.com/center/gridlist.html#hs_a_board
    :return: 实时行情
    :rtype: pandas.DataFrame
    """
    import httpx
    import pandas as pd

    url = 'http://82.push2.eastmoney.com/api/qt/clist/get'
    params = {
        'pn': '1',
        'pz': '50000',
        'po': '1',
        'np': '1',
        'ut': 'bd1d9ddb04089700cf9c27f6f7426281',
        'fltt': '2',
        'invt': '2',
        'fid': 'f3',
        'fs': 'm:0 t:81 s:2048',
        'fields': 'f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f12,f13,f14,f15,f16,f17,f18,f20,f21,f23,f24,f25,f22,f11,f62,f128,f136,f115,f152',
        '_': '1623833739532',
    }

    r = httpx.get(url, params=params)
    data_json = r.json()

    if not data_json['data']['diff']:
        return pd.DataFrame()

    columns = [
        '_',
        '最新价',
        '涨跌幅',
        '涨跌额',
        '成交量',
        '成交额',
        '振幅',
        '换手率',
        '市盈率-动态',
        '量比',
        '5分钟涨跌',
        '代码',
        '_',
        '名称',
        '最高',
        '最低',
        '今开',
        '昨收',
        '总市值',
        '流通市值',
        '涨速',
        '市净率',
        '60日涨跌幅',
        '年初至今涨跌幅',
        '-',
        '-',
        '-',
        '-',
        '-',
        '-',
        '-',
    ]

    temp_df = pd.DataFrame(data_json['data']['diff'])
    temp_df.columns = columns

    temp_df.reset_index(inplace=True)
    temp_df['index'] = temp_df.index + 1

    temp_df.rename(columns={'index': '序号'}, inplace=True)
    temp_df = temp_df[[x for x in columns if x != '-']]

    for x in columns:
        if x != '-':
            temp_df[x] = pd.to_numeric(temp_df[x], errors='coerce')

    return temp_df
