# `mini-racer` 依赖说明

Mootdx v0.13.1 支持 `mini-racer>=0.12.0,<0.15.0`。安装 Mootdx 时会自动安装
`mini-racer`，代码通过 `py_mini_racer.MiniRacer` 解码新浪交易日数据。

## 与 AKShare 共用环境

[AKShare 1.20.82](https://pypi.org/project/akshare/1.20.82/) 要求 Python 3.11.5
及以上、`mini-racer>=0.13.0` 和 `pandas>=2.2.2`。与 Mootdx v0.13.1 共用环境时，
可以选择 `mini-racer` 0.13 或 0.14 系列。以下命令也适用于从 Mootdx v0.13.0 升级。

```shell
python -m pip install --upgrade "https://github.com/xungeer/mootdx/releases/download/v0.13.1/mootdx-0.13.1-py3-none-any.whl" "akshare==1.20.82"
python -m pip check
```

## 排查导入问题

如果导入失败，请先确认当前 Python 环境中安装的是与 Mootdx 同一环境的
`mini-racer`：

```shell
python -m pip show mini-racer
python -c "from py_mini_racer import MiniRacer; print(MiniRacer)"
```

该依赖只影响 `mootdx.utils.holiday.holidays()` / `holiday2()` 的 JavaScript 解码
路径，不影响在线行情、离线文件读取或财务文件接口。交易日工具还需要访问外部数据源，
即使导入成功也可能因网络或上游格式变化返回空结果。
