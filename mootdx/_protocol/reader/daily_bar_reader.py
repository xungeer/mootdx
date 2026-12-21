# cython: language_level=3
from pathlib import Path

import pandas as pd

from mootdx._protocol import constants
from mootdx._protocol.helper import get_security_type
from mootdx._protocol.logger import logger
from mootdx._protocol.reader.base_reader import TdxFileNotFoundException as TdxFileNotFoundException
from mootdx._protocol.reader.base_reader import TdxNotAssignVipdocPathException
from mootdx._protocol.reader.base_reader import _BarReader
from mootdx._protocol.reader.base_reader import _daily_index


class TdxDailyBarReader(_BarReader):
    """读取通达信标准市场日线。"""

    _format = "<IIIIIfII"
    _separate_path_arg = True

    SECURITY_EXCHANGE = constants.SECURITY_EXCHANGE.copy()
    SECURITY_TYPE = constants.SECURITY_TYPE.copy()

    # 本地 .day 与在线行情的沪深债券价格系数不同。每项分别缩放价格和成交量。
    SECURITY_COEFFICIENT = {
        "SH_A_STOCK": [0.01, 0.01],
        "SH_B_STOCK": [0.001, 0.01],
        "SH_INDEX": [0.01, 1.0],
        "SH_FUND": [0.001, 1.0],
        "SH_BOND": [0.001, 1.0],
        "SZ_A_STOCK": [0.01, 0.01],
        "SZ_B_STOCK": [0.01, 0.01],
        "SZ_INDEX": [0.01, 1.0],
        "SZ_FUND": [0.001, 0.01],
        "SZ_BOND": [0.001, 0.01],
        "BJ_A_STOCK": [0.01, 0.01],
        "BJ_INDEX": [0.01, 1.0],
        "BJ_FUND": [0.001, 1.0],
        "BJ_BOND": [0.001, 1.0],
    }

    def generate_filename(self, code, exchange):
        if not self.vipdoc_path:
            raise TdxNotAssignVipdocPathException(r"Please provide a vipdoc path , such as c:\\newtdx\\vipdoc")
        return str(Path(self.vipdoc_path, exchange, "lday", f"{exchange}{code}.day"))

    def get_kline_by_code(self, code, exchange):
        return self.parse_data_by_file(self.generate_filename(code, exchange))

    def get_df(self, code_or_file, exchange=None):
        if not exchange:
            return self.get_df_by_file(code_or_file)
        return self.get_df_by_code(code_or_file, exchange)

    def get_df_by_file(self, filename):
        path = self._bar_path(filename)
        security_type = self.get_security_type(filename)
        if security_type not in self.SECURITY_TYPE:
            logger.exception("Unknown security type !\n")
            raise NotImplementedError

        price_scale, volume_scale = self.SECURITY_COEFFICIENT[security_type]
        rows = self._bar_array(path)
        index = _daily_index(rows["date"], errors="coerce")
        if not rows.size:
            return pd.DataFrame(columns=[*self._prices, "amount", "volume"], index=index)

        data = {field: rows[field] * price_scale for field in self._prices}
        data["amount"] = self._as_float(rows["amount"])
        data["volume"] = rows["volume"] * volume_scale
        return pd.DataFrame(data, index=index)

    def get_df_by_code(self, code, exchange):
        return self.get_df_by_file(self.generate_filename(code, exchange))

    def get_security_type(self, filename):
        logger.debug(f"get_security_type name: {filename}")
        basename = Path(filename).stem
        return get_security_type(basename[:2].lower(), basename[2:4])
