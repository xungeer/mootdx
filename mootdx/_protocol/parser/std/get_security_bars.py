# cython: language_level=3
import struct
from collections import OrderedDict

from mootdx._protocol.constants import SH_FUND_PREFIXES, SZ_FUND_PREFIXES, TDXParams
from mootdx._protocol.helper import get_datetime, get_price, get_volume
from mootdx._protocol.parser.base import BaseParser, guard_response


_FUND_PREFIXES = {
    TDXParams.MARKET_SH: tuple(p.encode("ascii") for p in SH_FUND_PREFIXES),
    TDXParams.MARKET_SZ: tuple(p.encode("ascii") for p in SZ_FUND_PREFIXES),
}


class _BarsCmd(BaseParser):
    """标准市场 0x052d，指数每条记录末尾另有上涨和下跌家数。"""

    response_command = 0x052D
    _with_breadth: bool
    _float_amount = False

    def setParams(self, category, market, code, start, count):
        if type(code) is str:
            code = code.encode("utf-8")

        self.category = category
        self.send_pkg = struct.pack(
            "<HIHHHH6sHHHHIIH",
            0x10C, 0x01016408, 0x1C, 0x1C, 0x052D,
            market, code, category, 1, start, count, 0, 0, 0,
        )
        # 沪深基金 1 分钟成交额是小端 float32。通用量额解码器会放大小额尾数。
        self._float_amount = (
            not self._with_breadth and category in (7, 8)
            and code.startswith(_FUND_PREFIXES.get(market, ()))
        )

    @guard_response
    def parseResponse(self, body_buf):
        self.require_length(body_buf, 2)
        (count,) = struct.unpack_from("<H", body_buf)
        with_breadth = self._with_breadth
        float_amount = self._float_amount
        value_format = "<If" if float_amount else "<II"
        self.require_length(body_buf, 2 + count * (20 if with_breadth else 16))

        klines = []
        pos = 2
        previous_close = 0
        for _ in range(count):
            year, month, day, hour, minute, pos = get_datetime(self.category, body_buf, pos)
            open_delta, pos = get_price(body_buf, pos)
            close_delta, pos = get_price(body_buf, pos)
            high_delta, pos = get_price(body_buf, pos)
            low_delta, pos = get_price(body_buf, pos)
            vol, amount = struct.unpack_from(value_format, body_buf, pos)
            pos += 8
            if with_breadth:
                up, down = struct.unpack_from("<HH", body_buf, pos)
                pos += 4

            # 开盘相对上一条收盘，其余相对本条开盘。差值一直用整数累加。
            row = OrderedDict()
            row["open"] = self._cal_price1000(open_delta, previous_close)
            opening = previous_close + open_delta
            row["close"] = self._cal_price1000(opening, close_delta)
            row["high"] = self._cal_price1000(opening, high_delta)
            row["low"] = self._cal_price1000(opening, low_delta)
            previous_close = opening + close_delta

            row["vol"] = get_volume(vol)
            row["amount"] = amount if float_amount else get_volume(amount)
            row["year"] = year
            row["month"] = month
            row["day"] = day
            row["hour"] = hour
            row["minute"] = minute
            row["datetime"] = "%d-%02d-%02d %02d:%02d" % (year, month, day, hour, minute)
            if with_breadth:
                row["up_count"] = up
                row["down_count"] = down
            klines.append(row)

        self.require_consumed(body_buf, pos)
        return klines


class GetSecurityBarsCmd(_BarsCmd):
    _with_breadth = False
