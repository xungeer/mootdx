# cython: language_level=3
from collections import OrderedDict

import numpy as np
import pandas as pd

from mootdx._protocol.reader.base_reader import _BarReader


class TdxMinBarReader(_BarReader):
    """旧版 .1/.5 每条 32 字节，价格以分记录，成交量以股记录。"""

    _format = "<HHIIIIfII"
    _fields = ("date", "minutes", *_BarReader._prices, "amount", "volume", "reserved")
    _separate_path_arg = True
    _integer_prices = True

    def parse_data_by_file(self, filename):
        return self._records(super().parse_data_by_file(filename))

    def _records(self, rows):
        """保留逐行接口的日期分量、字段顺序及 Python 标量。"""
        result = []
        for date, minutes, op, high, low, close, amount, volume, _ in rows:
            year, month, day = self._parse_date(date)
            hour, minute = self._parse_time(minutes)
            if self._integer_prices:
                op, high, low, close = op / 100, high / 100, low / 100, close / 100
            row = OrderedDict()
            row["date"] = f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}"
            row["year"], row["month"], row["day"] = year, month, day
            row["hour"], row["minute"] = hour, minute
            row["open"], row["high"], row["low"], row["close"] = op, high, low, close
            row["amount"], row["volume"] = amount, volume
            result.append(row)
        return result

    def get_df(self, code_or_file, **kwargs):
        rows = self._bar_array(self._bar_path(code_or_file))
        # 压缩日期 = (年 - 2004) * 2048 + 月 * 100 + 日。每个交易日只解析一次。
        days, positions = np.unique(rows["date"], return_inverse=True)
        days = days.astype(np.int32)
        dates = pd.to_datetime((days // 2048 + 2004) * 10000 + days % 2048, format="%Y%m%d", errors="coerce")
        if not rows.size or dates.hasnans or rows["minutes"].max() >= 1440:
            # 空文件、非法日期或时间仍按原路径解析，避免把越界时间滚动到次日。
            frame = pd.DataFrame(self._records(rows.tolist()))
            frame.index = pd.to_datetime(frame.date)
            return frame[[*self._prices, "amount", "volume"]]

        index = dates.to_numpy()[positions] + rows["minutes"].astype("timedelta64[m]")
        data = {field: self._as_float(rows[field]) for field in self._prices}
        if self._integer_prices:
            for field in self._prices:
                data[field] /= 100
        data["amount"] = self._as_float(rows["amount"])
        data["volume"] = rows["volume"].astype(np.int64)
        return pd.DataFrame(data, index=pd.DatetimeIndex(index, name="date"))
