"""Offline CLI and executable sample contracts."""
import runpy
from importlib import import_module
from pathlib import Path
from unittest.mock import Mock, call, patch

import pandas as pd
import pytest
from click.testing import CliRunner

from mootdx.__main__ import entry
from mootdx.affair import Affair
from mootdx.logger import console, logger
from mootdx.quotes import Quotes, StdQuotes

SAMPLES = Path(__file__).resolve().parents[1] / 'sample'


def invoke(*args):
    result = CliRunner().invoke(entry, args, catch_exceptions=False)
    assert result.exit_code == 0, result.output
    return result.output


@pytest.mark.parametrize('command', ['quotes', 'bundle'])
@pytest.mark.parametrize('action, frequency', [
    (None, 9), ('bars', 9), ('daily', 9), ('minute', 8), ('fzline', 0), ('unknown', 9),
])
def test_online_period_and_default_output(command, action, frequency, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with patch.object(Quotes, 'factory') as factory:
        client = factory.return_value
        client.bars.return_value = pd.DataFrame({'close': [12.5]})
        output = invoke(command, *(['-a', action] if action else []))

    factory.assert_called_once_with(market='std', multithread=True)
    client.bars.assert_called_once_with(symbol='600000', frequency=frequency)
    client.close.assert_called_once_with()
    if command == 'bundle':
        assert pd.read_csv('bundle/600000.csv').close.tolist() == [12.5]
    else:
        assert '12.5' in output
        assert not list(tmp_path.iterdir())


def test_bundle_preserves_order_and_stops_on_failure(tmp_path):
    with patch.object(Quotes, 'factory') as factory:
        client = factory.return_value
        client.bars.side_effect = [pd.DataFrame({'close': [12.5]}), RuntimeError('offline')]
        with pytest.raises(RuntimeError, match='offline'):
            invoke('bundle', '-m', 'ext', '-s', '47#IFL0，47#IHL0,47#ICL0', '-a', 'minute',
                   '-o', str(tmp_path), '-e', 'json')

    factory.assert_called_once_with(market='ext', multithread=True)
    assert client.bars.call_args_list == [call(symbol='47#IFL0', frequency=8), call(symbol='47#IHL0', frequency=8)]
    client.close.assert_called_once_with()
    assert pd.read_json(tmp_path / '47#IFL0.json').close.tolist() == [12.5]


def test_quotes_closes_on_failure():
    with patch.object(Quotes, 'factory') as factory:
        factory.return_value.bars.side_effect = RuntimeError('offline')
        with pytest.raises(RuntimeError, match='offline'):
            invoke('quotes')
        factory.return_value.close.assert_called_once_with()


def test_affair_download_avoids_redundant_listing(tmp_path):
    target = tmp_path / 'ignored.csv'
    with patch.object(Affair, 'files') as files, patch.object(Affair, 'fetch') as fetch:
        invoke('affair')
        invoke('affair', '-f', 'gpcw20241231', '-o', str(target))
        invoke('affair', '-f', 'all', '-o', str(target))
        invoke('affair', '--downall', '-o', str(target))
    files.assert_not_called()
    assert fetch.call_args_list == [
        call(downdir='output', filename='gpcw20241231.zip'), call(downdir='output'), call(downdir='output'),
    ]
    assert not target.exists()


def test_affair_list_priority_and_parse_validation(tmp_path):
    filename = 'gpcw20241231.zip'
    manifest = [{'filename': filename, 'hash': 'abc', 'filesize': 10}]
    target = tmp_path / 'report.csv'
    with patch.object(Affair, 'files', return_value=manifest), patch.object(Affair, 'parse') as parse:
        assert filename in invoke('affair', '-l', '-p', filename)
        invoke('affair', '-p', 'missing', '-o', str(target))
        parse.assert_not_called()
        assert not target.exists()

        parse.return_value = pd.DataFrame({'value': [12]})
        invoke('affair', '-p', filename, '-d', str(tmp_path), '-o', str(target))
        parse.assert_called_once_with(downdir=str(tmp_path), filename=filename)
        assert pd.read_csv(target).value.tolist() == [12]


def test_bestip_does_not_leak_debug_logging():
    original = logger.level, console.level, list(logger.handlers)
    with patch.object(import_module('mootdx.server'), 'bestip') as bestip:
        invoke('bestip', '-l', '3', '-v')
        bestip.assert_called_once_with(limit=3, console=True, sync=False)
    assert (logger.level, console.level, logger.handlers) == original


def test_online_samples_use_public_apis_and_release_client(capsys):
    row = {'datetime': '2024-01-03 15:00', 'open': 16.4, 'close': 17., 'high': 19., 'low': 15., 'vol': 1.}
    factor = pd.DataFrame({'factor': [2.]}, index=pd.to_datetime(['2024-01-01']))
    client = object.__new__(StdQuotes)
    client.server = ('127.0.0.1', 7709)
    client.client = Mock(auto_retry=True, raise_exception=False)
    client.client.get_security_bars.return_value = [row]
    with (
        patch.object(Quotes, 'factory', return_value=client) as factory,
        patch('mootdx.quotes.ServerAdjustedTdxHqAPI') as server,
        patch('mootdx.tools.reversion.fq_factor', return_value=factor),
    ):
        server.return_value.get_server_adjusted_bars.return_value = [row]
        for name in ['basic_quotes.py', 'basic_adjust.py']:
            runpy.run_path(str(SAMPLES / name))
        factory.assert_not_called()

        runpy.run_path(str(SAMPLES / 'basic_quotes.py'), run_name='__main__')
        assert '17.0' in capsys.readouterr().out
        runpy.run_path(str(SAMPLES / 'basic_adjust.py'), run_name='__main__')
        output = capsys.readouterr().out
        assert '17.0' in output and '8.5' in output
        assert client.client.close.call_count == 2
