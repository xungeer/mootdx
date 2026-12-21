"""在线读取招商银行最近 10 根日 K 线。"""
from contextlib import closing

if __name__ == '__main__':
    from mootdx.quotes import Quotes

    with closing(Quotes.factory(market='std')) as client:
        bars = client.bars(symbol='600036', frequency='day', offset=10)
        print(bars.filter(items=['open', 'high', 'low', 'close', 'volume']))
