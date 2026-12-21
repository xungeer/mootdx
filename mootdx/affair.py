import asyncio
from functools import partial
from pathlib import Path

from mootdx.financial import financial
from mootdx.logger import logger
from mootdx.utils import TqdmUpTo, _file_md5


def download(downdir, filename):
    """
    带进度条下载函数
    :param downdir:
    :param filename:
    :return:
    """

    with TqdmUpTo(unit='B', unit_scale=True, miniters=1, ascii=True) as t:
        financial.Financial().fetch_only(report_hook=t.update_to, filename=filename, downdir=downdir)

    return True


async def fetch_file(downdir, file_obj):
    """
    下载文件

    :param downdir:
    :param file_obj: 文件对象
    :return:
    """

    filepath = Path(downdir) / file_obj['filename']

    # 判断文件是否存在, 验证文件名和哈希值
    if filepath.exists() and file_obj['hash'] == _file_md5(filepath):
        logger.warning(f'文件已经存在: {filepath}')
        return None

    return await asyncio.get_event_loop().run_in_executor(
        None,
        partial(financial.Financial().fetch_only, report_hook=None, filename=file_obj['filename'], downdir=downdir),
    )


class Affair(object):
    @staticmethod
    def parse(downdir='.', filename=None, **kwargs):
        """
        按目录解析文件

        :param downdir:
        :param filename:
        :return:
        """

        if not filename:
            logger.critical('文件名不能为空!')
            return None

        filepath = Path(downdir) / filename
        if not filepath.exists():
            Affair.fetch(downdir, filename)
            if not filepath.exists():
                logger.warning(f'文件不存在：{filename}')
                return None
        return financial.FinancialReader.to_data(filepath, **kwargs)

    @staticmethod
    def files():
        """
        财务文件列表

        :return:
        """

        return financial.FinancialList().fetch_and_parse()

    @staticmethod
    def fetch(downdir: str = None, filename: str = None):  # noqa
        """
        财务数据下载

        :param downdir: 下载目录
        :param filename: 文件名
        :return:
        """

        downdir = downdir or '.'  # noqa

        if not Path(downdir).is_dir():
            logger.warning('下载目录不存在, 进行创建.')
            Path(downdir).mkdir(parents=True)

        if filename:
            logger.debug(f'下载文件 {filename}.')

            return download(downdir, filename)

        event = asyncio.get_event_loop()
        tasks = [event.create_task(fetch_file(downdir, item)) for item in Affair.files()]
        event.run_until_complete(asyncio.wait(tasks))
