import math
import time
import warnings
from datetime import datetime
from datetime import timezone
from zoneinfo import ZoneInfo

import pandas as pd
from mootdx._protocol.exceptions import ValidationException
from mootdx._protocol.exhq import TdxExHq_API
from mootdx._protocol.hq import TdxHq_API
from tenacity import retry
from tenacity import retry_if_exception_type
from tenacity import retry_if_result
from tenacity import stop_after_attempt
from tenacity import wait_random
from tqdm import tqdm

from mootdx import __version__
from mootdx import config
from mootdx.adjusted import ServerAdjustedTdxHqAPI
from mootdx.adjusted import SERVER_ADJUSTED_BAR_BATCH_SIZE
from mootdx.adjusted import normalize_adjust
from mootdx.adjusted import normalize_anchor_date
from mootdx.adjusted import normalize_period
from mootdx.consts import MARKET_BJ
from mootdx.consts import MARKET_SH
from mootdx.consts import MARKET_SZ
from mootdx.consts import return_last_value
from mootdx.exceptions import MootdxDataException
from mootdx.exceptions import MootdxValidationException
from mootdx.logger import logger
from mootdx.server import check_server
from mootdx.utils import _client_adjustment
from mootdx.utils import get_frequency
from mootdx.utils import get_stock_market
from mootdx.utils import get_stock_markets
from mootdx.utils import split_stock_symbol
from mootdx.utils import to_data


MARKET_EXCHANGES = {
    MARKET_SZ: 'SZ',
    MARKET_SH: 'SH',
    MARKET_BJ: 'BJ',
}

ADJUST_MODE_NAMES = {
    0: 'none',
    1: 'qfq',
    2: 'hfq',
    3: 'fixed_qfq',
    4: 'fixed_hfq',
}


def _source_server(server):
    if isinstance(server, (tuple, list)) and len(server) == 2:
        return f'{server[0]}:{server[1]}'
    return None


def _attach_market_metadata(
    data,
    *,
    market,
    symbol,
    server,
    category=None,
    period_param=None,
    start=None,
    offset=None,
    date=None,
    adjust_mode='none',
    anchor_date=None,
    adjustment_basis='raw',
    fact_table_eligible=True,
):
    """附加不改变列结构的请求、单位和来源元数据。"""
    exchange = MARKET_EXCHANGES.get(market)
    code = str(symbol)[-6:] if isinstance(symbol, str) else None
    instrument_id = f'{exchange}.{code}' if exchange and code else None
    metadata = {
        'mootdx_version': __version__,
        'market': market,
        'exchange': exchange,
        'symbol': code if code else symbol,
        'instrument_id': instrument_id,
        'category': category,
        'period_param': period_param,
        'request_start': start,
        'requested_count': offset,
        'request_date': str(date) if date is not None else None,
        'returned_count': len(data),
        'adjust_mode': adjust_mode,
        'anchor_date': anchor_date or None,
        'anchor_date_semantics': 'price_anchor' if str(adjust_mode).startswith('fixed_') else None,
        'adjustment_basis': adjustment_basis,
        'point_in_time': False,
        'volume_semantics': 'tdx_protocol_native_unadjusted',
        'amount_semantics': 'tdx_protocol_native_unadjusted',
        'timezone': 'Asia/Shanghai',
        'index_timezone': str(data.index.tz) if isinstance(data.index, pd.DatetimeIndex) and data.index.tz else None,
        'source': 'mootdx/tdx',
        'source_server': _source_server(server),
        'fetched_at_utc': datetime.now(timezone.utc).isoformat(),
        'fact_table_eligible': fact_table_eligible,
    }
    data.attrs['mootdx'] = metadata
    return data


def _raise_failed_response(operation, symbol, start=None, count=None):
    raise MootdxDataException(
        f'{operation} 请求失败: symbol={symbol}, start={start}, count={count}; '
        '未返回协议结果，已拒绝空数据或部分数据'
    )


def _bar_pages(fetch, start, offset, page_size, *, operation=None, symbol=None, seconds=False):
    """分页从近到远，页内从旧到新。仅股票和服务端复权遇到 None 时拒绝部分结果。"""
    pages = []
    remaining = offset
    while True:
        count = min(remaining, page_size)
        page = fetch(start, count)
        if page is None and operation:
            name = operation if offset <= page_size else operation + '分页'
            _raise_failed_response(name, symbol, start, count)
        if offset <= page_size:
            return page
        if not page:
            break
        pages.append(page)
        fetched = len(page)
        remaining -= fetched
        if fetched < count or remaining <= 0:
            break
        # 13/N 秒线从零偏移翻到第二页时，服务端会重复上一页最旧的一条。
        start += fetched + (1 if seconds and start == 0 else 0)
        time.sleep(0.3)

    rows = []
    while pages:
        rows.extend(pages.pop())
    return rows


class Quotes(object):
    @staticmethod
    def factory(market='std', **kwargs):
        """
        股票市场 工厂方法

        :param market:  std 股票市场, ext 扩展市场， 默认股票市场
        :param kwargs:  可变参数
        :return: object
        """

        logger.debug(kwargs)

        if market == 'ext':
            return ExtQuotes(**kwargs)

        return StdQuotes(**kwargs)


def valid_server(server):
    import ipaddress

    if isinstance(server, tuple) or isinstance(server, list):
        try:
            address, port = server
            ipaddress.ip_address(address)
            return address, int(port)
        except Exception:
            raise ValueError('Server 格式错误. 例如: server = ("127.0.0.1", 2272)')

    return None


class BaseQuotes(object):
    client = None
    bestip = None
    server = None

    verbose = False
    timeout = 15

    def __init__(self, server=None, bestip: bool = False, timeout: int = None, **kwargs) -> None:
        self.client = None
        self._connection_error = None
        logger.debug(f'server => {server}')
        self.server = valid_server(server)
        # An explicitly selected endpoint is local to this client. In particular,
        # it must not trigger a configuration scan or overwrite another client.
        if self.server is None:
            logger.debug('config.setup()')
            config.setup()

        logger.debug(f'bestip => {bestip}')
        bestip and check_server(sync=False)

        self.timeout = timeout or 15
        logger.debug(f'timeout => {self.timeout}')

        self.verbose = kwargs.get('verbose', False)
        logger.debug(f'verbose => {self.verbose}')

    def __del__(self):
        try:
            self.close()
        except Exception:
            # Constructors can fail before a transport exists; explicit close()
            # remains available to callers that need cleanup errors.
            pass

    def reconnect(self):
        if self.client is None:
            return False
        if not self.closed:
            return self.client
        logger.debug('服务器连接已断开，正进行重新连接...')
        reconnect = getattr(self.client, 'reconnect', None)
        if reconnect is not None:
            result = reconnect()
        else:
            # Compatibility with protocol releases predating reconnect().
            result = self.client.connect(*self.server, time_out=self.timeout)
        if result:
            self._connection_error = None
        return result

    def close(self):
        logger.debug('close')
        hasattr(self.client, 'close') and self.client.close()

    @property
    def closed(self) -> bool:
        transport = getattr(self.client, 'client', None)
        return transport is None or getattr(transport, '_closed', True)

    @property
    def last_error(self):
        """Last failure reported by the bundled protocol client."""
        return getattr(self.client, 'last_error', None) or getattr(self, '_connection_error', None)

    def _select_server(self, market):
        if self.server is not None:
            return self.server
        selected = valid_server(config.get('BESTIP').get(market))
        return selected or valid_server(config.get('SERVER')[market][0][1:])

    def pool(self):
        ...


def check_empty(value):
    """
    重试判断函数

    :param value: 要判断的值
    :return:
    """
    return value.empty if isinstance(value, pd.DataFrame) else not value


class StdQuotes(BaseQuotes):
    """
    股票市场实时行情"""

    def __init__(self, server=None, bestip=False, timeout=15, heartbeat=False, auto_retry=True, raise_exception=False,
                 multithread=False, handshake=None, heartbeat_interval=None, max_retries=None, **kwargs):
        """构造函数

        :param bestip:  最佳 IP
        :param timeout: 超时时间
        :param kwargs:  可变参数
        """

        super().__init__(bestip=bestip, timeout=timeout, server=server, **kwargs)
        self.server = self._select_server('HQ')

        logger.debug(f'server: {self.server}')
        ip, port = self.server

        options = dict(heartbeat=heartbeat, auto_retry=auto_retry, raise_exception=raise_exception,
                       multithread=multithread)
        # Let the bundled standard protocol select its default handshake.
        # Explicit connection options are forwarded without silent fallbacks.
        if handshake is not None:
            options['handshake'] = handshake
        if heartbeat_interval is not None:
            options['heartbeat_interval'] = heartbeat_interval
        if max_retries is not None:
            options['max_retries'] = max_retries
        self.client = TdxHq_API(**options)
        try:
            connected = self.client.connect(ip, int(port), time_out=self.timeout)
        except Exception as exc:
            self._connection_error = exc
            self.close()
            raise
        if not connected:
            error = self.last_error
            self.close()
            raise MootdxDataException(f'标准行情服务器连接失败: {ip}:{port}') from error

    def traffic(self):
        return self.client.get_traffic_stats()

    def quotes(self, symbol=None, *, include_metrics=False, **kwargs):
        """
        获取实时日行情数据

        :param include_metrics: 按同一快照计算涨跌额、涨跌幅（%）及买卖五档挂单量合计

        :param symbol: 股票代码
        :return: pd.dataFrame or None
        """

        if not symbol:
            return to_data(None)

        if type(symbol) is str:
            symbol = [symbol]

        try:
            symbol = get_stock_markets(symbol)
            result = self.client.get_security_quotes(symbol)
        except ValidationException as ex:
            raise MootdxDataException(f'实时行情请求或解析失败: symbol={symbol}') from ex

        if result is None:
            _raise_failed_response('实时行情', symbol)

        data = to_data(result, symbol=symbol, client=self, **kwargs)
        if include_metrics and not data.empty:
            data['change'] = data['price'] - data['last_close']
            data['change_pct'] = data['change'] * 100 / data['last_close'].where(data['last_close'] != 0)
            for side in ('bid', 'ask'):
                levels = [f'{side}_vol{i}' for i in range(1, 6)]
                data[f'{side}_total_vol'] = data[levels].sum(axis=1, min_count=5)
        return data

    def bars(self, symbol='000001', frequency=9, start=0, offset=800, **kwargs):
        """
        获取 K 线。客户端复权仅调整价格，保留原始成交量、成交额和时间索引。

        :param symbol: 股票代码
        :param frequency: 数据频次
        :param start: 开始位置
        :param offset: 每次获取条数 (支持超过800条，会自动分页请求)
        :return: pd.dataFrame or None
        """
        frequency = get_frequency(frequency)
        market, code = split_stock_symbol(symbol)

        def fetch(position, count):
            return self.client.get_security_bars(int(frequency), int(market), code, int(position), int(count))

        adjustment = _client_adjustment(kwargs.get('adjust'))
        rows = _bar_pages(fetch, start, offset, 800, operation='K线', symbol=symbol)
        data = to_data(rows, symbol=symbol, client=self, **kwargs)
        return _attach_market_metadata(
            data,
            market=market,
            symbol=symbol,
            server=self.server,
            category=frequency,
            period_param=1,
            start=start,
            offset=offset,
            adjust_mode=kwargs['adjust'] if adjustment else 'none',
            adjustment_basis='client_legacy' if adjustment else 'raw',
            fact_table_eligible=frequency != 4 and not adjustment,
        )

    def adjusted_bars(
        self,
        symbol='000001',
        frequency=9,
        start=0,
        offset=800,
        adjust='qfq',
        anchor_date=None,
        **kwargs,
    ):
        """通过通达信 0x052d 服务端参数直接获取复权 K 线。

        ``anchor_date`` 只是服务端定点复权的价格锚点，不是历史知识截止日。
        服务端复权基于查询时可用的企业行动信息，不能直接作为 point-in-time
        回测数据。
        """
        category, period_param = normalize_period(frequency)

        if isinstance(start, bool) or not isinstance(start, int) or start < 0 or start > 0xFFFF:
            raise ValueError('start 必须是 0 到 65535 之间的整数')
        if isinstance(offset, bool) or not isinstance(offset, int) or offset <= 0:
            raise ValueError('offset 必须是大于 0 的整数')
        if not isinstance(symbol, str) or len(symbol) != 6 or not symbol.isascii():
            raise ValueError('股票代码必须是 6 位 ASCII 字符')

        batch_size = SERVER_ADJUSTED_BAR_BATCH_SIZE
        max_offset = ((0xFFFF - start) // batch_size + 1) * batch_size
        if offset > max_offset:
            raise ValueError(f'当前 start 最多可分页获取 {max_offset} 条 K 线')

        market = get_stock_market(symbol)
        adjust_mode = normalize_adjust(adjust)
        anchor_date_raw = normalize_anchor_date(anchor_date)

        if adjust_mode in [3, 4] and not anchor_date_raw:
            raise ValueError('定点复权必须提供 anchor_date')
        if category == 13 and adjust_mode != 0:
            raise ValueError('通达信秒线不支持服务端复权, adjust 必须为 none')
        if adjust_mode in [3, 4]:
            warnings.warn(
                'anchor_date 只是定点复权价格锚点，不是历史知识截止日；'
                'fixed_* 结果不可直接作为 point-in-time 回测数据',
                UserWarning,
                stacklevel=2,
            )

        api = ServerAdjustedTdxHqAPI(
            heartbeat=False,
            auto_retry=self.client.auto_retry,
            raise_exception=self.client.raise_exception,
            max_retries=getattr(self.client, 'max_retries', 4),
        )
        ip, port = self.server

        try:
            if not api.connect(ip, int(port), time_out=self.timeout):
                _raise_failed_response('服务端复权连接', symbol, start, offset)

            def fetch(position, count):
                return api.get_server_adjusted_bars(
                    category, int(market), str(symbol), int(position), int(count),
                    adjust_mode, anchor_date_raw, period_param,
                )

            rows = _bar_pages(
                fetch, start, offset, batch_size, operation='服务端复权K线', symbol=symbol, seconds=category == 13,
            )
            data = to_data(rows, symbol=symbol, client=self, **kwargs)
            return _attach_market_metadata(
                data,
                market=market,
                symbol=symbol,
                server=self.server,
                category=category,
                period_param=period_param,
                start=start,
                offset=offset,
                adjust_mode=ADJUST_MODE_NAMES[adjust_mode],
                anchor_date=anchor_date_raw,
                adjustment_basis='raw' if adjust_mode == 0 else 'server_latest',
                fact_table_eligible=adjust_mode == 0 and category != 4,
            )
        finally:
            api.close()

    def stock_count(self, market=MARKET_SH):
        """
        获取市场股票数量

        :param market: 股票市场代码 sh 上海， sz 深圳， bj 北京
        :return: pd.dataFrame or None
        """
        if market not in [0, 1, 2]:
            raise MootdxValidationException('市场代码错误')

        result = self.client.get_security_count(market=market)

        return result

    def stocks(self, market=MARKET_SH):
        """
        获取股票列表

        :param market: 股票市场
        :return:
        """

        if market not in [0, 1, 2]:
            raise MootdxValidationException('市场代码错误, 目前只支持沪深京市场')

        counts = self.stock_count(market=market)
        page_size = 1000
        pages = []

        if counts > 0:
            for start in tqdm(range(0, counts, page_size), ascii=True):
                result = self.client.get_security_list(market=market, start=start, limit=page_size)
                page = to_data(result)
                expected_count = min(page_size, counts - start)
                if page is None or len(page) != expected_count:
                    actual_count = 0 if page is None else len(page)
                    raise MootdxValidationException(
                        f'股票列表分页不完整: market={market}, start={start}, '
                        f'expected={expected_count}, actual={actual_count}'
                    )
                pages.append(page)

        stocks = pd.concat(pages, ignore_index=True) if pages else None
        if stocks is not None and len(stocks) != counts:
            raise MootdxValidationException(
                f'股票列表数量不完整: market={market}, expected={counts}, actual={len(stocks)}'
            )

        if stocks is not None:
            exchange = MARKET_EXCHANGES[market]
            stocks.insert(0, 'market', market)
            stocks.insert(1, 'exchange', exchange)
            stocks.insert(2, 'instrument_id', exchange + '.' + stocks['code'].astype(str))

        return stocks

    def stock_all(self):
        first = self.stocks(MARKET_SZ)
        if first is None:
            raise ValueError('All objects passed were None')
        return pd.concat([first, self.stocks(MARKET_SH), self.stocks(MARKET_BJ)], ignore_index=True)

    def index_bars(self, symbol='000001', frequency=9, start=0, offset=800, **kwargs):
        """
        获取指数k线

        :param symbol: 股票代码
        :param frequency: 数据频次
        :param start: 开始位置
        :param offset: 获取数量 (支持超过800条，会自动分页请求)
        :return:
        """
        frequency = get_frequency(frequency)
        market, code = split_stock_symbol(symbol, index=True)

        def fetch(position, count):
            return self.client.get_index_bars(int(frequency), int(market), code, int(position), int(count))

        return to_data(_bar_pages(fetch, start, offset, 800), symbol=symbol, client=self, **kwargs)

    def minute(self, symbol=None, **kwargs):
        """
        获取实时分时数据

        :param symbol: 股票代码
        :return: pd.DataFrame
        """

        today = datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y%m%d')
        return self.minutes(symbol=symbol, date=today, **kwargs)

    def minutes(self, symbol=None, date='20191023', **kwargs):
        """
        分时历史数据

        :param symbol:  股票代码
        :param date:    查询日期
        :return: pd.dataFrame or None
        """

        market, symbol = split_stock_symbol(symbol)

        if market not in [0, 1, 2]:
            raise MootdxValidationException('市场代码错误, 目前只支持沪深京市场')

        result = self.client.get_history_minute_time_data(market=market, code=symbol, date=date)

        if result is None:
            _raise_failed_response('历史分时', symbol)

        data = to_data(result, symbol=symbol, client=self, **kwargs)
        return _attach_market_metadata(
            data,
            market=market,
            symbol=symbol,
            server=self.server,
            date=date,
            adjust_mode='none',
            adjustment_basis='raw',
            fact_table_eligible=False,
        )

    def transaction(self, symbol='', start=0, offset=800, **kwargs):
        """
        查询分笔成交

        :param symbol:  股票代码
        :param start:   起始位置
        :param offset:  结束位置
        :return: pd.dataFrame or None
        """

        market, symbol = split_stock_symbol(symbol)

        result = self.client.get_transaction_data(int(market), symbol, start, offset)

        if result is None:
            _raise_failed_response('当日逐笔', symbol, start, offset)

        data = to_data(result, symbol=symbol, client=self, **kwargs)
        return _attach_market_metadata(
            data,
            market=market,
            symbol=symbol,
            server=self.server,
            start=start,
            offset=offset,
            fact_table_eligible=False,
        )

    def transactions(self, symbol='', start=0, offset=800, date='20170209', **kwargs):
        """
        查询历史分笔成交

        :param symbol:  股票代码
        :param start:   起始位置
        :param offset:  获取数量
        :param date:    查询日期
        :return: pd.dataFrame or None
        """

        market, symbol = split_stock_symbol(symbol)

        if market not in [0, 1, 2]:
            raise MootdxValidationException('市场代码错误, 目前只支持沪深京市场')

        result = self.client.get_history_transaction_data(market, symbol, start, offset, int(date))
        if result is None:
            _raise_failed_response('历史逐笔', symbol, start, offset)

        data = to_data(result, symbol=symbol, client=self, **kwargs)
        return _attach_market_metadata(
            data,
            market=market,
            symbol=symbol,
            server=self.server,
            start=start,
            offset=offset,
            date=date,
            fact_table_eligible=False,
        )

    def F10C(self, symbol=''):  # noqa
        """
        查询公司信息目录

        :param symbol: 股票代码
        :return: pd.dataFrame or None
        """

        market, symbol = split_stock_symbol(symbol)

        if market not in [0, 1, 2 ]:
            raise MootdxValidationException('市场代码错误, 目前只支持沪深京市场')

        result = self.client.get_company_info_category(market, symbol)

        return result

    def F10(self, symbol='', name=''):  # noqa
        """
        读取公司信息详情

        :param name: 公司 F10 标题
        :param symbol: 股票代码
        :return: pd.dataFrame or None
        """

        result = {}
        market, symbol = split_stock_symbol(symbol)

        if market not in [0, 1, 2]:
            raise MootdxValidationException('市场代码错误, 目前只支持沪深京市场')

        category = self.client.get_company_info_category(market, symbol)

        if not category:
            return None

        if name:
            for x in category:
                if x['name'] == name:
                    return self.client.get_company_info_content(
                        market=market,
                        code=symbol,
                        filename=x['filename'],
                        start=x['start'],
                        length=x['length'],
                    )

        for x in category:
            result[x['name']] = self.client.get_company_info_content(
                market=market, code=symbol, filename=x['filename'], start=x['start'], length=x['length']
            )

        return result

    def xdxr(self, symbol='', **kwargs):
        """
        读取除权除息信息

        :param symbol: 股票代码
        :return: pd.dataFrame or None
        """

        market, symbol = split_stock_symbol(symbol)
        result = self.client.get_xdxr_info(int(market), symbol)
        if result is None:
            _raise_failed_response('除权除息', symbol)

        data = to_data(result, symbol=symbol, client=self, **kwargs)
        data.attrs['mootdx'] = {'market': market, 'symbol': symbol}
        return data

    @staticmethod
    def _finance_columns(fields):
        if fields is None:
            return None

        from mootdx._protocol.parser.std.get_finance_info import FINANCE_FIELDS

        if not isinstance(fields, (list, tuple)) or not fields:
            raise MootdxValidationException('fields 必须是非空列名列表或元组')
        for field in fields:
            if not isinstance(field, str) or field not in FINANCE_FIELDS:
                raise MootdxValidationException(f'未知财务字段: {field!r}')
        return tuple(dict.fromkeys(('market', 'code', *fields)))

    def finance(self, symbol='000001', *, fields=None, **kwargs):
        """
        读取财务信息

        :param symbol: 股票代码
        :param fields: 按需返回的财务列名，保留 market 和 code，默认全部
        :return: pd.DataFrame
        """

        columns = self._finance_columns(fields)
        market, symbol = split_stock_symbol(symbol)
        result = self.client.get_finance_info(market=market, code=symbol)
        if columns is not None and result:
            try:
                result = {key: result[key] for key in columns}
            except KeyError as exc:
                raise MootdxValidationException(f'财务信息缺少字段: {exc}') from exc

        return to_data(result, symbol=symbol, client=self, **kwargs)

    def finances(self, symbol=None, batch_size=80, *, fields=None, **kwargs):
        """
        批量读取财务信息

        :param symbol: 股票代码列表
        :param batch_size: 每批请求数量，最大 80
        :param fields: 批次校验后在本地选择的列名，保留 market 和 code，默认全部
        :return: pd.DataFrame
        """

        if not symbol:
            return to_data(None)

        if not isinstance(symbol, list):
            raise MootdxValidationException('symbol 必须是股票代码列表')

        if type(batch_size) is not int or not 1 <= batch_size <= 80:
            raise MootdxValidationException('batch_size 必须是 1 到 80 之间的整数')

        try:
            stocks = get_stock_markets(symbol)
        except (AssertionError, TypeError, ValueError) as exc:
            raise MootdxValidationException(f'股票代码列表无效: {exc}') from exc

        columns = self._finance_columns(fields)
        if columns is not None:
            from operator import itemgetter

            select = itemgetter(*columns)

        records = []
        for start in range(0, len(stocks), batch_size):
            batch = stocks[start : start + batch_size]
            result = self.client.get_finance_info_batch(batch)
            actual_count = len(result) if isinstance(result, list) else 0

            if actual_count != len(batch):
                raise MootdxValidationException(
                    f'批量财务信息返回数量不完整: start={start}, '
                    f'expected={len(batch)}, actual={actual_count}'
                )

            try:
                actual_stocks = [(item['market'], item['code']) for item in result]
            except (KeyError, TypeError) as exc:
                raise MootdxValidationException(
                    f'批量财务信息返回缺少 market/code: start={start}'
                ) from exc

            if sorted(actual_stocks) != sorted((market, code) for market, code in batch):
                raise MootdxValidationException(
                    f'批量财务信息返回代码不匹配: start={start}, '
                    f'expected={batch}, actual={actual_stocks}'
                )

            if columns is None:
                records.extend(result)
            else:
                # 只跨批次保留需要的值，避免先构造完整的宽表。
                try:
                    records.extend(map(select, result))
                except KeyError as exc:
                    raise MootdxValidationException(f'批量财务信息缺少字段: start={start}, {exc}') from exc

        if columns is not None:
            records = pd.DataFrame.from_records(records, columns=columns)
        return to_data(records, symbol=symbol, client=self, **kwargs)

    def industry_codes(self):
        """
        读取通达信行业分类码

        :return: 包含 market、code、tdx_industry、tdx_detail 的 pd.DataFrame
        """

        content = self.client.get_report_file_by_size('tdxhy.cfg')
        if content is None:
            raise MootdxValidationException('tdxhy.cfg 返回空文件')
        if isinstance(content, str):
            text = content
        elif isinstance(content, (bytes, bytearray, memoryview)):
            try:
                text = bytes(content).decode('gbk')
            except UnicodeDecodeError as exc:
                raise MootdxValidationException('tdxhy.cfg 不是有效的 GBK 文本') from exc
        else:
            raise MootdxValidationException('tdxhy.cfg 返回类型错误')

        if not text.strip():
            raise MootdxValidationException('tdxhy.cfg 返回空文件')

        records = {}
        for line_number, raw_line in enumerate(text.splitlines(), start=1):
            if not raw_line.strip():
                continue

            fields = raw_line.split('|')
            if len(fields) != 6:
                raise MootdxValidationException(
                    f'tdxhy.cfg 第 {line_number} 行字段数量错误: expected=6, actual={len(fields)}'
                )

            market_value, code, tdx_industry, reserved1, reserved2, tdx_detail = fields
            if market_value not in {'0', '1', '2'}:
                raise MootdxValidationException(
                    f'tdxhy.cfg 第 {line_number} 行市场代码错误: {market_value!r}'
                )
            if len(code) != 6 or not code.isascii() or not code.isdigit():
                raise MootdxValidationException(
                    f'tdxhy.cfg 第 {line_number} 行证券代码错误: {code!r}'
                )
            if reserved1 or reserved2:
                raise MootdxValidationException(
                    f'tdxhy.cfg 第 {line_number} 行保留字段非空'
                )
            if tdx_industry and not (
                tdx_industry.startswith('T')
                and tdx_industry[1:].isascii()
                and tdx_industry[1:].isdigit()
            ):
                raise MootdxValidationException(
                    f'tdxhy.cfg 第 {line_number} 行通达信行业分类码错误: {tdx_industry!r}'
                )
            if tdx_detail and not (
                tdx_detail.startswith('X')
                and tdx_detail[1:].isascii()
                and tdx_detail[1:].isdigit()
            ):
                raise MootdxValidationException(
                    f'tdxhy.cfg 第 {line_number} 行通达信细分分类码错误: {tdx_detail!r}'
                )

            market = int(market_value)
            key = (market, code)
            record = {
                'market': market,
                'code': code,
                'tdx_industry': tdx_industry,
                'tdx_detail': tdx_detail,
            }
            previous = records.get(key)
            if previous is not None and previous != record:
                raise MootdxValidationException(
                    f'tdxhy.cfg 第 {line_number} 行证券分类冲突: market={market}, code={code}'
                )
            records[key] = record

        if not records:
            raise MootdxValidationException('tdxhy.cfg 没有有效记录')

        columns = ['market', 'code', 'tdx_industry', 'tdx_detail']
        return pd.DataFrame.from_records(list(records.values()), columns=columns)

    def k(self, symbol='', begin=None, end=None, **kwargs):
        """
        读取k线信息

        :param symbol:  股票代码
        :param begin:   开始日期
        :param end:     截止日期
        :return: pd.dataFrame or None
        """

        result = self.get_k_data(symbol, begin, end)
        return to_data(result, symbol=symbol, **kwargs)

    def ohlc(self, **kwargs):
        return self.k(**kwargs)

    def get_k_data(self, code, start_date, end_date):
        # 开始时间离现在有几天
        first = (pd.to_datetime(end_date) - pd.to_datetime(datetime.now().date())).days
        first = (abs(first), 0)[first >= 0]

        # 结束时间离现在有几天
        last = (pd.to_datetime(start_date) - pd.to_datetime(datetime.now().date())).days
        last = (abs(last), 0)[last >= 0]

        # 去除节假日
        first -= int(first / 2.8)  # 非交易日大概是全年的1/3
        last -= int(last / 3.5)  # 非交易日大概是全年的1/3

        temp = []
        market, code = split_stock_symbol(code)

        for i in range(math.ceil((last - first) / 800)):
            data = self.client.get_security_bars(9, market, code, (first + i * 800), 800)
            temp.append(self.client.to_df(data))

        data = pd.concat(temp)
        data = data.assign(date=data['datetime'].apply(lambda x: str(x)[0:10])).assign(code=str(code))
        data = data.set_index('date', drop=False, inplace=False)
        data = data.drop(['year', 'month', 'day', 'hour', 'minute', 'datetime'], axis=1)
        data = data.loc[(data.date >= start_date) & (data.date < end_date)]
        data = data.sort_index()

        return data

    def index(self, symbol='000001', frequency=9, start=0, offset=800, **kwargs):
        """获取指数 K 线，参数与 index_bars 相同。"""
        return self.index_bars(symbol, frequency, start, offset, **kwargs)

    def block(self, tofile='block.dat', **kwargs):
        """
        获取证券板块信息

        :param tofile: 保存文件
        :return: pd.dataFrame or None
        """

        result = self.client.get_and_parse_block_info(tofile)
        return to_data(result, **kwargs)


def _retry_extended(method):
    """沿用扩展行情的整次调用重试策略，每个方法有独立的重试器。"""
    return retry(
        wait=wait_random(min=1, max=10),
        stop=stop_after_attempt(3),
        retry_error_callback=return_last_value,
        retry=(retry_if_exception_type() | retry_if_result(check_empty)),
    )(method)


def _normalize_extended_fields(data):
    """仅在扩展行情表中将全缺失的成交额、持仓列转为可计算的浮点列。"""
    if data.empty:
        return data
    for name in ('amount', 'position'):
        column = data.get(name)
        if column is not None and column.dtype == object and column.isna().all():
            data[name] = math.nan
    return data


class ExtQuotes(BaseQuotes):
    """扩展市场实时行情"""

    server = ("218.75.75.18", 7720)

    def __init__(self, server: list = None, bestip=False, timeout=15, heartbeat=False, auto_retry=True,
                 raise_exception=False, multithread=False, heartbeat_interval=None, max_retries=None, **kwargs):
        """
        构造函数

        :param bestip:  最优服务器IP
        :param timeout: 超时时间
        :param kwargs:  可变参数
        """
        if 'handshake' in kwargs:
            raise TypeError('handshake is only supported by the standard market')
        super().__init__(bestip=bestip, timeout=timeout, server=server, **kwargs)
        self.server = self._select_server('EX')

        for x in ['verbose', 'server', 'quiet']:
            if x in kwargs.keys():
                del kwargs[x]

        options = dict(heartbeat=heartbeat, auto_retry=auto_retry, raise_exception=raise_exception,
                       multithread=multithread, **kwargs)
        if heartbeat_interval is not None:
            options['heartbeat_interval'] = heartbeat_interval
        if max_retries is not None:
            options['max_retries'] = max_retries
        self.client = TdxExHq_API(**options)
        try:
            if not self.client.connect(*self.server, time_out=self.timeout):
                self._connection_error = self.last_error or MootdxDataException(
                    f'扩展行情服务器连接失败: {self.server[0]}:{self.server[1]}'
                )
                self.close()
        except Exception as exc:
            # Preserve the extended-market return policy while retaining the
            # initialization error and releasing the partial connection.
            self._connection_error = exc
            try:
                self.client.close()
            except Exception:
                pass
            if raise_exception:
                raise
            logger.error('扩展行情初始化失败，详见 last_error.')

    @staticmethod
    def validate(market, symbol):
        """
        验证股票市场

        :param market: 股票市场
        :param symbol: 股票代码
        :return: tuple
        """

        if not market:
            if len(symbol.split('#')) > 1:
                market = symbol.split('#')[0]
                symbol = symbol.split('#')[1]

        if not market:
            raise ValueError('市场参数错误, 市场参数不能为空.')

        return int(market), symbol

    @_retry_extended
    def markets(self, **kwargs):
        """
        获取实时市场列表

        :return: pd.dataFrame or None
        """

        result = self.client.get_markets()
        return to_data(result, **kwargs)

    @_retry_extended
    def instrument(self, start=0, offset=800, **kwargs):
        """
        查询代码列表

        :param start:   开始位置
        :param offset:  获取数量
        :return:
        """

        result = self.client.get_instrument_info(start=start, count=offset)
        return to_data(result, **kwargs)

    @_retry_extended
    def instrument_count(self):
        """
        市场商品数量

        :return:
        """

        result = self.client.get_instrument_count()

        return result

    @_retry_extended
    def instruments(self, **kwargs):
        """
        查询所有代码列表

        :return:
        """

        result = []

        count = self.client.get_instrument_count()
        pages = math.ceil(count / 100)

        for page in tqdm(range(0, pages), ascii=True):
            result += self.client.get_instrument_info(page * 100, 100)

        return to_data(result, **kwargs)

    @_retry_extended
    def quote(self, market='', symbol='', **kwargs):
        """
        查询五档行情

        :param market: 市场ID
        :param symbol: 证券代码
        :return:
        """

        market, symbol = self.validate(market, symbol)
        result = self.client.get_instrument_quote(market, symbol)

        data = to_data(result, symbol=symbol, client=self, **kwargs)
        return _normalize_extended_fields(data)

    @_retry_extended
    def minute(self, market='', symbol='', **kwargs):
        """
        查询分时行情

        :param market: 市场ID
        :param symbol: 证券代码
        :return:
        """

        market, symbol = self.validate(market, symbol)
        result = self.client.get_minute_time_data(market, symbol)

        return to_data(result, symbol=symbol, client=self, **kwargs)

    @_retry_extended
    def minutes(self, market=None, symbol='', date='', **kwargs):
        """
        查询历史分时行情

        :param market:  市场ID
        :param symbol:  证券代码
        :param date:    查询日期
        :return:
        """

        market, symbol = self.validate(market, symbol)
        result = self.client.get_history_minute_time_data(market, symbol, date)

        return to_data(result, symbol=symbol, client=self, **kwargs)

    @_retry_extended
    def bars(self, frequency='', market='', symbol='', start=0, offset=800, **kwargs):
        """
        查询k线数据

        :param frequency: 数据频次, K线周期
        :param market: 市场ID
        :param symbol: 证券代码
        :param start:  起始位置
        :param offset: 获取数量 (支持超过700条，会自动分页请求)
        :return:
        """

        frequency = get_frequency(frequency)
        market, symbol = self.validate(market, symbol)

        def fetch(position, count):
            return self.client.get_instrument_bars(
                category=frequency, market=market, code=symbol, start=position, count=count,
            )

        data = to_data(_bar_pages(fetch, start, offset, 700), symbol=symbol, **kwargs)
        return _normalize_extended_fields(data)

    @_retry_extended
    def transaction(self, market=None, symbol='', start=0, offset=800, **kwargs):
        """
        查询分笔成交

        :param market: 市场ID
        :param symbol: 证券代码
        :param start:  开始位置
        :param offset: 获取数量
        :return:
        """

        market, symbol = self.validate(market, symbol)
        result = self.client.get_transaction_data(market=market, code=symbol, start=start, count=offset)

        return to_data(result, symbol=symbol, client=self, **kwargs)

    @_retry_extended
    def transactions(self, market=None, symbol='', date='', start=0, offset=800, **kwargs):
        """
        查询历史分笔成交

        :param market:  市场ID
        :param symbol:  证券代码
        :param date:    查询日期
        :param start:   开始位置
        :param offset:  获取数量
        :return:
        """

        market, symbol = self.validate(market, symbol)
        result = self.client.get_history_transaction_data(
            market=market, code=symbol, date=int(date), start=start, count=offset
        )

        return to_data(result, symbol=symbol, client=self, **kwargs)
