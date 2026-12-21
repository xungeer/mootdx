from abc import ABC
from pathlib import Path

from mootdx._protocol.reader import TdxExHqDailyBarReader
from mootdx._protocol.reader import TdxLCMinBarReader
from mootdx._protocol.reader import TdxMinBarReader
from mootdx.contrib.compat import MooTdxDailyBarReader
from mootdx.utils import get_stock_market
from mootdx.utils import to_data


class Reader:
    @staticmethod
    def factory(market='std', **kwargs):
        """用通达信数据根目录 tdxdir 创建标准市场或扩展市场读取器。"""
        return ExtReader(**kwargs) if market == 'ext' else StdReader(**kwargs)


class ReaderBase(ABC):
    tdxdir = 'C:/new_tdx'

    def __init__(self, tdxdir=None):
        if not Path(tdxdir).is_dir():
            raise Exception('tdxdir 目录不存在')
        self.tdxdir = tdxdir

    def find_path(self, symbol=None, subdir='lday', suffix=None, **kwargs):
        """按后缀顺序返回首个匹配的 vipdoc 文件路径，找不到时返回 None。"""
        if '#' in symbol:
            market = 'ds'
        elif symbol.startswith('880'):
            market = 'sh'
        elif symbol.startswith(('92', '899')):
            market = 'bj'
        else:
            market = get_stock_market(symbol, True)

        if market.lower() in ('sh', 'sz', 'bj'):
            symbol = market + symbol.lower().replace(market, '')

        suffixes = suffix if isinstance(suffix, list) else [suffix]
        if kwargs.get('debug'):
            return market, symbol, suffixes

        directory = Path(self.tdxdir, 'vipdoc', market, subdir)
        for extension in suffixes:
            path = directory / f"{symbol}.{extension.strip('.')}"
            if path.exists():
                return path
        return None


class StdReader(ReaderBase):
    """标准市场读取。"""

    def daily(self, symbol=None, **kwargs):
        """读取日线，文件缺失时返回空 DataFrame。"""
        symbol = Path(symbol).stem
        path = self.find_path(symbol, subdir='lday', suffix='day')
        result = MooTdxDailyBarReader().get_df(str(path)) if path else None
        return to_data(result, symbol=symbol, **kwargs)

    def minute(self, symbol=None, suffix=1, **kwargs):
        """读取 1 分钟或 5 分钟线，优先使用 .lc1 或 .lc5，缺失时查找旧格式。"""
        period = '5' if str(suffix) == '5' else '1'
        subdir = 'fzline' if period == '5' else 'minline'
        path = self.find_path(Path(symbol).stem, subdir=subdir, suffix=['lc' + period, period])
        if path is None:
            return None
        reader = TdxLCMinBarReader() if 'lc' in path.suffix else TdxMinBarReader()
        return reader.get_df(str(path))

    def fzline(self, symbol=None):
        """读取 5 分钟线。"""
        return self.minute(symbol, suffix=5)

    def block_new(self, name: str = None, symbol: list = None, group=False, **kwargs):
        """传入非空代码列表时创建自定义板块，否则查询已有板块。"""
        from mootdx.tools.customize import Customize

        reader = Customize(tdxdir=self.tdxdir)
        if symbol:
            return reader.create(name=name, symbol=symbol, **kwargs)
        return reader.search(name=name, group=group)

    def block(self, symbol='', group=False, **kwargs):
        """读取板块或配置文件，group=True 时按板块合并成分代码。"""
        from mootdx.parse import BaseParse

        return BaseParse(self.tdxdir).parse(symbol, group=group, **kwargs)


class ExtReader(ReaderBase):
    """扩展市场按「市场 ID#品种代码」查找文件。"""

    def __init__(self, tdxdir=None):
        super().__init__(tdxdir)
        self.reader = TdxExHqDailyBarReader()

    def daily(self, symbol=None):
        """读取扩展市场日线。"""
        path = self.find_path(symbol=symbol, subdir='lday', suffix='day')
        return self.reader.get_df(str(path)) if path else None

    def minute(self, symbol=None):
        """按旧接口读取 minline 下的扩展市场文件。"""
        if not symbol:
            return None
        path = self.find_path(symbol=symbol, subdir='minline', suffix=['lc1', '1'])
        return self.reader.get_df(str(path)) if path else None

    def fzline(self, symbol=None):
        """按旧接口读取 fzline 下的 .lc5，指定代码但文件缺失时抛出异常。"""
        path = self.find_path(symbol=symbol, subdir='fzline', suffix='lc5')
        return self.reader.get_df(str(path)) if symbol else None
