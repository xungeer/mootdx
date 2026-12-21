from collections import OrderedDict

import pandas as pd

from mootdx.utils import get_stock_markets, to_data


def test_shanghai_bonds_override_shorter_shenzhen_prefixes():
    assert get_stock_markets(['132026', '204001', '131810', '200012', '920047']) == [
        [1, '132026'], [1, '204001'], [0, '131810'], [0, '200012'], [2, '920047'],
    ]


def test_bar_table_preserves_column_alignment_and_seconds():
    rows = [OrderedDict(datetime='2024-01-02 09:31:01', vol=1, close=2),
            OrderedDict(close=3, vol=4, datetime='2024-01-02 09:31:02'),
            OrderedDict(datetime='2024-01-02 09:31:03', extra=5)]
    expected = pd.DataFrame(rows)
    expected.index = pd.to_datetime(expected.datetime)
    expected['volume'] = expected.vol
    pd.testing.assert_frame_equal(to_data(rows), expected)
