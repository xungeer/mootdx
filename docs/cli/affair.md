# `mootdx affair`

查询、下载和解析通达信历史专业财务文件。先用 `--listfile` 查看可用文件名、大小和哈希值，再将下面的 `gpcw20241231.zip` 替换为列表中的目标文件。

```shell
mootdx affair --listfile
mootdx affair --fetch gpcw20241231.zip --downdir output
mootdx affair --parse gpcw20241231.zip --downdir output --output output/gpcw20241231.csv
```

若只要导出解析结果，直接运行第三条即可。解析前会查询远程列表，确认文件名有效后优先使用本地 ZIP，缺失时自动下载。即使本地已有文件，命令行解析仍需联网。

## 参数

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `-l, --listfile` | 关闭 | 显示远程列表的 `filename`、`filesize`、`hash`。 |
| `-f, --fetch TEXT` | 不下载 | 下载单个文件，传入 `all` 则下载全部。 |
| `-a, --downall` | 关闭 | 批量下载远程目录中的文件。 |
| `-p, --parse TEXT` | 不解析 | 解析指定的 ZIP 文件并打印 DataFrame。 |
| `-d, --downdir TEXT` | `output` | 下载和查找财务 ZIP 文件的目录。 |
| `-o, --output TEXT` | 仅打印 | 仅与 `--parse` 搭配时[导出文件](index.md#export-formats)。 |
| `-v, --verbose` | 关闭 | 显示调试日志，重复传入不再增加详细程度。 |
| `-h, --help` | — | 显示帮助。 |

文件名可省略末尾的 `.zip`。旧的 `--files` 已停用，请使用 `--listfile` 或 `-l`。

## 下载策略

单文件 `--fetch` 直接请求指定文件，即使本地已存在同名 ZIP 也会覆盖。批量下载会请求一次清单，跳过本地 MD5 与清单匹配的文件。全量历史文件可能占用大量空间，下面两条命令任选其一。

```shell
mootdx affair --downall --downdir output
mootdx affair --fetch all --downdir output
```

一次执行只处理一种操作。若同时指定多个选项，优先顺序依次为 `--listfile`、批量下载、单文件下载、`--parse`。例如，同时指定 `--fetch` 和 `--parse` 只会下载文件，`--output` 不会生效。不指定任何操作时不会请求文件列表。

需要在程序中处理 DataFrame 时，参见[财务文件接口](../api/affair.md)。
