# Mootdx 示例

在已安装 Mootdx 的环境中，从源码仓库根目录运行示例。可先用仓库自带的通达信文件验证日线和分钟线读取。

```shell
python sample/basic_reader.py
```

| 脚本 | 用途 | 运行影响 |
| --- | --- | --- |
| [basic_reader.py](basic_reader.py) | 读取 `tests/fixtures` 下的日线、1 分钟线和 5 分钟线 | 离线，样本仅用于验证读取。 |
| [lru_cache.py](lru_cache.py) | 对同一函数连续调用两次，比较缓存前后的用时 | 离线，仅使用内存。 |
| [basic_quotes.py](basic_quotes.py) | 读取最近 10 根日线 | 连接标准市场。 |
| [basic_adjust.py](basic_adjust.py) | 分别调用 `adjusted_bars` 和 `bars(adjust='qfq')` | 联网，两种复权来源可能不同，客户端兼容入口会读写缓存。 |
| [basic_affairs.py](basic_affairs.py) | 查询财务文件目录并展示前 5 条 | 联网，仅查询列表。 |
| [verify_server.py](verify_server.py) | 测试并选择行情、财务服务器 | 联网，更新 `~/.mootdx/config.json`。 |
| [parse_affairs_all.py](parse_affairs_all.py) | 批量下载历史财务文件，逐个解析并拼接 | 联网，写入当前目录的 `tmp/` 和 `all.csv`。 |

在线示例遇到配置缺失或 JSON 损坏时会先测速并初始化配置。只需单个财务文件时，优先使用 `mootdx affair --parse 文件名.zip`。批量拼接脚本会追加目录内所有 CSV 的内容，包括每份表头，重复执行会追加重复记录。请在独立空目录中用脚本的绝对路径运行。

## 历史资料

[fq.py](fq.py) 保留早期 QUANTAXIS 研究代码，使用独立的 QUANTAXIS 和 pytdx 环境。调用其数据函数可能连接历史服务器。[fuquan.py](fuquan.py) 是复权字段与公式笔记。使用当前 Mootdx 的复权接口请看 [basic_adjust.py](basic_adjust.py)。
