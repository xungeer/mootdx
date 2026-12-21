# 选择复权方式

先确定价格要以哪一天为基准，再选择数据来源。前复权把较早的价格换算到较新的股本口径，后复权沿相反方向换算。三种方式都保留原始成交量和成交额。用于研究时请同时保存未复权行情、权息或因子快照、采集时间和计算口径。

| 需求 | 入口 | 数据来源和请求 |
| --- | --- | --- |
| 通达信客户端式展示、自定义周期或指定价格锚点 | [服务端复权](quote1.md#server-adjusted-bars) `client.adjusted_bars(...)` | 通达信专用连接，服务端计算。默认前复权 |
| 沿用新浪因子，处理普通行情或本地文件 | [客户端复权](quote1.md#client-adjusted-bars) `client.bars(..., adjust='qfq')` 或 `reader.daily(..., adjust='qfq')` | 普通股票只在因子缓存未命中时访问新浪。部分基金另需通达信权息 |
| 已有原始日线和权息，需要复算、检查公式或限定事件范围 | `local_adjusted_bars(bars, xdxr, 'qfq')` | v0.14.0 新增。只使用传入的两张表，不连接服务，不读写缓存 |

普通 `bars()` 和 `daily()` 默认不复权。复权后的价格不适合直接作为原始行情入库。
`anchor_date` 可以约束价格口径或事件范围，不能证明对应数据在历史当天已经公布。做历史时点回测还要按当时可见的公告与修订版本筛选事件。

## 用同一组数据核对前后复权

以下示例可在安装 v0.14.0 或更高版本后离线运行。假定一只股票每 10 股派 2 元、送 3 股、配 2 股，配股价为每股 6 元。停牌期间发生除权，原始日线只包含停牌前和复牌后的两条记录。

```python
import pandas as pd
from mootdx.adjustment import adjustment_factors, local_adjusted_bars

dates = pd.to_datetime(["2024-01-02 15:00", "2024-01-05 15:00"])
bars = pd.DataFrame({k: [14.0, 10.0] for k in ("open", "high", "low", "close")}, index=dates)
bars["volume"] = [120, 180]
events = pd.DataFrame([dict(
    date="2024-01-03", category=1, fenhong=2.0, songzhuangu=3.0, peigu=2.0, peigujia=6.0,
)])

print(adjustment_factors(events))
front = local_adjusted_bars(bars, events, "qfq")
back = local_adjusted_bars(bars, events, "hfq")
assert front.close.round(6).tolist() == [10.0, 10.0]
assert back.close.round(6).tolist() == [14.0, 14.0]
assert front.index.equals(bars.index) and back.volume.equals(bars.volume)
```

一次事件将原价 `P` 换算为 `(10 × P − fenhong + peigu × peigujia) / (10 + songzhuangu + peigu)`。
代入上例得到 `(140 − 2 + 12) / 15 = 10` 元。后复权采用逆运算，把复牌日的 10 元还原为 14 元。各事件顺序复合，最后得到 `价格 = 原价 × scale + offset`，计算中不逐次舍入。

### 如何准备输入

- 每次传一只股票。日线需要 `open`、`high`、`low`、`close`，每天最多一行。保留来源元数据时会检查是否已复权、是否为单日周期。导入 CSV 后请自行确认价格口径。
- 权息表可以直接使用 `client.xdxr(symbol)` 的结果。仅使用 `category=1` 的记录，现金、送转股和配股数量按每 10 股计，配股价按元/股计。无配股时相关两项填零。参数缺失、负数或非有限值会报错。此算法不做基金份额折算。
- 两表都可以提供日期索引 `DatetimeIndex`、`date`、`datetime` 或 `year/month/day` 列。带时区的时间先转换到上海时间。按生效日期匹配，不插入停牌日期，不改变行情行序。
- 已确认没有权息时传空 DataFrame，价格保持原值。请求失败或权息历史不全时先补齐数据。函数不会代取，也无法仅从两张表判断历史是否完整。

### 日期和系数

`adjustment_factors(xdxr, *, start_date=None, anchor_date=None)` 返回以事件日期为索引的表。
同一天多条事件按输入顺序复合。日期上下界均包含当天，省略时对应一侧不限。

| 方向 | 返回列 | 交易日使用哪一行 |
| --- | --- | --- |
| 前复权 | `qfq_scale`、`qfq_offset` | 严格晚于交易日的首个事件 |
| 后复权 | `hfq_scale`、`hfq_offset` | 不晚于交易日的最后一个事件 |

没有匹配事件时沿用原价。`local_adjusted_bars(bars, xdxr, adjust='qfq', *, start_date=None, anchor_date=None)` 默认限定在首末交易日之间。显式传入日期只筛选事件，日线仍全部保留。分段处理时应使用同一组事件和相同的显式边界，否则锚点可能不同。结果在 `attrs['mootdx']` 中记录 `adjustment_basis='local_xdxr'`、日期边界和 `point_in_time=False`。

## 新浪因子和缓存

普通股票的 `qfq` 使用原价除以新浪前复权因子，`hfq` 使用原价乘以后复权因子。返回的 `factor` 列是该方向的原始数值。按上海交易日取当天或此前最近一次生效的因子。日线收盘时间 15:00 与当天零点生效的因子能够匹配，盘中各行共用当天因子。保留索引、重复时间和原始量额。

- 缓存文件示例为 `~/.mootdx/caches/factor/sh600036_qfq.plk` 与 `sh600036_hfq.plk`，有效期 24 小时。旧的 `sh600036.plk` 无法确认方向，保留原文件，升级后首次使用各方向分别请求一次。
- 普通股票不再预热权息缓存。沿用原有基金代码范围，`15`、`16`、`50`、`51` 开头的代码还会使用 `~/.mootdx/xdxr/` 下 24 小时缓存的权息数据。先累乘行情首末日期范围内 `category=11` 的份额折算比例，再应用新浪因子。跨折算日的分段数据应先合并原始行情再统一调整。其他基金代码没有这一步。
- 空行情直接返回。缺少因子、因子未覆盖行情日期或数据无效时抛出异常。连接失败不会将空因子写入缓存，也不会改用反方向因子。仅使用可信的本地缓存目录。

### 基金分红与份额折算

部分基金的新浪记录除日期和乘数外还有 `s` 和 `u`。对于已核实的 `f=1`、`s=1` 记录，前复权扣除 `u` 指定的后续现金分红，后复权加回截至当日的累计现金分红。`factor` 列仍为原始乘数 1，不能单凭这一列复原基金价格。与价格乘数混用、份额系数非 1 或字段残缺时会抛出 `ValueError`。如需查询未支持的组合，可直接取通达信服务端复权结果。

以 [510300 分红公告](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-01-12/510300_20260112_VTCZ.pdf) 为例，2026 年 1 月 19 日每 10 份派 1.23 元。1 月 16 日收盘 4.859 元，在这次分红后的前复权价为 4.736 元。同期[前复权](https://finance.sina.com.cn/realstock/company/sh510300/qfq.js)与[后复权](https://finance.sina.com.cn/realstock/company/sh510300/hfq.js)的现金项不同，不能跨方向复用。

## 为什么结果可能有差别

以 600036 在 2026 年 7 月 10 日每 10 股派 10.03 元的权息样本为例，前一交易日收盘 37.55 元，扣除 1.003 元得到 36.547 元。主站服务端前复权显示 36.55 元。当天以前的另一个原价 37.94 元，按事件扣减得到 36.937 元，按同期[新浪前复权因子](https://finance.sina.com.cn/realstock/company/sh600036/qfq.js)除以约 1.027444 得到约 36.927 元。比例缩放与现金扣减在其他价格上可以不同。取数日期、权息修订和舍入也会影响结果。

算法设计参考 [ELTDX 本地复权系数说明](https://github.com/electkismet/eltdx/blob/main/docs/methods/7709-%E6%9C%AC%E5%9C%B0%E5%A4%8D%E6%9D%83%E7%B3%BB%E6%95%B0.md)，使用 Mootdx 的权息记录独立实现。实际除权参考价以交易所公告为准。
