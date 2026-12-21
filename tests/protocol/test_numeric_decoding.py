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


@pytest.mark.parametrize('category', [7, 8])
@pytest.mark.parametrize(('minute_hex', 'five_minute_hex', 'amounts'), [
    (
        'fdb31203000000000000000000000000'
        'fdb313030001010000cc0d4840420948'
        'fdb31403000000000000000000000000'
        'fdb31503410000000080a24400609d44'
        'fdb31603000000000000000000001842',
        'fdb316030000010000110f4880860a48',
        [0, 140553, 0, 1259, 38],
    ),
    (
        'fdb34e03000000000000000000000000'
        'fdb34f03004100410040b5450048af45'
        'fdb35003000000000000000000000000'
        'fdb35103410000000000c84200000842'
        'fdb35203000000000000000000000000',
        'fdb35203004200420060b8450058b045',
        [0, 5609, 0, 34, 0],
    ),
], ids=['560050-1310', '560050-1410'])
def test_etf_minute_amounts_match_separately_requested_five_minute_bars(
    category, minute_hex, five_minute_hex, amounts,
):
    # 560050，2026-10-21 13:06–13:10 和 14:06–14:10。两个周期各自截取
    # 0x052d 原始记录，仅重建条数。价格依赖前一条收盘，量额可独立核对。
    parser = GetSecurityBarsCmd(None)
    parser.setParams(category, 1, '560050', 0, 5)
    rows = parser.parseResponse(bytes.fromhex('0500' + minute_hex))
    parser.setParams(0, 1, '560050', 0, 1)
    five, = parser.parseResponse(bytes.fromhex('0100' + five_minute_hex))
    assert rows[-1]['datetime'] == five['datetime']
    assert [row['amount'] for row in rows] == amounts
    assert sum(row['amount'] for row in rows) == five['amount']
    assert rows[-1]['vol'] == 0


def test_fund_amount_decoding_is_scoped_to_each_minute_request():
    # 同一解析器先后处理深市基金、股票和其他周期，不能沿用上一次的量额格式。
    parser = GetSecurityBarsCmd(None)
    body = bytes.fromhex('0100 fdb31603000000000000000000001842')
    parser.setParams(8, 0, b'159629', 0, 1)
    assert parser.parseResponse(body)[0]['amount'] == 38
    for category, market, code in [(8, 0, '000001'), (7, 1, '600000'), (0, 1, '560050')]:
        parser.setParams(category, market, code, 0, 1)
        assert parser.parseResponse(body)[0]['amount'] == get_volume(0x42180000)
    index = GetIndexBarsCmd(None)
    index.setParams(7, 1, '560050', 0, 1)
    assert index.parseResponse(body + bytes(4))[0]['amount'] == get_volume(0x42180000)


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
