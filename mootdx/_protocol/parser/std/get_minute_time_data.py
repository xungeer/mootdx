# cython: language_level=3
import struct
from collections import OrderedDict

from mootdx._protocol.helper import get_price, get_security_coefficient
from mootdx._protocol.parser.base import BaseParser, guard_response


class GetMinuteTimeData(BaseParser):

    def __init__(self, client, lock=None):
        super().__init__(client, lock)
        self.coefficient = 0.01

    def setParams(self, market, code):
        """
        设置参数
        :param market: 市场
        :param code: 代码
        """
        self.coefficient = get_security_coefficient(market=market, code=code)

        if type(code) is str:
            code = code.encode("utf-8")

        pkg = bytearray.fromhex("0c 1b 08 00 01 01 0e 00 0e 00 1d 05")
        pkg.extend(struct.pack("<H6sI", market, code, 0))

        self.send_pkg = pkg
        self._identity = (market, code)

    @guard_response
    def parseResponse(self, body_buf):
        (num,) = struct.unpack_from("<H", body_buf)
        if not num:
            return []
        # 0x051d 含行情及三档盘口。价格、量和盘口均为变长整数，不能用固定长度跳过。
        identity = struct.unpack_from("<B6s", body_buf, 4)
        if identity != self._identity:
            raise ValueError("minute response security differs from request")
        pos = 13  # 计数与保留位、市场、六位代码、活跃度
        for _ in range(9):
            _, pos = get_price(body_buf, pos)
        pos += 4
        for _ in range(4 + 3 * 4):
            _, pos = get_price(body_buf, pos)
        pos += 2

        prices = []
        last_price = 0
        for _ in range(num):
            price_raw, pos = get_price(body_buf, pos)
            _, pos = get_price(body_buf, pos)
            vol, pos = get_price(body_buf, pos)
            last_price += price_raw
            prices.append(OrderedDict([("price", last_price * self.coefficient), ("vol", vol)]))

        self.require_consumed(body_buf, pos)
        return prices
