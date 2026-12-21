# cython: language_level=3
import numpy as np
import pandas as pd

from mootdx._protocol.reader.base_reader import _BarReader
from mootdx._protocol.reader.base_reader import _daily_index


class TdxExHqDailyBarReader(_BarReader):
    """读取通达信扩展市场日线。"""

    _format = "<IffffIIf"
    _fields = ("date", *_BarReader._prices, "amount", "volume", "jiesuan")

    def get_df(self, code_or_file, **kwargs):
        rows = self._bar_array(self._bar_path(code_or_file))
        index = _daily_index(rows["date"])
        if not rows.size:
            return pd.DataFrame(columns=[*self._fields[1:], "hk_stock_amount"], index=index)

        data = {field: self._as_float(rows[field]) for field in self._prices}
        data["amount"] = rows["amount"].astype(np.int64)
        data["volume"] = rows["volume"].astype(np.int64)
        data["jiesuan"] = self._as_float(rows["jiesuan"])
        # 同一组四字节在港股文件中表示浮点成交额。
        data["hk_stock_amount"] = self._as_float(rows["amount"].view("<f4"))
        return pd.DataFrame(data, index=index)
