from pathlib import Path
from unittest import TestCase

import pytest
import pandas as pd

from mootdx import get_config_path

try:
    import py_mini_racer

    not_mini_racer = False
except ImportError:
    not_mini_racer = True


@pytest.fixture(autouse=True)
def holiday_table(request, monkeypatch):
    if request.node.get_closest_marker('online'):
        return
    import importlib
    module = importlib.import_module('mootdx.utils.holiday')
    rows = pd.DataFrame({'国家': ['中国', '法国'], '节日': ['元旦', '元旦'],
                         '交易所': ['SH', 'FR']},
                        index=pd.to_datetime(['2022-01-01', '2022-01-01']))
    monkeypatch.setattr(module, '_holiday', lambda: rows)


class TestHoliday(TestCase):
    # 初始化工作
    # def setUp(self) -> None:
    #     Path(get_config_path('holiday.plk')).unlink(missing_ok=True)

    def test_holiday_exists(self):
        from mootdx.utils.holiday import holiday
        result = holiday('2022-01-23')
        assert result, result

    def test_holiday_country(self):
        from mootdx.utils.holiday import holiday
        assert holiday('2022-01-23', '%Y-%m-%d', '法国')
        assert not holiday('20220126')
        assert not holiday('2022-01-26', '%Y-%m-%d', country='巴西')

    def test_holiday_not(self):
        from mootdx.utils.holiday import holiday
        result = holiday('2022-01-26')
        assert result is False, result

    def test_holiday_fmt(self):
        from mootdx.utils.holiday import holiday
        assert holiday('2022-01-23', '%Y-%m-%d')
        assert holiday('20220123', '%Y%m%d')


def test_holidays_decodes_sina_calendar(monkeypatch, tmp_path):
    from mootdx.utils import holiday as module

    # 合成的新浪日历包含 1990-12-19 至 21 日。只替换 HTTP 响应，实际执行 holiday.js。
    response = module.httpx.Response(200, text='var datelist="LC/AAACAAb";')
    monkeypatch.setattr(module.httpx.Client, 'get', lambda self, url: response)
    monkeypatch.setattr(module, 'get_config_path', lambda path: tmp_path / path)

    assert module.holidays()['date'].astype(str).tolist() == [
        '1990-12-19', '1990-12-20', '1990-12-21', '1992-05-04',  # 最后一项由 holidays 补入
    ]


@pytest.mark.skipif(not_mini_racer, reason='py_mini_racer not installed')
@pytest.mark.online
class TestHoliday2(TestCase):
    def setUp(self) -> None:
        Path(get_config_path('caches/holidays.plk')).write_text('')

    def test_holiday_not_exists(self):
        from mootdx.utils.holiday import holiday2
        assert holiday2('2022-01-23').empty

    def test_holiday_today(self):
        from mootdx.utils.holiday import holiday2
        assert not holiday2().empty

    def test_holiday2not(self):
        from mootdx.utils.holiday import holiday2
        assert not holiday2('2022-01-26').empty


@pytest.mark.skipif(not_mini_racer, reason='py_mini_racer not installed')
@pytest.mark.online
def test_holidays():
    from mootdx.utils.holiday import holidays
    assert not holidays().empty
