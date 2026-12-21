import sys
from hashlib import md5
from types import SimpleNamespace

import pytest

from mootdx.tools.DownloadTDXCaiWu import DownloadTDXCaiWu


@pytest.fixture
def download(tmp_path):
    client = DownloadTDXCaiWu()
    client.tmp_cw_dir = tmp_path / 'staging'
    client.tdx_cw_dir = tmp_path / 'cw'
    client.tmp_cw_dir.mkdir()
    client.tdx_cw_dir.mkdir()
    with client.workerPool:
        yield client


def test_manifest_scope_order_and_verified_copy(download):
    staging, target = download.tmp_cw_dir, download.tdx_cw_dir
    digest = md5(b'valid').hexdigest()
    # 同名记录取最后的校验值，顺序仍按第一次出现的位置。
    (staging / 'gpcw.txt').write_text(
        f'a.zip,old,5\nb.zip,{digest},5\na.zip,{digest},5\nbad.zip,{digest},5\nmissing.zip,{digest},5\n'
    )
    (staging / 'gpszsh.txt').write_text(f'stock.zip,{digest},5\n')
    for name in ('a.zip', 'b.zip', 'stock.zip'):
        (staging / name).write_bytes(b'valid')
    (staging / 'bad.zip').write_bytes(b'wrong')
    (target / 'bad.zip').write_bytes(b'original')

    assert download.check_hashlist('gpcw.txt', staging, True, []) == ['a.zip', 'b.zip']
    assert download.check_hashlist('gpcw.txt', staging, False) == ['bad.zip', 'missing.zip']
    scope = ['stock.zip', 'bad.zip', 'missing.zip', 'b.zip', 'b.zip']
    assert download.copy_right_cw_to_tdx(scope) == ['b.zip', 'stock.zip']
    assert {p.name: p.read_bytes() for p in target.iterdir()} == {
        'b.zip': b'valid', 'stock.zip': b'valid', 'bad.zip': b'original',
    }


def test_download_manifests_keep_explicit_names(download, monkeypatch):
    manifests = {
        'https://data.tdx.com.cn/tdxfin/gpcw.txt': b'reports',
        'https://data.tdx.com.cn/tdxgp/gpszsh.txt': b'stocks',
    }

    def get(url):
        return SimpleNamespace(
            headers={'content-disposition': 'attachment; filename=ignored.txt'},
            content=manifests[url],
        )

    monkeypatch.setitem(sys.modules, 'requests', SimpleNamespace(get=get))
    download.download_cw_hashlist()
    assert {p.name: p.read_bytes() for p in download.tmp_cw_dir.iterdir()} == {
        'gpcw.txt': b'reports', 'gpszsh.txt': b'stocks',
    }


def test_download_financial_before_stock_and_report_progress(download, monkeypatch, capsys):
    staging = download.tmp_cw_dir

    def get(url):
        if url == 'https://data.tdx.com.cn/tdxfin/gpcw.zip':
            return SimpleNamespace(
                headers={'content-disposition': 'attachment; filename=report.zip'},
                content=b'report',
            )
        assert url == 'https://data.tdx.com.cn/tdxgp/stock.zip'
        assert (staging / 'report.zip').read_bytes() == b'report'
        return SimpleNamespace(headers={}, content=b'stock')

    monkeypatch.setitem(sys.modules, 'requests', SimpleNamespace(get=get))
    download.download_cw_items(['stock.zip', 'gpcw.zip'])
    assert (staging / 'stock.zip').read_bytes() == b'stock'
    progress = capsys.readouterr()
    assert '财务数据包[1]' in progress.out and '股票数据包[1]' in progress.out
    assert '下载财务数据包' in progress.err and '下载股票数据包' in progress.err


def test_empty_download_and_first_batch_failure(download, monkeypatch, capsys):
    calls = []

    def fail(url):
        calls.append(url)
        raise OSError('download failed')

    monkeypatch.setitem(sys.modules, 'requests', SimpleNamespace(get=fail))
    download.download_cw_items([])
    assert not calls
    assert capsys.readouterr() == ('', '')
    with pytest.raises(OSError, match='download failed'):
        download.download_cw_items(['stock.zip', 'gpcw.zip'])
    assert calls == ['https://data.tdx.com.cn/tdxfin/gpcw.zip']
