import tempfile
from pathlib import Path

import pandas as pd
from mootdx._protocol.hq import TdxHq_API

from ..logger import logger
from ._records import parse_manifest, read_report
from .base import BaseFinancial
from .columns import columns


class FinancialReader(object):
    @staticmethod
    def to_data(filename, **kwargs):
        """
        读取历史财务数据文件，并返回pandas结果 ， 类似 `gpcw20171231.zip` 格式，具体字段含义参考

        https://github.com/rainx/pytdx/issues/133

        :param filename: 数据文件地址， 数据文件类型可以为 .zip 文件，也可以为解压后的 .dat, 由扩展名识别格式
        :return: pandas DataFrame 格式的历史财务数据
        """

        with open(filename, 'rb') as fp:
            if not fp.name.endswith(('.dat', '.zip')):
                raise TypeError('expected a .dat or .zip file')
            return _label_frame(read_report(fp, frame=True), **kwargs)


class FinancialList(BaseFinancial):
    def content(self, report_hook=None, downdir=None, proxies=None, chunk_size=1024 * 50, *args, **kwargs):
        """
        解析财务文件

        :param report_hook: 钩子回调函数
        :param downdir: 要解析的文件夹
        :param proxies:
        :param chunk_size:
        :param args:
        :param kwargs:
        :return:
        """

        api = TdxHq_API(**kwargs)
        api.need_setup = False

        with api.connect(*self.bestip):
            content = api.get_report_file_by_size('tdxfin/gpcw.txt')
            download_file = open(downdir, 'wb') if downdir else tempfile.NamedTemporaryFile()
            download_file.write(content)
            download_file.seek(0)

            return download_file

    def parse(self, download_file, *args, **kwargs):
        """
        解析财务文件

        :param download_file:
        :param args:
        :param kwargs:
        :return:
        """

        with download_file:
            content = download_file.read()
        return parse_manifest(content) if content else None


class Financial(BaseFinancial):
    def content(self, report_hook=None, downdir=None, proxies=None, chunk_size=51200, *args, **kwargs):
        """
        解析财务文件

        :param report_hook: 钩子回调函数
        :param downdir: 要解析的文件夹
        :param proxies: 代理配置
        :param chunk_size:
        :param args:
        :param kwargs:
        :return:
        """

        filename = kwargs.get('filename')
        downfile = str(Path(downdir) / filename)
        filesize = kwargs.get('filesize') or 0

        logger.debug(f'{filename}: start download...')

        if not filename:
            raise Exception('Param filename is not set')

        api = TdxHq_API()
        api.need_setup = False

        with api.connect(*self.bestip):
            content = api.get_report_file_by_size(f'tdxfin/{filename}', filesize=filesize, reporthook=report_hook)
            download_file = open(downfile, 'wb')
            download_file.write(content)
            download_file.seek(0)

            del content

            logger.debug(f'{filename}: done')

            return download_file

    def parse(self, download_file, *args, **kwargs):
        """
        解析财务文件

        :param download_file: 要解析的文件
        :param args:
        :param kwargs:
        :return:
        """

        if not download_file.name.endswith(('.dat', '.zip')):
            return None

        results = read_report(download_file)
        download_file.close()
        return results

    @staticmethod
    def to_df(data, header='zh'):
        """
        转换数据为 pandas DataFrame 格式

        :param data: 要转换的数据
        :param header: 是否中文表头
        :return: DataFrame
        """

        if len(data) == 0 or len(data[0]) == 0:
            return pd.DataFrame(data=None)

        names = ['code', 'report_date', *(f'col{i}' for i in range(1, len(data[0]) - 1))]
        frame = pd.DataFrame(data, columns=names)
        frame.set_index('code', inplace=True)
        return _label_frame(frame, header)


def _label_frame(frame, header='zh'):
    if len(frame):
        labels = list(columns) if header == 'zh' else ['report_date']
        labels.extend(f'col{i}' for i in range(len(labels), len(frame.columns)))
        frame.columns = labels
        logger.debug(frame.shape)
    return frame
