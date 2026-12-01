"""表單日期的共用防呆（2026-12-01 防呆測試）。

瀏覽器的日期欄可以被繞過（直接送 POST），也允許 9999 年這種日期，所以後端一律再檢查：
- 格式要是 2026-12-01 這種西元日期；
- 不早於 EARLIEST（學生在校與學校資料都不會早於 2000 年）；
- 不晚於今天起算 FUTURE_YEARS 年；本來就不可能是未來的日期（例如證照製發日）另外用 allow_future=False 擋。
模板的 <input type="date"> 用 date_min / date_max 這兩個全域變數加上 min、max 提示（前端擋不算數，後端才算）。
"""
from datetime import date

EARLIEST = date(2000, 1, 1)
FUTURE_YEARS = 10


def latest_day(today=None):
    today = today or date.today()
    try:
        return today.replace(year=today.year + FUTURE_YEARS)
    except ValueError:  # 2 月 29 日
        return today.replace(year=today.year + FUTURE_YEARS, day=28)


def check(day, label, *, allow_future=True, today=None):
    """日期超出合理範圍時丟 ValueError（中文白話訊息）；沒問題原樣回傳。"""
    if day is None:
        return None
    today = today or date.today()
    if day < EARLIEST:
        raise ValueError(f"{label}太早了，請填 {EARLIEST.year} 年以後的日期。")
    if not allow_future and day > today:
        raise ValueError(f"{label}不能是未來的日期。")
    limit = latest_day(today)
    if day > limit:
        raise ValueError(f"{label}太遠了，請填 {limit.year} 年以前的日期。")
    return day


def parse(text, label, *, allow_future=True, today=None):
    """空白回傳 None；格式錯或超出範圍丟 ValueError。"""
    text = (text or "").strip()
    if not text:
        return None
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{label}格式不對，請用 2026-12-01 這種寫法。") from None
    if day.isoformat() != text:
        raise ValueError(f"{label}格式不對，請用 2026-12-01 這種寫法。")
    return check(day, label, allow_future=allow_future, today=today)


def template_globals():
    """給模板的 date_min、date_max（呼叫時才算今天，伺服器跨年也正確）。"""
    return {"date_min": EARLIEST.isoformat(), "date_max": latest_day().isoformat(),
            "date_today": date.today().isoformat()}


def posted_mapping(request):
    """送來的 JSON 或表單，一律回傳可以 .get() 的字典。

    12-01 防呆：直接送 JSON 陣列、字串或數字（繞過網頁）時，以前 .get() 會當掉（500），現在當成空的。"""
    data = request.get_json(silent=True)
    if not data:
        return request.form
    return data if isinstance(data, dict) else {}


ID_MAX = 2_147_483_647  # MySQL INT 上限


def id_list(values, limit=300):
    """勾選的編號清單：只收正整數、不超過資料庫上限。

    12-01 防呆：以前只檢查 isdigit()，超大數字丟進資料庫查詢會溢位當掉（500）。"""
    ids = []
    for value in values:
        text = str(value).strip()
        if text.isdecimal() and len(text) <= 10 and 0 < int(text) <= ID_MAX:
            ids.append(int(text))
    return ids[:limit]
