"""Offline startup, configuration and server selection contracts."""
import importlib
import subprocess
import sys
import textwrap
from unittest.mock import MagicMock

import pytest

from mootdx import config


@pytest.mark.parametrize('first', ['mootdx', 'mootdx.server', 'mootdx.utils', 'mootdx.protocol', 'mootdx.quotes'])
def test_package_import_order(first, tmp_path):
    # conftest imports pandas, so exercise startup in a fresh interpreter.
    script = textwrap.dedent("""
        import importlib
        import sys
        from pathlib import Path

        Path.home = classmethod(lambda cls: Path(sys.argv[2]))
        before = set(sys.modules)
        importlib.import_module(sys.argv[1])
        import mootdx
        from mootdx import config, server, utils
        from mootdx.protocol import TdxHq_API, TdxExHq_API

        module = importlib.import_module('mootdx.server')
        assert server is module.server and callable(server)
        assert (TdxHq_API, TdxExHq_API) == (module.TdxHq_API, module.TdxExHq_API)
        assert mootdx.get_config_path is utils.get_config_path
        assert Path(config.CONF) == Path.home() / '.mootdx' / 'config.json'
        assert Path(config.CONF).parent.is_dir() and not Path(config.CONF).exists()
        for market in ('HQ', 'EX', 'GP'):
            assert config.get('SERVER.' + market) is getattr(mootdx, market + '_HOSTS')
        if sys.argv[1] != 'mootdx.quotes':
            assert not {'pandas', 'httpx', 'mootdx._protocol.reader'} & (set(sys.modules) - before)
        if sys.argv[1] in ('mootdx.protocol', 'mootdx.quotes'):
            assert TdxHq_API.to_df({'close': 42}).equals(utils.to_data([{'close': 42}]))
    """)
    subprocess.run([sys.executable, '-B', '-c', script, first, str(tmp_path)], check=True)


@pytest.mark.parametrize('initial', [None, '{', '{"TDXDIR":"first"}'])
def test_setup_loads_existing_or_regenerated_config(monkeypatch, tmp_path, initial):
    path = tmp_path / 'config.json'
    monkeypatch.setattr(config, 'CONF', str(path))
    monkeypatch.setattr(config, 'settings', config.clone())
    if initial is not None:
        path.write_text(initial, encoding='utf-8')
    bestip = MagicMock(side_effect=lambda **kw: path.write_text('{"TDXDIR":"first"}', encoding='utf-8'))
    monkeypatch.setattr(config, 'bestip', bestip)

    assert config.setup() and config.get('TDXDIR') == 'first'
    path.write_text('{"TDXDIR":"second"}', encoding='utf-8')
    assert config.setup() and config.get('TDXDIR') == 'second'
    if initial is None or initial == '{':
        bestip.assert_called_once_with(console=False, limit=5, sync=False)
    else:
        bestip.assert_not_called()


@pytest.mark.parametrize('market,method', [('HQ', 'get_security_count'), ('EX', 'get_instrument_count')])
def test_server_probe_uses_selected_client(monkeypatch, market, method):
    module = importlib.import_module('mootdx.server')
    selected, unused = MagicMock(), MagicMock()
    monkeypatch.setattr(module, 'TdxHq_API', selected if market == 'HQ' else unused)
    monkeypatch.setattr(module, 'TdxExHq_API', selected if market == 'EX' else unused)

    result = module.connect2({'addr': '127.0.0.1', 'port': '7709'}, market)
    assert result['time'] is not None
    selected.assert_called_once_with()
    unused.assert_not_called()
    selected.return_value.connect.assert_called_once_with('127.0.0.1', 7709, time_out=0.7)
    getattr(selected.return_value, method).assert_called_once_with()
