# 离线行情 `Reader`

`Reader` 从通达信客户端的数据目录读取原始二进制文件。原始行情读取无需连接行情主站。标准市场日线需要复权时，先了解[复权方式与数据来源](adjustment.md)。

## 从样本开始

在仓库根目录可直接运行以下示例。使用自己的数据时，将 `tdxdir` 改为包含 `vipdoc` 的目录，例如 `C:/new_tdx`。传入不存在的目录会在创建读取器时抛出异常。

```python
from mootdx.reader import Reader

tdxdir = 'tests/fixtures'
reader = Reader.factory(market='std', tdxdir=tdxdir)
daily = reader.daily(symbol='688001')
one_minute = reader.minute(symbol='688001')
five_minutes = reader.fzline(symbol='688001')
print(daily.tail())
print(one_minute.tail())
print(five_minutes.tail())
```

样本用于核对文件解析，各周期覆盖的日期可能不同。读取器只在 `market='ext'` 时选择扩展市场，其他值均选择标准市场。通达信“数据导出”生成的文本文件请用[辅助工具](extras.md)转换。

## 标准市场行情

标准代码可以带 `sh`、`sz` 或 `bj` 前缀。未带前缀时会按代码推断市场。下表中的路径相对于 `tdxdir`，以上海市场为例。

| 方法 | 文件查找顺序 | 文件缺失时 |
| --- | --- | --- |
| `daily('688001')` | `vipdoc/sh/lday/sh688001.day` | 空 DataFrame |
| `minute('688001')` | `vipdoc/sh/minline/sh688001.lc1`，再查 `.1` | `None` |
| `minute('688001', suffix=5)` 或 `fzline('688001')` | `vipdoc/sh/fzline/sh688001.lc5`，再查 `.5` | `None` |

`suffix` 取整数 `5` 或字符串 `'5'` 时读取五分钟线，其他值读取一分钟线。读取器采用第一个存在的文件。若该文件损坏，不会改读下一种格式。

### 价格、量额和日期

读到行情后返回 `pandas.DataFrame`，索引名为 `date`。行按原文件顺序排列，重复时间不会去重。六列依次为 `open`、`high`、`low`、`close`、`amount`、`volume`。导出时要保留日期，可以先用 `daily.reset_index()` 将索引转成列。

- 日线按证券类型分别换算四个价格和成交量。沪深京 A 股的价格和成交量都乘以 0.01。沪深基金和债券的价格乘以 0.001，沪市成交量保留原值，深市成交量乘以 0.01。
- 分钟线 `.lc1` 和 `.lc5` 直接使用文件中的浮点价格，旧版 `.1` 和 `.5` 将整数价格除以 100。分钟线成交量保留文件中的整数值。对比日线与分钟线时，请先统一成交量单位。
- 日线和分钟线均直接读取文件中的成交额 `amount`，不根据价格和成交量反推。

### 空文件和损坏记录

日线、分钟线每条记录 32 字节。文件末尾只写入了部分记录时，读取器会抛出 `struct.error`。零字节日线文件返回带列名的空表，零字节分钟线文件会抛出 `AttributeError`。标准日线中无法解析的日期显示为 `NaT`，分钟线中的非法日期或时间可能引发日期解析异常。

## 板块文件 {#block-files}

`block()` 在 `T0002/hq_cache` 下读取板块或配置文件，缺少文件时返回 `None`。

```python
concepts = reader.block(symbol='block_gn.dat')
grouped = reader.block(symbol='block_gn.dat', group=True)
print(concepts.head())
print(grouped[['blockname', 'stock_count']].head())
```

`block_gn.dat`、`block_fg.dat` 和 `block_zs.dat` 默认每个成分一行，列为 `blockname`、`block_type`、`code_index`、`code`。其中 `code_index` 从 0 开始。传入 `group=True` 后每个板块一行，后两列变为 `stock_count` 和用逗号连接代码的 `code_list`。

`hkblock.dat`、`tdxhy.cfg` 和 `tdxzs.cfg` 等配置文件按文本字段返回 DataFrame。`incon.dat` 位于 `T0002` 目录，返回字典。

### 自定义板块

`block_new()` 传入非空代码列表时会写入 `T0002/blocknew`。目录必须已存在，重复创建同名板块会报错。下面用临时目录演示，避免改动客户端数据。

```python
from pathlib import Path
from tempfile import TemporaryDirectory

with TemporaryDirectory() as root:
    Path(root, 'T0002', 'blocknew').mkdir(parents=True)
    custom = Reader.factory(tdxdir=root)
    custom.block_new(name='自选示例', symbol=['600036', '000001'])
    codes = custom.block_new(name='自选示例')
    blocks = custom.block_new(group=True)
    print(sorted(codes))
    print(blocks)
```

查询已有板块时，指定名称返回去重后的代码列表，未匹配到名称返回 `None`。不指定名称时返回所有板块的 DataFrame。

## 扩展市场文件

扩展市场文件位于 `vipdoc/ds/` 下，使用 `市场 ID#品种代码` 查找。例如 `4#CF7D0LAO` 对应 `vipdoc/ds/lday/4#CF7D0LAO.day`。

```python
ext = Reader.factory(market='ext', tdxdir=tdxdir)
ext_daily = ext.daily(symbol='4#CF7D0LAO')
print(ext_daily.tail())
```

扩展日线另有 `jiesuan` 和 `hk_stock_amount` 两列。`amount` 和 `hk_stock_amount` 用整数和浮点数两种格式读取同一段字节，使用时应按品种选择，不能相加。

`ext.daily()` 和 `ext.minute()` 找不到文件时返回 `None`。`ext.minute()` 不接受 `suffix` 参数，依次查找 `minline` 下的 `.lc1` 和 `.1`。`ext.fzline()` 只查找 `fzline` 下的 `.lc5`，指定代码但缺少文件时会抛出 `TdxFileNotFoundException`。这两个兼容入口仍使用扩展日线布局解码文件，使用前需核对文件格式和时间粒度。
