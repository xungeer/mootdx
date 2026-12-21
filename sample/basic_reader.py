"""从源码仓库自带的通达信文件离线读取日线和分钟线。"""
from pathlib import Path

if __name__ == '__main__':
    from mootdx.reader import Reader

    # 使用自己的数据时，改为包含 vipdoc 的通达信根目录。
    tdxdir = Path(__file__).resolve().parents[1] / 'tests' / 'fixtures'
    reader = Reader.factory(market='std', tdxdir=tdxdir)
    print(reader.daily(symbol='688001').tail())
    print(reader.minute(symbol='688001').tail())
    print(reader.fzline(symbol='688001').tail())
