# cython: language_level=3
import tempfile

import pandas as pd

from mootdx.financial._records import parse_manifest, read_report

from ..exceptions import ValidationException
from .base_crawler import BaseCrawler


class HistoryFinancialListCrawler(BaseCrawler):
    """
    获取历史财务数据的接口，参考上面issue里面 @datochan 的方案和代码
        https://github.com/rainx/tdxpy/issues/133
    """

    mode = "content"

    def get_url(self, *args, **kwargs):
        """

        :param args:
        :param kwargs:
        :return:
        """
        return "https://gitee.com/yutiansut/QADATA/raw/master/financial/content.txt"

    def get_content(self, reporthook=None, path_to_download=None, proxies=None, chunksize=1024 * 50, *args, **kwargs):
        """

        :param reporthook:
        :param path_to_download:
        :param proxies:
        :param chunksize:
        :param args:
        :param kwargs:
        :return:
        """
        from mootdx._protocol.hq import TdxHq_API

        api = TdxHq_API()
        api.need_setup = False

        # calc.tdx.com.cn, calc2.tdx.com.cn
        with api.connect(ip="120.76.152.87"):
            content = api.get_report_file_by_size("tdxfin/gpcw.txt")
            download_file = (
                not path_to_download and tempfile.NamedTemporaryFile(delete=True) or open(path_to_download, "wb")
            )
            download_file.write(content)
            download_file.seek(0)

            return download_file

    def parse(self, download_file, *args, **kwargs):
        """

        :param download_file:
        :param args:
        :param kwargs:
        :return:
        """
        return parse_manifest(download_file.read())


class HistoryFinancialCrawler(BaseCrawler):
    mode = "content"

    def get_url(self, *args, **kwargs):
        """

        :param args:
        :param kwargs:
        :return:
        """
        if "filename" not in kwargs:
            raise ValidationException("Param filename is not set")

        filename = kwargs["filename"]

        return f"http://data.yutiansut.com/{filename}"  # noqa

    def get_content(self, reporthook=None, path_to_download=None, proxies=None, chunksize=1024 * 50, *args, **kwargs):
        """

        :param reporthook:
        :param path_to_download:
        :param proxies:
        :param chunksize:
        :param args:
        :param kwargs:
        :return:
        """
        from mootdx._protocol.hq import TdxHq_API

        if "filename" not in kwargs:
            raise ValidationException("Param filename is not set")

        filename = kwargs["filename"]
        file_size = kwargs.get("filesize", 0)

        api = TdxHq_API()
        api.need_setup = False

        with api.connect(ip="120.76.152.87"):
            # calc.tdx.com.cn, calc2.tdx.com.cn
            content = api.get_report_file_by_size(f"tdxfin/{filename}", filesize=file_size, reporthook=reporthook)
            download_file = (
                path_to_download and open(path_to_download, "wb") or tempfile.NamedTemporaryFile(delete=True)
            )
            download_file.write(content)
            download_file.seek(0)

            return download_file

    def parse(self, download_file, *args, **kwargs):
        """

        :param download_file:
        :param args:
        :param kwargs:
        :return:
        """
        return read_report(download_file, missing_dat=ValidationException)

    @staticmethod
    def to_df(data):
        if not data:
            return None

        col = ["code", "report_date"]
        col += [f"col{str(i).zfill(3)}" for i in range(1, len(data[0]) - 1)]

        df = pd.DataFrame(data=data, columns=col)
        df.set_index("code", inplace=True)

        return df
