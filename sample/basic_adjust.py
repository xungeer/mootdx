"""演示两种在线前复权入口。两者使用的因子来源可能不同。"""
from contextlib import closing

if __name__ == '__main__':
    from mootdx.quotes import Quotes

    fields = ['open', 'high', 'low', 'close']
    with closing(Quotes.factory(market='std')) as client:
        server = client.adjusted_bars(symbol='600036', frequency='day', offset=10, adjust='qfq')
        print('服务端前复权')
        print(server.filter(items=fields))

        local = client.bars(symbol='600036', frequency='day', offset=10, adjust='qfq')
        print('客户端前复权（兼容接口，会读写本地缓存）')
        print(local.filter(items=fields))
