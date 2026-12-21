# `mootdx bundle`

按输入顺序下载多个证券的在线 K 线。一次调用共用一个客户端，各证券分别保存。若只需要一个指定文件名的输出，请用 [`quotes`](quotes.md)。

```shell
mootdx bundle --symbol 600000,000001 --action daily --output bundle --extension csv
mootdx bundle -s 600000，000001 -a minute -o minute-data -e csv
mootdx bundle -s 600000,000001 -a fzline -o five-minute-data -e json
```

第一条命令生成 `bundle/600000.csv` 和 `bundle/000001.csv`。第二条和第三条分别将 1 分钟线与 5 分钟线写到不同目录，避免同名文件互相覆盖。

## 参数

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `-o, --output TEXT` | `bundle` | 输出目录。传入 `minute.csv` 也会将它当作目录。 |
| `-s, --symbol TEXT` | `600000` | 用英文或中文逗号分隔证券代码，逗号两侧不要加空格。 |
| `-a, --action TEXT` | `bars` | `bars` 或 `daily` 取日线，`minute` 取 1 分钟线，`fzline` 取 5 分钟线。 |
| `-m, --market TEXT` | `std` | 标准市场用 `std`，扩展市场用 `ext` 并在各代码中包含市场 ID。 |
| `-e, --extension TEXT` | `csv` | 文件扩展名，省略开头的点。详见[输出格式](index.md#export-formats)。 |
| `-h, --help` | — | 显示帮助。 |

## 下载与错误处理

- 每个证券使用与 [`quotes`](quotes.md) 相同的周期和范围。未知操作名回退到日线，默认最多请求 800 条。
- 首次写入时自动创建目录。每个文件的路径是 `<output>/<symbol>.<extension>`。
- 请求或写文件时若抛出异常，命令会关闭连接并停止，已导出的文件保留。
- 扩展名未经校验，未知扩展名也可能显示“下载完成”。批处理时请核对目标文件。
