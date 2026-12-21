"""查询在线财务文件目录，仅打印前 5 条。"""

if __name__ == '__main__':
    from mootdx.affair import Affair

    for item in Affair.files()[:5]:
        print(item['filename'], item['filesize'], item['hash'])
