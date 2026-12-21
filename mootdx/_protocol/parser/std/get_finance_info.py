# cython: language_level=3
import struct
from collections import OrderedDict
from operator import mul

from mootdx._protocol.constants import TDXParams
from mootdx._protocol.parser.base import BaseParser


FINANCE_INFO_FORMAT = "<fHHII30f"
_FINANCE_INFO = struct.Struct(FINANCE_INFO_FORMAT)
_SECURITY_ID = struct.Struct("<B6s")
FINANCE_INFO_SIZE = _FINANCE_INFO.size
FINANCE_RECORD_SIZE = _SECURITY_ID.size + FINANCE_INFO_SIZE


def _encode_stock(market, code):
    if type(market) is not int or market not in (
        TDXParams.MARKET_SZ,
        TDXParams.MARKET_SH,
        TDXParams.MARKET_BJ,
    ):
        raise ValueError("market must be 0 (SZ), 1 (SH), or 2 (BJ)")

    if isinstance(code, str):
        try:
            code = code.encode("ascii")
        except UnicodeEncodeError as exc:
            raise ValueError("code must be a 6-digit ASCII string") from exc
    elif not isinstance(code, bytes):
        raise ValueError("code must be str or bytes")

    if len(code) != 6 or not code.isdigit():
        raise ValueError("code must be a 6-digit ASCII string")
    return market, code


def _build_finance_request(all_stock):
    if all_stock is None or isinstance(all_stock, (str, bytes)):
        raise ValueError("all_stock must be a non-empty iterable of (market, code)")

    try:
        stocks = list(all_stock)
    except TypeError as exc:
        raise ValueError("all_stock must be a non-empty iterable of (market, code)") from exc

    stock_len = len(stocks)
    if stock_len == 0:
        raise ValueError("all_stock must not be empty")
    if stock_len > TDXParams.MAX_FINANCE_BATCH_SIZE:
        raise ValueError(
            f"finance batch supports at most {TDXParams.MAX_FINANCE_BATCH_SIZE} stocks"
        )

    body = bytearray(struct.pack("<H", stock_len))
    for stock in stocks:
        if not isinstance(stock, (list, tuple)) or len(stock) != 2:
            raise ValueError("each stock must be a (market, code) pair")
        market, code = _encode_stock(*stock)
        body.extend(struct.pack("<B6s", market, code))

    frame_body_length = len(body) + 2
    header = bytearray.fromhex("0c 1f 18 76 00 01")
    header.extend(
        struct.pack(
            "<HHH",
            frame_body_length,
            frame_body_length,
            0x0010,
        )
    )
    return header + body


# 0x0010 固定记录的字段顺序和换算倍数。保留已有列名，换算依据见财务接口文档。
# 2026 年三季报样本的金额为千元，股本为万股。部分旧列名与当前字段含义不同。
_FIELD_MULTIPLIERS = {
    "liutongguben": 10_000,
    "province": 1,
    "industry": 1,
    "updated_date": 1,
    "ipo_date": 1,
    "zongguben": 10_000,
    "guojiagu": 10_000,  # 含义未核实，维持历史输出
    "faqirenfarengu": 1_000,  # 样本对应上年同期归母净利润
    "farengu": 1_000,  # 样本对应上年同期营业收入
    "bgu": 10_000,
    "hgu": 10_000,
    "zhigonggu": 1,  # 样本对应基本每股收益，元/股
    "zongzichan": 1_000,
    "liudongzichan": 1_000,
    "gudingzichan": 1_000,
    "wuxingzichan": 1_000,
    "gudongrenshu": 1,
    "liudongfuzhai": 1_000,
    "changqifuzhai": 1_000,  # 样本对应少数股东权益
    "zibengongjijin": 1_000,
    "jingzichan": 1_000,
    "zhuyingshouru": 1_000,
    "zhuyinglirun": 1_000,  # 样本对应营业成本或营业支出
    "yingshouzhangkuan": 1_000,
    "yingyelirun": 1_000,
    "touzishouyu": 1_000,
    "jingyingxianjinliu": 1_000,
    "zongxianjinliu": 1_000,
    "cunhuo": 1_000,
    "lirunzonghe": 1_000,
    "shuihoulirun": 1_000,
    "jinglirun": 1_000,
    "weifenpeilirun": 1_000,
    "meigujingzichan": 1,
    "baoliu2": 1,
}
FINANCE_FIELDS = ("market", "code", *_FIELD_MULTIPLIERS)
_MULTIPLIERS = tuple(_FIELD_MULTIPLIERS.values())


def _parse_finance_response(body_buf):
    if len(body_buf) < 2:
        raise ValueError("finance response is missing the record count")

    (record_count,) = struct.unpack_from("<H", body_buf)
    expected_size = 2 + record_count * FINANCE_RECORD_SIZE
    if len(body_buf) != expected_size:
        raise ValueError(
            f"invalid finance response length: expected={expected_size}, actual={len(body_buf)}"
        )

    records = []
    for pos in range(2, expected_size, FINANCE_RECORD_SIZE):
        market, code = _SECURITY_ID.unpack_from(body_buf, pos)
        if market not in (TDXParams.MARKET_SZ, TDXParams.MARKET_SH, TDXParams.MARKET_BJ):
            raise ValueError(f"invalid finance record market: {market}")
        try:
            code = code.decode("ascii")
        except UnicodeDecodeError as exc:
            raise ValueError("invalid finance record code") from exc

        values = _FINANCE_INFO.unpack_from(body_buf, pos + _SECURITY_ID.size)
        row = OrderedDict(market=market, code=code)
        row.update(zip(_FIELD_MULTIPLIERS, map(mul, values, _MULTIPLIERS), strict=True))
        records.append(row)
    return records


class GetFinanceInfoBatch(BaseParser):
    def setParams(self, all_stock):
        """构建最多 80 只证券的批量财务信息请求。"""
        self.send_pkg = _build_finance_request(all_stock)

    def parseResponse(self, body_buf):
        return _parse_finance_response(body_buf)


class GetFinanceInfo(GetFinanceInfoBatch):
    def setParams(self, market, code):
        """保留单证券接口，并复用批量协议构建。"""
        super().setParams([(market, code)])

    def parseResponse(self, body_buf):
        records = super().parseResponse(body_buf)
        if len(records) != 1:
            raise ValueError(f"single finance response must contain exactly one record, got {len(records)}")
        return records[0]
