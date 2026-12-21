# 历史财务文件 `Affair`

按报告期查询多家公司的专业财务数据，用 `Affair` 读取通达信的 `gpcw*.zip` 文件。
只需一只或一批证券的最新财务摘要时，用[行情接口 `finance()` 和 `finances()`](quote1.md#finance)。
两类数据的字段和单位各有约定，详见[财务字段对照](fields.md)。

## 读取一个报告期

```python
from mootdx.affair import Affair

data = Affair.parse(downdir='output', filename='gpcw20231231.zip')
if data is not None:
    print(data.head())
```

本地已有文件时，`parse()` 直接读取，不访问主站，也不核对远程清单。
本地缺少文件时，它会尝试下载指定文件，再读取下载结果。需要更新已有文件时，请用
[`fetch()`](#download-files)。

- 文件名要带扩展名，支持根目录中含有 `.dat` 文件的 `.zip` 和已解压的 `.dat`。
- 省略文件名或下载后仍找不到文件时，返回 `None`。连接或解析过程中抛出的异常会传给调用方。
- 有记录时，返回以证券代码 `code` 为索引的 pandas DataFrame。第一列 `report_date` 是整数报告期，
  例如 `20231231`。其余列默认使用中文字段名。空报告返回空表。

需要按字段编号取值时，传入 `header='raw'`。编号从 `col1` 开始，保留文件中的字段顺序。
旧文件字段数少于中文字段表时，默认表头会触发 `ValueError`，可改用编号读取。

```python
raw = Affair.parse(downdir='output', filename='gpcw20231231.zip', header='raw')
if raw is not None and not raw.empty:
    print(raw[['report_date', 'col1', 'col2']].head())
```

## 查询文件清单

```python
files = Affair.files()
for item in files or []:
    print(item['filename'], item['hash'], item['filesize'])
```

`files()` 从主站获取当前可下载的报告期。清单是字典列表，空响应返回 `None`。

| 字段 | 含义 |
| --- | --- |
| `filename` | 文件名，例如 `gpcw20231231.zip` |
| `hash` | 服务端提供的 MD5 值 |
| `filesize` | 文件大小，单位为字节 |

## 下载与更新 {#download-files}

指定文件名时，`fetch()` 会下载并覆盖同名文件。目标目录不存在时自动创建，下载成功后返回 `True`。

```python
ok = Affair.fetch(downdir='output', filename='gpcw20231231.zip')
```

省略文件名时，`fetch()` 会先查询清单，分块计算本地文件的 MD5，只下载缺失或校验值不同的文件。
全量同步可能占用较多磁盘空间。调用结束后返回 `None`，确认结果时请检查目标目录和文件校验值。

```python
Affair.fetch(downdir='output')
```

## 保存解析结果

```python
if data is not None:
    data.to_csv('gpcw20231231.csv')
```

安装了 pandas 支持的 Excel 写入引擎时，也可以使用 `data.to_excel('gpcw20231231.xlsx')`。
命令行用法参见[财务文件命令](../cli/affair.md)。
