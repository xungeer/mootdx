# cython: language_level=3
import struct
from collections import OrderedDict

from mootdx._protocol.exceptions import TdxResponseError
from mootdx._protocol.helper import get_price, get_security_coefficient
from mootdx._protocol.parser.base import BaseParser, guard_response


_BOOK_FIELDS = tuple(
    (f"bid{i}", f"ask{i}", f"bid_vol{i}", f"ask_vol{i}")
    for i in range(1, 6)
)


class GetSecurityQuotesCmd(BaseParser):
    response_command = 0x053e
    _requested = None

    def setParams(self, all_stock):
        """按 (market, code) 顺序编码多证券快照请求。"""
        stock_len = len(all_stock)

        if stock_len <= 0:
            return False

        pkgdatalen = stock_len * 7 + 12

        val = (0x10C, 0x02006320, pkgdatalen, pkgdatalen, 0x5053E, 0, 0, stock_len)
        pkg = bytearray(struct.pack("<HIHHIIHH", *val))

        self._requested = []
        for market, code in all_stock:
            if type(code) is str:
                code = code.encode("utf-8")

            self._requested.append((market, code))
            pkg.extend(struct.pack("<B6s", market, code))

        self.send_pkg = pkg

    @guard_response
    def parseResponse(self, body_buf):
        self.require_length(body_buf, 4)
        (num_stock,) = struct.unpack_from("<H", body_buf, 2)
        pos = 4
        stocks = []
        for index in range(num_stock):
            market, code, active1 = struct.unpack_from("<B6sH", body_buf, pos)
            pos += 9
            price, pos = get_price(body_buf, pos)
            last_close_diff, pos = get_price(body_buf, pos)

            open_diff, pos = get_price(body_buf, pos)
            high_diff, pos = get_price(body_buf, pos)
            low_diff, pos = get_price(body_buf, pos)

            reversed_bytes0, pos = get_price(body_buf, pos)
            reversed_bytes1, pos = get_price(body_buf, pos)

            vol, pos = get_price(body_buf, pos)
            cur_vol, pos = get_price(body_buf, pos)

            # 0x053e 的成交额为小端 float32，成交量仍是前面的变长整数。
            (amount,) = struct.unpack_from("<f", body_buf, pos)
            pos += 4

            s_vol, pos = get_price(body_buf, pos)
            b_vol, pos = get_price(body_buf, pos)

            reversed_bytes2, pos = get_price(body_buf, pos)
            reversed_bytes3, pos = get_price(body_buf, pos)

            # 先读完整记录，再按证券类型换算价格，保留截断响应的错误优先级。
            levels = []
            for _ in _BOOK_FIELDS:
                bid, pos = get_price(body_buf, pos)
                ask, pos = get_price(body_buf, pos)
                bid_vol, pos = get_price(body_buf, pos)
                ask_vol, pos = get_price(body_buf, pos)
                levels.append((bid, ask, bid_vol, ask_vol))

            # 旧接口返回单元素元组。
            reversed_bytes4 = struct.unpack_from("<H", body_buf, pos)
            pos += 2
            reversed_bytes5, pos = get_price(body_buf, pos)
            reversed_bytes6, pos = get_price(body_buf, pos)

            reversed_bytes7, pos = get_price(body_buf, pos)
            reversed_bytes8, pos = get_price(body_buf, pos)

            reversed_bytes9, active2 = struct.unpack_from("<hH", body_buf, pos)
            pos += 4

            # 无效市场组合有时返回另一证券的零行情，不能按原列表位置交给调用者。
            if self._requested is not None and (
                num_stock != len(self._requested) or self._requested[index] != (market, code)
            ):
                raise TdxResponseError(
                    f"snapshot identity mismatch at row {index}: received {market}/{code!r}",
                    command=self.command, response=body_buf, kind="unexpected_response",
                )

            code = code.decode("utf-8")
            coefficient = get_security_coefficient(market, code)

            row = OrderedDict()
            row["market"] = market
            row["code"] = code
            row["active1"] = active1
            row["price"] = self._cal_price(price, 0, coefficient)
            row["last_close"] = self._cal_price(price, last_close_diff, coefficient)
            row["open"] = self._cal_price(price, open_diff, coefficient)
            row["high"] = self._cal_price(price, high_diff, coefficient)
            row["low"] = self._cal_price(price, low_diff, coefficient)
            row["servertime"] = self._format_time(str(reversed_bytes0))
            row["reversed_bytes0"] = reversed_bytes0
            row["reversed_bytes1"] = reversed_bytes1
            row["vol"] = vol
            row["cur_vol"] = cur_vol
            row["amount"] = amount
            row["s_vol"] = s_vol
            row["b_vol"] = b_vol
            row["reversed_bytes2"] = reversed_bytes2
            row["reversed_bytes3"] = reversed_bytes3
            for keys, (bid, ask, bid_vol, ask_vol) in zip(_BOOK_FIELDS, levels):
                bid_key, ask_key, bid_vol_key, ask_vol_key = keys
                row[bid_key] = self._cal_price(price, bid, coefficient)
                row[ask_key] = self._cal_price(price, ask, coefficient)
                row[bid_vol_key] = bid_vol
                row[ask_vol_key] = ask_vol
            row["reversed_bytes4"] = reversed_bytes4
            row["reversed_bytes5"] = reversed_bytes5
            row["reversed_bytes6"] = reversed_bytes6
            row["reversed_bytes7"] = reversed_bytes7
            row["reversed_bytes8"] = reversed_bytes8
            row["reversed_bytes9"] = reversed_bytes9 / 100.0  # 涨速
            row["active2"] = active2
            stocks.append(row)

        self.require_consumed(body_buf, pos)
        return stocks

    @staticmethod
    def _cal_price(base_p, diff, coefficient=0.01):
        return float(base_p + diff) * coefficient

    @staticmethod
    def _format_time(time_stamp):
        """将 reversed_bytes0 转为服务端时间，详见 https://github.com/rainx/pytdx/issues/187。"""
        # 占位证券可能只返回几位数字，保留原值，避免拼出虚假的行情时间。
        if not int(time_stamp) or (len(time_stamp) < 7 and time_stamp.isascii() and time_stamp.isdigit()):
            return time_stamp

        time = time_stamp[:8][:-6] + ":"

        if int(time_stamp[-6:-4]) < 60:
            time += "%s:" % time_stamp[-6:-4]
            time += "%06.3f" % (int(time_stamp[-4:]) * 60 / 10000.0)
        else:
            time += "%02d:" % (int(time_stamp[-6:]) * 60 / 1000000)
            time += "%06.3f" % ((int(time_stamp[-6:]) * 60 % 1000000) * 60 / 1000000.0)

        return time
