"""學校空白表的存放處（2026-12-12 指導老師：「去學校裡面找到附錄，把他抓下來，然後存到我的系統」）。

Agent 找到空白表時就存一份，之後學生打開、打包都用這一份，學校網站連不上也拿得到。
同一張表依「學年度＋網址＋頁次」分開存：學校之後換了檔案，舊學年度的還在，不會被蓋掉。
放在上傳資料夾的 school_forms 子資料夾，只有學校公開的空白表，沒有學生資料。
"""
from hashlib import sha256
from pathlib import Path

from flask import current_app


def _path(year, url, pages):
    name = sha256(f"{year}|{url.split('#')[0]}|{pages or ''}".encode()).hexdigest()[:32]
    return Path(current_app.config["UPLOAD_FOLDER"]) / "school_forms" / f"{name}.bin"


def load(year, url, pages=None):
    path = _path(year, url, pages)
    return path.read_bytes() if path.is_file() else None


def save(year, url, pages, content):
    path = _path(year, url, pages)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".tmp")      # 先寫暫存檔再改名：寫到一半中斷也不會留下壞檔
    partial.write_bytes(content)
    partial.replace(path)
