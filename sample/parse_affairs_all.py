"""下载全部历史财务文件到 tmp/，并将目录内各 CSV 追加到 all.csv。请在空目录运行。"""
import logging
from pathlib import Path
from shutil import copyfileobj

if __name__ == '__main__':
    from mootdx.affair import Affair

    logging.basicConfig(level=logging.INFO)
    directory = Path('tmp')
    Affair.fetch(downdir=str(directory))

    for archive in directory.glob('*.zip'):
        target = archive.with_suffix('.csv')
        if target.exists():
            logging.warning('文件已存在 %s', target)
            continue

        data = Affair.parse(downdir=str(directory), filename=archive.name)
        if data is not None:
            data.to_csv(target)
            logging.info('文件已导出 %s', target)

    for source in directory.glob('*.csv'):
        # 保留每份表的原始表头和证券代码，分块追加，避免整表读回内存。
        with source.open('rb') as src, open('all.csv', 'ab') as dest:
            copyfileobj(src, dest)
