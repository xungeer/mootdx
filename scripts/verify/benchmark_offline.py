"""Compare two source trees using the same fixtures, interpreter and isolated HOME."""
import argparse
import json
import platform
import statistics
import struct
import subprocess
import sys
import tempfile
import timeit
import tracemalloc
from collections import OrderedDict
from itertools import count
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[2]


def adjustment_cases():
    """Use identical aligned dates and target prices. Count disk I/O, stub both services."""
    import pandas as pd
    from mootdx.utils import adjust, factor

    dates = pd.date_range('2022-01-01', periods=800)
    raw = pd.DataFrame(20., index=dates, columns=['open', 'high', 'low', 'close'])
    records = [{'d': str(day.date()), 'f': str(1 + i / 100)} for i, day in enumerate(dates[::25])]
    response = SimpleNamespace(text='var stock=' + json.dumps({'data': records[::-1]}), is_error=False)
    client = SimpleNamespace(xdxr=lambda **kw: pd.DataFrame({'year': [2022], 'month': [2], 'day': [1]}))
    codes = count(610000)
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(adjust, 'get_config_path', Path(tmp).joinpath),
        patch.object(factor, 'get_config_path', Path(tmp).joinpath),
        patch.object(factor.httpx, 'get', lambda url: response),
        patch.object(adjust.Quotes, 'factory', lambda market: client),
    ):
        yield 'factor_cold', lambda: adjust.to_adjust(raw, str(next(codes)), 'hfq')
        yield 'factor_hot', lambda: adjust.to_adjust(raw, '600036', 'hfq')


def cases():
    import numpy as np
    from mootdx import quotes
    from mootdx.affair import Affair
    from mootdx._protocol.parser.std.get_index_bars import GetIndexBarsCmd
    from mootdx._protocol.parser.std.get_security_bars import GetSecurityBarsCmd
    from mootdx._protocol.parser.std.get_security_quotes import GetSecurityQuotesCmd
    from mootdx.reader import Reader

    fixtures = ROOT / 'tests/fixtures'
    events = json.loads((fixtures / 'connection/standard_session_20261111.json').read_text())['events']
    for parser, rows, header in [(GetIndexBarsCmd, 800, 2), (GetSecurityQuotesCmd, 80, 4),
                                 (GetSecurityBarsCmd, 800, 2)]:
        event = next(e for e in events if e['parser'] == parser.__name__ and e['category'] in (9, None))
        obj = parser(None)
        obj.category = event['category']
        obj.send_pkg = bytes.fromhex(event['request_hex'])
        raw = bytes.fromhex(event['parser_input_hex'])
        # Scale the same record layout. Repeated price deltas are synthetic.
        body = raw[:header-2] + struct.pack('<H', rows) + raw[header:] * (rows // len(event['decoded']))
        yield parser.__name__, lambda p=obj, b=body: p.parseResponse(b)
        if parser is GetSecurityBarsCmd:
            bars = obj.parseResponse(body)
        if parser is GetSecurityQuotesCmd:
            snapshots = obj.parseResponse(body)

    extended = ROOT / 'tests/protocol/fixtures/extended_baseline_wire_20261111.json'
    ext_page = json.loads(extended.read_text(), object_pairs_hook=OrderedDict)['events'][-1]['decoded'] * 350
    std = quotes.StdQuotes.__new__(quotes.StdQuotes)
    std.client = SimpleNamespace(get_security_bars=lambda *args: bars[:args[-1]])
    std.client.get_index_bars = std.client.get_security_bars
    std.client.get_security_quotes = lambda symbols: snapshots[:len(symbols)]
    for size in (1, 80):
        yield f'quotes_{size}', lambda n=size: std.quotes(['000001'] * n)
    ext = quotes.ExtQuotes.__new__(quotes.ExtQuotes)
    ext.client = SimpleNamespace(get_instrument_bars=lambda **kw: ext_page[:kw['count']])
    # Stub the module's clock only in this offline process. No network calls.
    quotes.time = SimpleNamespace(sleep=lambda seconds: None)
    for size in (800, 4000, 32000):
        yield f'bars_{size}', lambda n=size: std.bars('600036', offset=n)
    yield 'ext_bars', lambda: ext.bars(9, 47, 'IFL0', offset=3500)
    # Isolate list assembly from DataFrame conversion.
    quotes.to_data = lambda rows, **kwargs: rows
    yield 'index_pages', lambda: std.index_bars(offset=64000)
    reader = Reader.factory(tdxdir=str(fixtures))
    yield 'daily', lambda: reader.daily('688001')
    yield 'minute', lambda: reader.minute('688001')
    yield 'block', lambda: reader.block('block_gn.dat')
    yield from adjustment_cases()

    # v0.13.1 constructs a downloader even for local reports. Disable server discovery.
    quotes.config.setup = lambda: True
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'gpcw20251231.dat'
        count, width = 2048, 580
        with path.open('wb') as output:
            output.write(struct.pack('<hIHIII', 0, 20251231, count, 0, 4 * width, 0))
            for i in range(count):
                offset = 20 + 11 * count + 4 * width * i
                output.write(struct.pack('<6scI', f'{i:06d}'.encode(), b'\x01', offset))
            output.write(np.random.default_rng(63).random((count, width), dtype=np.float32).astype('<f4').tobytes())
        archive = path.with_suffix('.zip')
        with ZipFile(archive, 'w', compression=ZIP_DEFLATED) as zipped:
            zipped.write(path, path.name)
        yield 'financial_dat', lambda: Affair.parse(tmp, path.name)
        yield 'financial_zip', lambda: Affair.parse(tmp, archive.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--rounds', type=int, default=9)
    args = parser.parse_args()
    sys.path.insert(0, str(args.root.resolve()))
    import pandas as pd
    import mootdx

    print(platform.python_version(), pd.__version__, mootdx.__file__)
    print('case rows median_ms min_ms max_ms rows_per_s peak_KiB')

    def cli():
        subprocess.run([sys.executable, '-m', 'mootdx', '--help'], cwd=args.root,
                       check=True, stdout=subprocess.DEVNULL)

    cli()
    times = [x * 1000 for x in timeit.repeat(cli, number=1, repeat=args.rounds)]
    print('cli_help', 1, statistics.median(times), min(times), max(times), '-', '-')
    for name, run in cases():
        rows = len(run())
        if not rows:
            raise ValueError(f'{name} returned no data')
        repeat = 1 if name.startswith('financial') else max(1, min(20, 16000 // rows))
        timings = [x * 1000 / repeat for x in timeit.repeat(run, repeat=args.rounds, number=repeat)]
        median = statistics.median(timings)
        tracemalloc.start()
        run()
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        print(name, rows, *(f'{v:.3f}' for v in (median, min(timings), max(timings))),
              round(rows * 1000 / median), round(peak / 1024, 1), flush=True)


if __name__ == '__main__':
    main()
