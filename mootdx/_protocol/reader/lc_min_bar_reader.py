# cython: language_level=3
from mootdx._protocol.reader.min_bar_reader import TdxMinBarReader


class TdxLCMinBarReader(TdxMinBarReader):
    """新版 .lc1/.lc5 的四个价格字段均为浮点数，无需缩放。"""

    _format = "<HHfffffII"
    _separate_path_arg = False
    _integer_prices = False
