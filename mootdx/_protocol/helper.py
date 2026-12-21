# cython: language_level=3
import struct
from datetime import datetime
from math import ldexp
from operator import index

from mootdx._protocol.constants import BJ_A_STOCK_PREFIXES
from mootdx._protocol.constants import BJ_BOND_PREFIXES
from mootdx._protocol.constants import SECURITY_COEFFICIENT
from mootdx._protocol.constants import SH_FUND_PREFIXES
from mootdx._protocol.constants import SZ_FUND_PREFIXES
from mootdx._protocol.logger import logger


def get_price(data, pos):
    """首字节含符号和 6 位数值，后续每个字节补 7 位，最高位表示继续。"""
    first = byte = data[pos]
    value = first & 0x3F
    pos += 1
    shift = 6
    while byte & 0x80:
        byte = data[pos]
        value += (byte & 0x7F) << shift
        pos += 1
        shift += 7
    return (-value if first & 0x40 else value), pos


def get_volume(vol):
    """解码通达信量额字段，保留历史解码器对小指数的特殊处理。"""
    if vol == 0:
        return 0.0

    vol = index(vol)  # 兼容 NumPy 等整数标量，避免无符号指数下溢。
    # 当最高字节小于 67 (0x43) 且第二字节 <= 0x80 时，
    # 旧版单独反转了第二字节的负指数。
    # 保留逐字节的加法顺序，避免低位舍入发生变化。
    if vol < 0x43000000:
        high = (vol >> 16) & 0xFF
        if high <= 0x80:
            exponent = 2 * (vol >> 24) - 134
            low_exponent = exponent + (high >> 7)
            return (
                ldexp(1, exponent + 7)
                + ldexp(high, -exponent)
                + ldexp((vol >> 8) & 0xFF, low_exponent - 8)
                + ldexp(vol & 0xFF, low_exponent - 16)
            )
    # 常规值的尾数补上隐含首位，指数扣除偏移 127 和尾数位数 23。
    return ldexp(0x800000 | (vol & 0x7FFFFF), (vol >> 23) - 150)


def get_datetime(category, buffer, pos):
    """分钟线使用压缩的日历和分钟数，其他周期使用 YYYYMMDD。"""
    raw = buffer[pos:pos + 4]
    if category < 4 or category == 7 or category == 8:
        packed, minutes = struct.unpack("<HH", raw)
        year = (packed >> 11) + 2004
        month, day = divmod(packed & 0x7FF, 100)
        hour, minute = divmod(minutes, 60)
    else:
        (packed,) = struct.unpack("<I", raw)
        year, remainder = divmod(packed, 10000)
        month, day = divmod(remainder, 100)
        hour, minute = 15, 0
    return year, month, day, hour, minute, pos + 4


def get_time(buffer, pos):
    """
    获取时间
    :param buffer:
    :param pos:
    :return:
    """
    (minutes,) = struct.unpack("<H", buffer[pos: pos + 2])

    hour = int(minutes / 60)
    minute = minutes % 60

    pos += 2

    return hour, minute, pos


def index_bytes(data, pos):
    return data[pos]


def get_security_coefficient(market=None, code=None):
    return SECURITY_COEFFICIENT[get_security_type(market, code)][0]


def get_transaction_coefficient(market, code):
    """当日 0x0fc5 和历史 0x0fb5 分笔共用价格系数，债券和回购有别于快照、分时。"""
    security_type = get_security_type(market, code)
    if security_type.endswith("_BOND"):
        return 0.001
    return SECURITY_COEFFICIENT[security_type][0]


def get_security_type(market, code):
    """
    获取股票类型, A股, B股, 指数等

    :param market: 市场
    :param code: 代码
    :return:
    """

    # 协议层既可能传字符串，也可能传已经编码的 6 字节代码。
    if isinstance(code, (bytes, bytearray)):
        code = bytes(code).decode("ascii")
    else:
        code = str(code)
    code_head = code[:2]

    if market in ["SZ", "sz", 0]:
        if code_head in ["00", "30"]:
            return "SZ_A_STOCK"

        if code_head in ["20"]:
            return "SZ_B_STOCK"

        if code_head in ["39"]:
            return "SZ_INDEX"

        if code_head in SZ_FUND_PREFIXES:
            return "SZ_FUND"

        if code_head in ["10", "11", "12", "13", "14", "19", "50", "52", "56"]:
            return "SZ_BOND"

    if market in ["SH", "sh", 1]:
        if code_head in ["60", "68"]:  # 688XXX科创板
            return "SH_A_STOCK"

        if code_head in ["90"]:
            return "SH_B_STOCK"

        if code_head in ["00", "88", "99"]:
            return "SH_INDEX"

        if code_head in SH_FUND_PREFIXES:
            return "SH_FUND"

        if code_head in ("01", "02", "10", "11", "12", "13", "14", "15", "16", "17", "18",
                         "19", "20", "23", "24", "27"):
            return "SH_BOND"

    if market in ["BJ", "bj", 2]:
        if code_head in BJ_A_STOCK_PREFIXES:
            return "BJ_A_STOCK"

        if code_head in ["89"]:  # 899XXX北交所指数
            return "BJ_INDEX"

        if code_head in BJ_BOND_PREFIXES:
            return "BJ_BOND"

    logger.debug("Unknown security exchange !")
    raise NotImplementedError


def dump(buf):
    from pprint import pprint

    try:
        from hexdump import hexdump

        pprint(hexdump(buf))
    except ImportError:
        pprint(buf)


def time_frame(current_time=None):
    """
    判断时间是否在交易时间段内
    :param current_time: 要检查的时间, 如果空则默认当前时间
    :return: 在交易时间段内返回 True， 否则返回 False
    """
    current_time = current_time or datetime.now()

    start_time = datetime.strptime(str(current_time.date()) + '9:30', '%Y-%m-%d%H:%M')
    end_time = datetime.strptime(str(current_time.date()) + '11:30', '%Y-%m-%d%H:%M')

    if start_time < current_time < end_time:
        return True

    start_time = datetime.strptime(str(current_time.date()) + '13:00', '%Y-%m-%d%H:%M')
    end_time = datetime.strptime(str(current_time.date()) + '15:00', '%Y-%m-%d%H:%M')

    if start_time < current_time < end_time:
        return True

    return False
