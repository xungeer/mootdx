# cython: language_level=3
from mootdx._protocol.parser.std.get_security_bars import _BarsCmd


class GetIndexBarsCmd(_BarsCmd):
    _with_breadth = True
