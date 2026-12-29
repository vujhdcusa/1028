# 集中放置請求驗證與安全控制，供網頁路由及應用設定呼叫。
from pathlib import Path
import hmac
import re
from secrets import token_urlsafe

from flask import abort, request, session


MAX_NAME = 140  # 畫面上顯示的檔名最多幾個字


def validate_upload_filename(filename, allowed_extensions):
    if not filename or "/" in filename or "\\" in filename:
        raise ValueError("unsafe filename")
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    if not suffix and stem.startswith(".") and stem.count(".") == 1:
        stem, suffix = "", stem  # 檔名只有「.png」：整個當成副檔名
    if suffix and not re.sub(r"[^\w\u4e00-\u9fff-]+", "", stem, flags=re.UNICODE).strip("_"):
        # 12-28 大測試 S-04：檔名只有表情符號或只有副檔名（手機截圖偶爾會這樣）時，以前被當成「檔案類型不對」擋掉；改成自動取名
        stem = "未命名"
    safe_name = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", f"{stem}{suffix}", flags=re.UNICODE).strip("._")
    if not safe_name:
        raise ValueError("invalid filename")
    extension = Path(safe_name).suffix.lower().lstrip(".")
    if extension not in {value.lower().lstrip(".") for value in allowed_extensions}:
        raise ValueError("file type is not allowed")
    if len(safe_name) > MAX_NAME:  # 12-24 回報 F-378：資料庫欄位最短 150 字；太長時留前面的字和副檔名
        safe_name = f"{Path(safe_name).stem[:MAX_NAME - len(extension) - 1]}.{extension}"
    return safe_name


def csrf_token():
    session.setdefault("csrf_token", token_urlsafe(32))
    return session["csrf_token"]


def init_security(app):
    app.context_processor(lambda: {"csrf_token": csrf_token})

    @app.before_request
    def validate_csrf_request():
        if not app.config.get("CSRF_ENABLED", True) or app.testing:
            return None
        # 自傳自動儲存送的是 JSON，權杖放在 X-CSRFToken 標頭（別的網站無法自訂這個標頭）；
        # 以前只看表單欄位，自動儲存在瀏覽器裡一律 400（2026-11-25 測試報告 T01 發現）
        token = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
        # 12-22 攻擊測試：以前兩邊都沒有權杖（None 等於 None）會放行，別的網站可以直接送出登入表單。
        # 現在兩邊都要有、而且一樣才過；會改資料的方法都檢查，不只 POST。
        expected = session.get("csrf_token")
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and not (
                token and expected and hmac.compare_digest(token.encode(), expected.encode())):
            abort(400, description="Invalid CSRF token")
        return None
