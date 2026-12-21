# 命令行工具

安装 Mootdx 后，可用 `mootdx` 或 `python -m mootdx` 调用相同的命令。用 `-V` 或 `--version` 查看版本，在命令后加 `-h` 或 `--help` 查看参数和默认值。

```shell
mootdx --version
python -m mootdx --help
mootdx quotes --help
```

## 选择命令

| 命令 | 用途 | 运行前注意 |
| --- | --- | --- |
| [`reader`](reader.md) | 离线读取本地日线、1 分钟线或 5 分钟线 | `--tdxdir` 指向包含 `vipdoc` 的目录。 |
| [`quotes`](quotes.md) | 查询单个证券的在线 K 线 | `--output` 指定文件，默认只打印结果。 |
| [`bundle`](bundle.md) | 批量下载在线 K 线 | `--output` 指定目录，每个代码写一个文件。 |
| [`affair`](affair.md) | 查询、下载和解析历史专业财务文件 | `--downdir` 保存 ZIP，`--output` 仅导出解析结果。 |
| [`bestip`](bestip.md) | 测试行情和财务服务器 | 每次测速都会更新 `~/.mootdx/config.json`。 |

首次使用可从源码仓库根目录运行离线示例，核对本地读取和导出是否正常。

```shell
mootdx reader --tdxdir tests/fixtures --symbol 688001 --action daily --output example.csv
```

在线行情和财务命令需要访问通达信服务器。配置缺失或 JSON 损坏时，客户端会先测速并重写 `~/.mootdx/config.json`。有关握手、重试和超时的配置见 [Python 连接说明](../api/connection.md)。

## 输出格式 {#export-formats}

`quotes`、`reader` 和 `affair --parse` 按输出文件的后缀选择格式。`bundle` 使用 `--extension`，省略开头的点。

| 后缀 | 格式 | 额外要求 |
| --- | --- | --- |
| `.csv` | UTF-8 CSV | 无 |
| `.json` | JSON 记录数组 | 无 |
| `.xlsx` | Excel 工作簿 | 安装兼容的写入引擎，例如 `openpyxl`。 |
| `.xls` | 旧版 Excel 分支 | 当前依赖未提供对应引擎，现代 pandas 通常无法写入。 |
| `.h5` | HDF5 | 需要 PyTables。 |

写入时自动创建父目录。同名 CSV、JSON 和 Excel 文件会被覆盖，HDF5 中的 `df` 会被替换。请使用表中的小写后缀。其他后缀可能只创建目录，脚本应同时检查退出状态和目标文件。

CSV、Excel 和 JSON 记录数组仅保存表中的列。若日期或代码只在索引中，请通过 [Python API](../api/index.md) 调用 `reset_index()` 后再导出。
