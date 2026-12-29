"""匯出 CSV、Excel 時，把使用者自己填的字當成純文字（2026-12-28 測試報告 F023）。

Excel 看到 = + - @ 開頭的格子會當公式執行，學生只要把姓名或說明填成公式，老師打開匯出檔就會中招。
做法：這類文字前面加一個單引號，Excel 就只當成文字。數字照舊；系統自己寫的統計公式不要經過這裡。
"""
import re

_FORMULA = re.compile(r"[=+\-@\t\r].", re.S)


def safe_cell(value):
    return "'" + value if isinstance(value, str) and _FORMULA.match(value) else value


def safe_row(values):
    return [safe_cell(value) for value in values]


def original(value):
    """匯出檔再匯入時還原：拿掉 safe_cell 加的單引號。"""
    return value[1:] if isinstance(value, str) and value[:1] == "'" and _FORMULA.match(value[1:]) else value
