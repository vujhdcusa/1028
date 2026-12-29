"""檔名在畫面上的顯示方式。"""
from pathlib import PurePath

SHOWN = 40      # 畫面上最多顯示幾個字


# 功能 S-15、S-31｜共用程式
def short_name(name, limit=SHOWN):
    """太長的檔名只留頭尾和副檔名（12-24 回報 F-462：210 個字整串印出來）。存的檔名不變，下載時仍是原本的名字。"""
    name = str(name or "")
    if len(name) <= limit:
        return name
    suffix = PurePath(name).suffix[:10]
    stem = name[:len(name) - len(suffix)] if suffix else name
    return f"{stem[:limit - len(suffix) - 7]}…{stem[-6:]}{suffix}"
