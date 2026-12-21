# cython: language_level=3
from mootdx._protocol.exceptions import ValidationException
from mootdx._protocol.reader.base_reader import BaseReader
from mootdx.financial._records import read_report


class HistoryFinancialReader(BaseReader):
    """
    读取历史财务文件，沿用协议层的三位编号列名。
    """

    def get_df(self, data_file, **kwargs):
        """
        读取历史财务数据文件，并返回pandas结果 ， 类似gpcw20171231.zip格式，具体字段含义参考

        https://github.com/rainx/tdxpy/issues/133

        :param data_file: 数据文件地址， 数据文件类型可以为 .zip 文件，也可以为解压后的 .dat
        :return: pandas DataFrame格式的历史财务数据
        """

        with open(data_file, "rb") as source:
            data = read_report(source, frame=True, missing_dat=ValidationException)
        if data.empty:
            return None
        data.columns = ["report_date", *(f"col{i:03d}" for i in range(1, len(data.columns)))]
        return data
