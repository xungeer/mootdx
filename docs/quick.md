# 快速上手

完成[安装](setup.md)后，可以直接请求标准市场日线。下面的示例需要能够访问通达信
行情服务器。

## 获取最近 10 条日线

```python
from mootdx.quotes import Quotes

client = Quotes.factory(market="std")
try:
    data = client.bars(
        symbol="600036",
        frequency="day",
        start=0,
        offset=10,
    )
    if data.empty:
        print("该证券在当前主站没有可用记录")
    else:
        print(data[["close", "volume", "amount"]].tail())
finally:
    client.close()
```

`bars()` 返回 `pandas.DataFrame`。实际返回数量和时间范围取决于证券、周期及所连接
服务器的历史留存；连接或请求失败时的统一处理方式见
[API 使用约定](api/conventions.md)。

成功时打印最后五条记录，索引为交易所本地时间。收盘价取原始价，量额沿用协议单位。
`offset=10` 是期望上限。捕获 `mootdx.exceptions.MootdxDataException` 时请检查连接和请求参数，避免把失败当成停牌。

## 不联网读取本地样本

从源码仓库根目录运行，wheel 用户需将目录改为自己的通达信数据根目录。原始日线无需创建行情客户端。

```python
from mootdx.reader import Reader

reader = Reader.factory(market="std", tdxdir="tests/fixtures")
daily = reader.daily("688001")
print(daily.tail(3))
```

仓库样本会显示最后三行及日期索引。读取自己的文件时，若日线表为空，请先核对 `vipdoc/sh/lday/` 下的文件名。已有日线和权息时，可以继续运行[离线复权示例](api/adjustment.md)。

## 下一步

- 获取前复权、后复权或定点复权 K 线：[标准行情 API](api/quote1.md)
- 获取期货、港股等扩展行情：[扩展行情 API](api/quote2.md)
- 读取通达信本地文件：[本地数据 API](api/reader.md)
- 下载并解析专业财务文件：[财务数据 API](api/affair.md)
- 使用命令行完成同类任务：[命令行工具](cli/index.md)
