# `mootdx reader`

从通达信本地 `vipdoc` 文件读取日线和分钟线。运行时无需连接行情服务器。`--tdxdir` 填写包含 `vipdoc` 的根目录。

```shell
mootdx reader --tdxdir C:/new_tdx --symbol 600000 --action daily
mootdx reader --tdxdir C:/new_tdx --symbol 600000 --action minute --output 600000-minute.csv
mootdx reader -d C:/new_tdx -s 600000 -a fzline
```

使用源码仓库自带的文件时，在仓库根目录运行以下命令。样本仅用于验证文件解析，各周期的数据区间可能不同。

```shell
mootdx reader -d tests/fixtures -s 688001 -a daily
mootdx reader -d tests/fixtures -s 688001 -a minute
mootdx reader -d tests/fixtures -s 688001 -a fzline
```

## 参数

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `-d, --tdxdir TEXT` | `C:/new_tdx` | 已存在的通达信数据根目录。 |
| `-s, --symbol TEXT` | `600000` | 证券代码。扩展市场按本地文件名使用 `市场ID#代码`。 |
| `-a, --action TEXT` | `daily` | 本地读取方法，见下表。 |
| `-m, --market TEXT` | `std` | 只有 `ext` 选择扩展市场，其他值进入标准市场。 |
| `-o, --output TEXT` | 仅打印 | 按后缀[导出文件](index.md#export-formats)，仍打印读取结果。 |
| `-h, --help` | — | 显示帮助。 |

## 标准市场的目录结构

| `--action` | 周期 | 上海市场文件示例 |
| --- | --- | --- |
| `daily` | 日线 | `vipdoc/sh/lday/sh688001.day` |
| `minute` | 1 分钟线 | `vipdoc/sh/minline/sh688001.lc1` |
| `fzline` | 5 分钟线 | `vipdoc/sh/fzline/sh688001.lc5` |

根目录不存在时会报错。标准市场缺少日线文件时会打印空表，缺少分钟线文件时会打印空行且不导出文件。未知的读取方法会触发属性错误。

本地文件的日期时间通常位于 DataFrame 索引中，直接导出 CSV 会丢掉索引。要保留时间或筛选日期范围，请使用 [Reader 接口](../api/reader.md) 处理后导出。
