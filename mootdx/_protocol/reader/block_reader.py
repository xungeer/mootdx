# cython: language_level=3
import struct
from collections import OrderedDict
from pathlib import Path

import pandas as pd

from mootdx._protocol.reader.base_reader import BaseReader

"""
参考这个 http://blog.csdn.net/Metal1/article/details/44352639
"""

BlockReader_TYPE_FLAT = 0
BlockReader_TYPE_GROUP = 1


class _BlockReader(BaseReader):
    """板块文件和自定义板块共用输出格式，仅逐行接口需要构造有序字典。"""

    @staticmethod
    def _columns(result_type):
        if result_type == BlockReader_TYPE_GROUP:
            return ("blockname", "block_type", "stock_count", "code_list")
        return ("blockname", "block_type", "code_index", "code")

    def get_df(self, name, result_type=BlockReader_TYPE_FLAT):
        rows = list(self._rows(name, result_type))
        return pd.DataFrame(rows, columns=self._columns(result_type) if rows else None)

    @classmethod
    def get_data(cls, name, result_type=BlockReader_TYPE_FLAT):
        name_col, type_col, index_col, code_col = cls._columns(result_type)
        result = []
        for fields in cls._rows(name, result_type):
            row = OrderedDict()
            row[name_col], row[type_col], row[index_col], row[code_col] = fields
            result.append(row)
        return result


class BlockReader(_BlockReader):
    """第 384 字节偏移处记录板块数量，随后每块为 13 字节元数据和 400 个代码槽。"""

    @staticmethod
    def _rows(name, result_type):
        data = name if type(name) is bytearray and name else Path(name).read_bytes()
        (num,) = struct.unpack("<H", data[384:386])
        pos = 386
        for _ in range(num):
            block_name = data[pos : pos + 9].decode("gbk", "ignore").rstrip("\x00")
            count, block_type = struct.unpack("<HH", data[pos + 9 : pos + 13])
            pos += 13
            # 短记录仍保留声明的成分数，缺失的代码按空串处理。
            payload = data[pos : pos + 7 * count].ljust(7 * count, b"\x00")
            codes = [code.decode("utf-8", "ignore").rstrip("\x00") for code, in struct.iter_unpack("<7s", payload)]
            if result_type == BlockReader_TYPE_GROUP:
                yield block_name, block_type, count, ",".join(codes)
            elif result_type == BlockReader_TYPE_FLAT:
                for index, code in enumerate(codes):
                    yield block_name, block_type, index, code
            pos += 2800


class CustomerBlockReader(_BlockReader):
    """读取自定义板块目录中的 blocknew.cfg 及其各个 .blk 文件。"""

    @staticmethod
    def _rows(name, result_type):
        if not Path(name).is_dir():
            raise Exception("not a directory")

        block_file = Path("/".join([name, "blocknew.cfg"]))
        if not block_file.exists():
            raise Exception("file not exists")

        data = block_file.read_bytes()
        for pos in range(0, len(data), 120):
            block_name = data[pos : pos + 50].decode("gbk", "ignore").split("\x00", 1)[0]
            block_type = data[pos + 50 : pos + 120].decode("gbk", "ignore").split("\x00", 1)[0]
            path = Path("/".join([name, block_type + ".blk"]))
            if not path.exists():
                raise Exception("file not exists")

            codes = path.read_text().splitlines()
            # 自定义板块每行首字符是市场编号，空行仍占据原始行号。
            if result_type == BlockReader_TYPE_FLAT:
                for index, code in enumerate(codes):
                    if code:
                        yield block_name, block_type, index, code[1:]
            elif result_type == BlockReader_TYPE_GROUP:
                values = [code[1:] for code in codes if code]
                yield block_name, block_type, len(values), ",".join(values)
