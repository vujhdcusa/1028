"""一次性訊息（12-28 大測試 F-22）。

存檔後跳回清單時要顯示的「已發布…」「已更新…」原本放在網址（?message=…），重新整理會再出現一次，
別人也能做一條連結讓畫面顯示假的系統訊息。改成存在登入者自己的 session，顯示一次就拿掉；網址上的文字不再顯示。
"""
from flask import session

PREFIX = "once_"


def put(text, kind="message"):
    """記下要在下一頁顯示一次的訊息；kind 是 message（成功）或 error（錯誤）。"""
    if text:
        session[PREFIX + kind] = str(text)


def take(kind="message"):
    """取出並清掉；沒有就回 None。"""
    return session.pop(PREFIX + kind, None)
