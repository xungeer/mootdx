# cython: language_level=3
import struct
from collections import OrderedDict

from mootdx._protocol.helper import get_datetime, get_price, get_volume
from mootdx._protocol.parser.base import BaseParser, guard_response


class _BarsCmd(BaseParser):
    """标准市场 0x052d，指数每条记录末尾另有上涨和下跌家数。"""

    response_command = 0x052D
    _with_breadth: bool

    def setParams(self, category, market, code, start, count):
        if type(code) is str:
            code = code.encode("utf-8")

        self.category = category
        self.send_pkg = struct.pack(
            "<HIHHHH6sHHHHIIH",
            0x10C, 0x01016408, 0x1C, 0x1C, 0x052D,
            market, code, category, 1, start, count, 0, 0, 0,
        )

    @guard_response
    def parseResponse(self, body_buf):
        self.require_length(body_buf, 2)
        (count,) = struct.unpack_from("<H", body_buf)
        with_breadth = self._with_breadth
        # 普通证券 0x052d 的量、额均为小端 float32。指数含涨跌家数，保留其原解码。
        value_format = "<II" if with_breadth else "<ff"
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
                vol, amount = get_volume(vol), get_volume(amount)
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

            row["vol"] = vol
            row["amount"] = amount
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
