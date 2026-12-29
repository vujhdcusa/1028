"""一次性的頁面提示（12-28 大測試 A-18）。

原本「存檔失敗／成功」的字是放在轉址的網址參數（?error=…、?check_dates_error=…），
重新整理後訊息還在，把網址改成任何字也會照樣印在頁面上。
改成先放在登入階段（session），下一次打開那一頁時拿出來顯示一次就丟掉。
"""
from flask import session

_KEY = "page_notice"


# 功能 A-36、A-37｜共用程式
def put(page, **texts):
    """記下某一頁下一次要顯示的提示（page 是頁面代號，例如 admin_settings；texts 是 名稱=文字）。"""
    box = dict(session.get(_KEY) or {})
    box[page] = {name: str(text)[:500] for name, text in texts.items() if text}
    session[_KEY] = box


# 功能 A-36、A-37｜共用程式
def take(page):
    """拿出某一頁的提示並清掉；沒有就回空的 dict。"""
    box = dict(session.get(_KEY) or {})
    texts = box.pop(page, None) or {}
    if _KEY in session:
        if box:
            session[_KEY] = box
        else:
            session.pop(_KEY, None)
    return texts
