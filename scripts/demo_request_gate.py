"""展示站「同時處理幾個請求」的閘門（12-28 大測試 L-01、L-02、L-04、L-05）。

為什麼要有：展示站用 Flask 開發伺服器，每個請求開一條執行緒、沒有上限。常用頁一次要跑幾百筆小查詢，
很多執行緒同時跑會互搶 Python 的執行權，30 人同時用時整站每秒只處理不到 2 個請求。
讓請求排隊、一次只放幾個進去算，總處理量反而高出好幾倍，資料庫連線也不會被佔滿。

規則：
- 只有「開網頁」（GET）要排隊；同時最多 `limit` 個在算。`limit` 是 0 就完全不限制（和以前一樣）。
- 不排隊、不佔名額的：靜態檔、所有送出動作（登入、上傳、轉檔、AI 產生、儲存；送出的內容不會因為人多被擋掉）、
  匯出與下載檔案、看圖與預覽、辨識進度查詢。
- 開網頁算超過 `long_seconds` 秒，名額先讓給後面的人，自己繼續算完。
- 排隊超過 `wait_seconds` 秒，回「現在人多，請稍後再試」（503），不會一直卡住。

只給 scripts/run_demo.py 用，不動 app/ 的任何邏輯。
"""

import collections
import itertools
import os
import re
import threading
import time

# 預設同時算幾個網頁。12-28 用 30 人同時連實測兩輪，每秒處理的請求數：
# 1 個＝3.8、3.0；2 個＝3.4、2.5；4 個＝2.5（只測一輪）；不限制＝1.9、1.9。1 個最快，而且沒有逾時。
DEFAULT_LIMIT = 1
DEFAULT_WAIT_SECONDS = 30  # 排隊最久等幾秒
DEFAULT_LONG_SECONDS = 3   # 算超過幾秒就把名額讓出來
# 不排隊的 GET：靜態檔、網址以副檔名結尾的檔案、下載／匯出／預覽／看原圖／查進度
FREE_PATH = re.compile(r"^/static/|\.[A-Za-z0-9]{2,5}$|/(?:download|export|preview|view|source|status|docx|file"
                       r"|evidence|photo|prospectus-image|autobiography-images)(?:/|$)")

BUSY_PAGE = """<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>現在人多，請稍後再試</title></head>
<body style="font-family: sans-serif; max-width: 32rem; margin: 4rem auto; padding: 0 1rem; line-height: 1.7">
<h1 style="font-size: 1.4rem">現在人多，請稍後再試</h1>
<p>同時使用的人比較多，系統還在處理前面的人。你的資料沒有不見，請等幾秒再重新整理這一頁。</p>
<p><a href="javascript:location.reload()">重新整理</a></p>
</body></html>
""".encode("utf-8")


def limit_from_env(value=None):
    """讀 DEMO_MAX_CONCURRENT：沒設用預設值；0 表示不限制；亂填（不是數字、負數）用預設值。"""
    raw = os.environ.get("DEMO_MAX_CONCURRENT", "") if value is None else value
    try:
        number = int(str(raw).strip())
    except ValueError:
        return DEFAULT_LIMIT
    return number if number >= 0 else DEFAULT_LIMIT


def skips_line(method, path):
    """這個請求不用排隊嗎？只有開網頁（GET、HEAD）要排，其餘一律直接進去。"""
    return (method or "GET").upper() not in ("GET", "HEAD") or bool(FREE_PATH.search(path or ""))


class RequestGate:
    """包在 app.wsgi_app 外面的一層。用法：app.wsgi_app = RequestGate(app.wsgi_app, limit)。"""

    def __init__(self, wsgi_app, limit=DEFAULT_LIMIT, wait_seconds=DEFAULT_WAIT_SECONDS,
                 long_seconds=DEFAULT_LONG_SECONDS):
        self.wsgi_app = wsgi_app
        self.limit = max(int(limit), 0)
        self.wait_seconds = wait_seconds
        self.long_seconds = long_seconds
        self.max_lent = max(2, self.limit)  # 最多讓出幾個名額：全站很忙、每個請求都變慢時，不會越讓越多變回不限制
        self._cond = threading.Condition()
        self._active = {}         # 佔著名額的請求：編號 → 開始算的時間
        self._lent = set()        # 算太久、名額已讓出去但還在算的請求
        self._line = collections.deque()  # 排隊的請求編號，先到先進
        self._tokens = itertools.count(1)
        self.stats = {"passed": 0, "waited": 0, "busy": 0, "lent": 0}

    # ---- 名額 ----
    def _enter(self):
        """排隊拿名額（先到先進）；回傳請求編號，等太久拿不到回傳 None。"""
        deadline = time.monotonic() + self.wait_seconds
        waited = False
        with self._cond:
            token = next(self._tokens)
            self._line.append(token)
            while True:
                now = time.monotonic()
                # 算太久的請求把名額讓出來（它自己繼續算完）
                for other, started in list(self._active.items()):
                    if now - started >= self.long_seconds and len(self._lent) < self.max_lent:
                        del self._active[other]
                        self._lent.add(other)
                        self.stats["lent"] += 1
                if self._line[0] == token and len(self._active) < self.limit:
                    self._line.popleft()
                    self._active[token] = now
                    self.stats["passed"] += 1
                    self.stats["waited"] += 1 if waited else 0
                    self._cond.notify_all()  # 還有空名額的話，讓下一位接著進
                    return token
                remaining = deadline - now
                if remaining <= 0:
                    self._line.remove(token)
                    self.stats["busy"] += 1
                    self._cond.notify_all()
                    return None
                waited = True
                self._cond.wait(min(remaining, 0.25))

    def _leave(self, token):
        with self._cond:
            self._active.pop(token, None)
            self._lent.discard(token)
            self._cond.notify_all()

    def __call__(self, environ, start_response):
        if self.limit == 0 or skips_line(environ.get("REQUEST_METHOD"), environ.get("PATH_INFO")):
            return self.wsgi_app(environ, start_response)
        token = self._enter()
        if token is None:
            start_response("503 Service Unavailable", [
                ("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(BUSY_PAGE))),
                ("Retry-After", "5"), ("Cache-Control", "no-store")])
            return [BUSY_PAGE]
        try:
            return self.wsgi_app(environ, start_response)
        finally:
            self._leave(token)
