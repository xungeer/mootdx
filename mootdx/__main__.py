import logging
from contextlib import closing
from functools import partial
from pathlib import Path

import click

from mootdx import __version__
from mootdx.consts import KLINE_1MIN, KLINE_5MIN, KLINE_RI_K
from mootdx.logger import console, logger
from mootdx.utils import get_config_path, to_file

_INTRADAY = {'minute': KLINE_1MIN, 'fzline': KLINE_5MIN}
_ACTION_HELP = 'bars 和 daily 取日线，minute 取 1 分钟线，fzline 取 5 分钟线。其他值回退到日线。'
_MARKET_HELP = 'std 为标准市场，ext 为扩展市场（代码须带市场 ID，如 47#IFL0）。'
_OUTPUT_HELP = '导出文件路径，支持 .csv、.json、.xlsx、.xls 和 .h5。'


def _show_frame(feed, output):
    if output:
        to_file(feed, output)
    click.echo(feed)


def _enable_verbose():
    ctx = click.get_current_context()
    for target in (logger, console):
        ctx.call_on_close(partial(target.setLevel, target.level))
        target.setLevel(logging.DEBUG)


@click.group(context_settings={'help_option_names': ['-h', '--help'], 'show_default': True})
@click.version_option(__version__, '-V', '--version', prog_name='Mootdx', message='%(prog)s: v%(version)s')
def entry():
    """读取通达信行情、处理财务文件或选择服务器。"""


@entry.command(help='查询单个证券的在线 K 线。')
@click.option('-o', '--output', default=None, help=_OUTPUT_HELP)
@click.option('-s', '--symbol', default='600000', help='证券代码。')
@click.option('-a', '--action', default='bars', help=_ACTION_HELP)
@click.option('-m', '--market', default='std', help=_MARKET_HELP)
def quotes(symbol, action, market, output):
    from mootdx.quotes import Quotes

    with closing(Quotes.factory(market=market, multithread=True)) as client:
        feed = client.bars(symbol=symbol, frequency=_INTRADAY.get(action, KLINE_RI_K))
    _show_frame(feed, output)


@entry.command(help='批量下载在线 K 线，每个证券写一个文件。')
@click.option('-o', '--output', default='bundle', help='输出目录。')
@click.option('-s', '--symbol', default='600000', help='证券代码，多个代码用中英文逗号分隔。')
@click.option('-a', '--action', default='bars', help=_ACTION_HELP)
@click.option('-m', '--market', default='std', help=_MARKET_HELP)
@click.option('-e', '--extension', default='csv', help='文件扩展名，可用 csv、json、xlsx、xls 或 h5。')
def bundle(symbol, action, market, output, extension):
    from mootdx.quotes import Quotes

    frequency = _INTRADAY.get(action, KLINE_RI_K)
    with closing(Quotes.factory(market=market, multithread=True)) as client:
        for code in symbol.replace('，', ',').strip(',').split(','):
            feed = client.bars(symbol=code, frequency=frequency)
            if output:
                to_file(feed, Path(output) / f'{code}.{extension}')
            click.echo(f'下载完成 {code}')

    click.echo(f'[√] 下载文件到 "{Path(output).resolve()}"')


@entry.command(help='读取通达信本地 vipdoc 行情文件。')
@click.option('-d', '--tdxdir', default='C:/new_tdx', help='包含 vipdoc 的通达信数据目录。')
@click.option('-s', '--symbol', default='600000', help='证券代码。')
@click.option('-a', '--action', default='daily', help='daily 取日线，minute 取 1 分钟线，fzline 取 5 分钟线。')
@click.option('-m', '--market', default='std', help=_MARKET_HELP)
@click.option('-o', '--output', default=None, help=_OUTPUT_HELP)
def reader(symbol, action, market, tdxdir, output):
    from mootdx.reader import Reader

    client = Reader.factory(market=market, tdxdir=tdxdir)
    _show_frame(getattr(client, action)(symbol=symbol), output)


@entry.command(help='测试行情与财务服务器并更新本地配置。', name='bestip')
@click.option('-l', '--limit', default=5, help='每类服务器最多显示几项，0 表示全部。')
@click.option('-v', '--verbose', count=True, help='显示调试日志和测速表。')
def server(limit, verbose):
    from mootdx.server import bestip

    if verbose:
        _enable_verbose()

    bestip(limit=limit, console=True, sync=False)
    config = get_config_path('config.json')
    logger.info(f'[√] 已经将最优服务器IP写入配置文件 {config}')


@entry.command(help='查询、下载或解析历史专业财务文件。')
@click.option('-p', '--parse', default=None, help='解析远程列表中的文件，本地缺失时先下载。')
@click.option('-f', '--fetch', default=None, help='下载指定财务文件，all 表示下载全部。')
@click.option('-a', '--downall', is_flag=True, help='下载全部财务文件。')
@click.option('-o', '--output', default=None, help='仅用于 --parse。' + _OUTPUT_HELP)
@click.option('-d', '--downdir', default='output', help='财务文件的下载和查找目录。')
@click.option('-l', '--listfile', is_flag=True, help='显示远程文件列表。')
@click.option('-v', '--verbose', count=True, help='显示调试日志。')
def affair(parse, fetch, downdir, output, downall, verbose, listfile):
    from mootdx.affair import Affair

    if verbose:
        _enable_verbose()

    if listfile:
        from prettytable import PrettyTable

        table = PrettyTable(['filename', 'filesize', 'hash'])
        table.align = 'l'
        table.padding_width = 0
        for item in Affair.files():
            table.add_row([item['filename'], item['filesize'], item['hash']])
        click.echo(table)
    elif downall or fetch == 'all':
        Affair.fetch(downdir=downdir)
    elif fetch:
        Affair.fetch(downdir=downdir, filename=fetch.removesuffix('.zip') + '.zip')
    elif parse:
        filename = parse.removesuffix('.zip') + '.zip'
        if any(item['filename'] == filename for item in Affair.files()):
            _show_frame(Affair.parse(downdir=downdir, filename=filename), output)
        else:
            logger.error('没找到要解析的文件.')


if __name__ == '__main__':
    entry()
