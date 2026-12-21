# `mootdx quotes`

查询单个证券的在线 K 线，默认打印 `600000` 的日线。指定输出文件后，命令仍会打印结果。要批量下载多个证券，请使用 [`bundle`](bundle.md)。

```shell
mootdx quotes
mootdx quotes --symbol 600000 --action minute --output 600000-1m.csv
python -m mootdx quotes -s 000001 -a fzline -o 000001-5m.json
```

## 参数

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `-o, --output TEXT` | 仅打印 | 按文件后缀导出，详见[输出格式](index.md#export-formats)。 |
| `-s, --symbol TEXT` | `600000` | 证券代码。扩展市场同时填写市场 ID，例如 `'47#IFL0'`。 |
| `-a, --action TEXT` | `bars` | K 线周期，见下表。 |
| `-m, --market TEXT` | `std` | 标准市场使用 `std`，扩展市场使用 `ext`。 |
| `-h, --help` | — | 显示帮助。 |

## K 线周期

`quotes` 和 `bundle` 共用下表。参数区分大小写。为保持兼容，遇到未知值仍会查询日线。

| `--action` | 传给 `bars()` 的 `frequency` | 周期 |
| --- | --- | --- |
| `bars`、`daily` 或省略 | `9` | 日线 |
| `minute` | `8` | 1 分钟线 |
| `fzline` | `0` | 5 分钟线 |

旧版 `quotes` 会将 `minute` 和 `fzline` 也按日线查询。升级前若用这两个参数导出过数据，请检查历史文件的时间间隔，必要时重新下载，避免混合不同周期。

## 数据范围

默认从最新位置向前请求最多 800 条。标准市场一次最多请求 800 条，扩展市场按每页最多 700 条分批请求，满页后若还需下一页，保留 0.3 秒的等待。实际条数取决于服务器返回的数据。

要指定 `start`、`offset`、其他周期或复权方式，参见[标准市场](../api/quote1.md)和[扩展市场](../api/quote2.md) Python 接口。
