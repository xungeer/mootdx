"""扩展行情中已用同市场快照、K 线和逐笔核对的字段。"""
import struct


DERIVATIVES = frozenset((4, 5, 6, 7, 8, 9, 28, 29, 30, 47))
_CASH = frozenset((27, 31, 43, 44, 48, 49, 62, 71, 102))
_TICK_DIVISORS = dict.fromkeys(DERIVATIVES | _CASH, 1000)
_TICK_DIVISORS.update({8: 10000, 9: 10000})


def tick_price(market, raw):
    divisor = _TICK_DIVISORS.get(market)
    return raw / divisor if divisor else raw


def bar_values(body, pos, market):
    # 0x23ff 和 0x240d 共用记录结构。OHLC 后的字只能表示一个量。
    opening, high, low, close, position, trade, price = struct.unpack_from("<ffffIIf", body, pos)
    if market in DERIVATIVES:
        amount = None
    else:
        amount, = struct.unpack_from("<f", body, pos + 16)
        if market in _CASH:
            position = None
    return opening, high, low, close, position, trade, price, amount
