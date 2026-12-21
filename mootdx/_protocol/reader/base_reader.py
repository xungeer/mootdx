# cython: language_level=3
import struct
from pathlib import Path

import numpy as np
import pandas as pd


class TdxFileNotFoundException(Exception):
    pass


class TdxNotAssignVipdocPathException(Exception):
    pass


class BaseReader:
    def __init__(self, vipdoc_path=None):
        self.vipdoc_path = vipdoc_path

    @staticmethod
    def unpack_records(fmt, data):
        """按需解包，遇到不完整的尾记录时由 unpack_from 抛出异常。"""
        record = struct.Struct(fmt)
        return (record.unpack_from(data, offset) for offset in range(0, len(data), record.size))

    def get_df(self, code_or_file, exchange=None):
        raise NotImplementedError("not yet")

    @staticmethod
    def _parse_date(num):
        year, month_day = divmod(num, 2048)
        month, day = divmod(month_day, 100)
        return year + 2004, month, day

    @staticmethod
    def _parse_time(num):
        return divmod(num, 60)


class _BarReader(BaseReader):
    """逐条解包和按列读取共用同一个小端记录格式。"""

    _prices = ("open", "high", "low", "close")
    _fields = ("date", *_prices, "amount", "volume", "reserved")
    _separate_path_arg = False

    def _bar_path(self, filename):
        path = Path(filename)
        if not path.is_file():
            # 旧版 .day 和 .1/.5 的异常参数单独包含文件名。
            if self._separate_path_arg:
                raise TdxFileNotFoundException("no tdx kline data, please check path %s", filename)
            raise TdxFileNotFoundException(f"no tdx kline data, please check path {filename}")
        return path

    def parse_data_by_file(self, filename):
        return self.unpack_records(self._format, self._bar_path(filename).read_bytes())

    @staticmethod
    def _as_float(values):
        # 与 struct.unpack 一致，信令 NaN 转成 Python 双精度时不触发浮点异常。
        with np.errstate(invalid="ignore"):
            return values.astype(float)

    def _bar_array(self, path):
        content = path.read_bytes()
        # 每个字段都是一个标量，I/H/f 在 struct 与 NumPy 中的含义一致。
        dtype = np.dtype([(name, "<" + kind) for name, kind in zip(self._fields, self._format[1:], strict=True)])
        remainder = len(content) % dtype.itemsize
        if remainder:
            # 保留原有 struct.error 和最后一条不完整记录的偏移量。
            struct.unpack_from(self._format, content, len(content) - remainder)
        return np.frombuffer(content, dtype=dtype)


def _daily_index(dates, errors="raise"):
    """正常的 YYYYMMDD 直接按整数解析，异常日期保留旧版的字符串解析规则。"""
    if dates.size and dates.min() >= 10000000 and dates.max() <= 99999999:
        index = pd.to_datetime(dates, format="%Y%m%d", errors="coerce")
        if not index.hasnans:
            return index.rename("date")
    values = [f"{s[:4]}-{s[4:6]}-{s[6:]}" for s in map(str, dates.tolist())]
    return pd.DatetimeIndex(pd.to_datetime(pd.Series(values, dtype=object), errors=errors), name="date")
