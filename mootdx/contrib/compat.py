from mootdx._protocol.base_socket_client import BaseSocketClient
from mootdx._protocol.base_socket_client import CONNECT_TIMEOUT
from mootdx._protocol.constants import SECURITY_EXCHANGE
from mootdx._protocol.helper import get_security_type
from mootdx._protocol.reader import TdxDailyBarReader

from mootdx.logger import logger


class MooTdxDailyBarReader(TdxDailyBarReader):
    """本地兼容分类保留独立的科创板类型和额外的沪市债券前缀。"""

    SECURITY_TYPE = TdxDailyBarReader.SECURITY_TYPE.copy()
    SECURITY_TYPE.insert(2, 'SH_STAR_STOCK')
    SECURITY_COEFFICIENT = {
        key: [0.01, 0.01] if key == 'SH_STAR_STOCK' else TdxDailyBarReader.SECURITY_COEFFICIENT[key].copy()
        for key in SECURITY_TYPE
    }

    def get_security_type(self, fname):
        exchange = str(fname[-12:-10]).lower()
        code_head = fname[-10:-8]

        if exchange == 'sh':
            if code_head == '68':
                return 'SH_STAR_STOCK'
            if code_head in ('02', '15', '16', '17', '18', '19'):
                return 'SH_BOND'

        try:
            return get_security_type(exchange, code_head)
        except NotImplementedError:
            if exchange in SECURITY_EXCHANGE:
                return f'{exchange.upper()}_OTHER'
            logger.error('Unknown security exchange !\n')
            raise


class MooBaseSocketClient(BaseSocketClient):
    def __init__(self):
        super().__init__()
        self.client = None

    def connect(self, ip='101.227.73.20', port=7709, time_out=CONNECT_TIMEOUT, bindport=None, bindip='0.0.0.0'):
        """

        :param ip:  服务器ip 地址
        :param port:  服务器端口
        :param time_out: 连接超时时间
        :param bindport: 绑定的本地端口
        :param bindip: 绑定的本地ip
        :return: 是否连接成功 True/False
        """

        return super().connect(
            ip=ip, port=port, time_out=time_out,
            bind_port=bindport, bind_ip=bindip,
        )

    def disconnect(self):
        return super().disconnect()

    def setup(self):
        pass
