import struct

import pytest

from mootdx._protocol.parser.std.get_index_bars import GetIndexBarsCmd
from mootdx.protocol import GetSecurityBarsCmd, get_price, get_volume


@pytest.mark.parametrize(('word', 'expected'), [
    (0, 0.0),
    (1, float.fromhex('0x1.000002p-127')),
    (0x3F800000, 32768.5),
    (0x427F0000, 540.0),
    (0x42800001, 544.0000076293945),
    (0x42810000, 64.5),
    (0x42FFFFFF, 127.99999237060547),
    (0x43000000, 128.0),
    (0xFFFFFFFF, float.fromhex('0x1.fffffep+384')),
])
def test_volume_preserves_legacy_exponent_boundaries(word, expected):
    # 通达信量额字段与普通 IEEE 754 单精度值在边界处的解释不同。
    assert get_volume(word) == expected


def test_signed_price_continuations_and_offsets():
    buf = bytes.fromhex('3f c1 82 01 40')
    assert get_price(buf, 0) == (63, 1)
    assert get_price(buf, 1) == (-(1 + (2 << 6) + (1 << 13)), 4)
    assert get_price(buf, 4) == (0, 5)
    with pytest.raises(IndexError):
        get_price(buf[:3], 1)


@pytest.mark.parametrize(('command', 'suffix'), [
    (GetSecurityBarsCmd, b''),
    (GetIndexBarsCmd, struct.pack('<HH', 10, 3)),
])
def test_price_override_receives_integer_deltas_and_previous_close(command, suffix):
    class InspectPrices(command):
        def _cal_price1000(self, base_p, diff):
            return base_p, diff

    parser = InspectPrices(None)
    parser.category = 9
    record = struct.pack('<I4BII', 20261110, 3, 4, 5, 0x42, 0, 0) + suffix
    first, second = parser.parseResponse(struct.pack('<H', 2) + record * 2)
    assert first['open'] == (3, 0)
    assert first['low'] == (3, -2)
    assert second['open'] == (3, 7)
    assert second['close'] == (10, 4)
