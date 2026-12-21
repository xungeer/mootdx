"""测速并更新 ~/.mootdx/config.json 中的行情和财务服务器配置。"""

if __name__ == '__main__':
    from mootdx.server import bestip

    bestip()
