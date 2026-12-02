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


def _today():
    """防呆用的「今天」；測試時由 tests/conftest.py 固定，寫死日期的測試過了那天才不會失敗。"""
    return date.today()


def _now():
    """防呆用的「現在」（伺服器時間，臺灣時區）；測試時由 tests/conftest.py 固定。"""
    from datetime import datetime
    return datetime.now()


# 功能 C-07、S-50、S-51｜共用程式
def check_time_upcoming(day, start_time, label="開始時間", *, keep=None):
    """12-01 使用者：「今天這個時間之前的時間不能打」。日期是今天時，時間不能早於現在（以分鐘計）；
    編輯時原本存的（日期、時間）不改可以照存。"""
    if day is None or start_time is None or keep == (day, start_time):
        return start_time
    now = _now()
    if day == now.date() and start_time.replace(second=0, microsecond=0) < now.time().replace(second=0, microsecond=0):
        raise ValueError(f"{label}已經過去了（現在是 {now:%H:%M}），請選現在之後的時間，或改成整天。")
    return start_time


# 功能 A-27、A-32、A-33、C-07、C-15、F-02、F-03、F-28、S-25、S-31、S-47、S-50｜共用程式
# 功能 S-51、S-75、T-12、T-23｜共用程式
def latest_day(today=None):
    today = today or _today()
    try:
        return today.replace(year=today.year + FUTURE_YEARS)
    except ValueError:  # 2 月 29 日
        return today.replace(year=today.year + FUTURE_YEARS, day=28)


# 功能 A-27、A-32、A-33、C-07、C-15、F-02、F-03、F-28、S-25、S-31、S-47、S-50｜共用程式
# 功能 S-51、S-75、T-12、T-23｜共用程式
def check(day, label, *, allow_future=True, today=None):
    """日期超出合理範圍時丟 ValueError（中文白話訊息）；沒問題原樣回傳。"""
    if day is None:
        return None
    today = today or _today()
    if day < EARLIEST:
        raise ValueError(f"{label}太早了，請填 {EARLIEST.year} 年以後的日期。")
    if not allow_future and day > today:
        raise ValueError(f"{label}不能是未來的日期。")
    limit = latest_day(today)
    if day > limit:
        raise ValueError(f"{label}太遠了，請填 {limit.year} 年以前的日期。")
    return day


# 功能 F-28、S-25、S-47、S-75、T-12、T-23｜共用程式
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


# 功能 A-32、A-33、C-07、C-15、F-02、F-03、F-28、S-47、S-50、S-51、S-75、T-12｜共用程式
# 功能 T-23｜共用程式
def check_upcoming(day, label, *, keep=(), today=None):
    """要往後安排的日期（行事曆、公告活動、改善建議期限、轉學考規劃、申請日期、畢業檢核日）：
    使用者 12-01 決定不能選已經過去的日子，只收今天起十年內。編輯時原本存的日期（keep）不改可以照存。"""
    if day is None:
        return None
    if day in keep:
        return day
    today = today or _today()
    if day < today:
        raise ValueError(f"{label}不能選已經過去的日子，請選今天或之後。")
    return check(day, label, today=today)


# 功能 F-28、S-47、S-75、T-12、T-23｜共用程式
def parse_upcoming(text, label, *, keep=(), today=None):
    """parse 加上 check_upcoming。"""
    return check_upcoming(parse(text, label, today=today), label, keep=keep, today=today)


def _as_day(value):
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value or "").strip())
    except ValueError:
        return None


def date_floor(*kept):
    """日期欄的 min：今天；編輯時原本存的日期比今天早，就放寬到那一天，不然瀏覽器會擋住原值。"""
    days = [_today()] + [day for day in map(_as_day, kept) if day]
    return min(days).isoformat()


def template_globals():
    """給模板的 date_min、date_max、date_floor（呼叫時才算今天，伺服器跨年也正確）。"""
    return {"date_min": EARLIEST.isoformat(), "date_max": latest_day().isoformat(),
            "date_today": _today().isoformat(), "date_floor": date_floor}


# 功能 S-15、S-66、T-18｜共用程式
def posted_mapping(request):
    """送來的 JSON 或表單，一律回傳可以 .get() 的字典。

    12-01 防呆：直接送 JSON 陣列、字串或數字（繞過網頁）時，以前 .get() 會當掉（500），現在當成空的。"""
    data = request.get_json(silent=True)
    if not data:
        return request.form
    return data if isinstance(data, dict) else {}


ID_MAX = 2_147_483_647  # MySQL INT 上限


# 功能 F-05、F-08｜共用程式
def id_list(values, limit=300):
    """勾選的編號清單：只收正整數、不超過資料庫上限。

    12-01 防呆：以前只檢查 isdigit()，超大數字丟進資料庫查詢會溢位當掉（500）。"""
    ids = []
    for value in values:
        text = str(value).strip()
        if text.isdecimal() and len(text) <= 10 and 0 < int(text) <= ID_MAX:
            ids.append(int(text))
    return ids[:limit]


_ZIP, _OLE = b"PK\x03\x04", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
FILE_SIGNATURES = {
    "pdf": (b"%PDF-",), "png": (b"\x89PNG\r\n\x1a\n",), "jpg": (b"\xff\xd8\xff",), "jpeg": (b"\xff\xd8\xff",),
    "gif": (b"GIF87a", b"GIF89a"), "webp": (b"RIFF",),
    "docx": (_ZIP,), "xlsx": (_ZIP,), "pptx": (_ZIP,), "odt": (_ZIP,), "ods": (_ZIP,), "odp": (_ZIP,),
    "doc": (_OLE,), "xls": (_OLE,), "ppt": (_OLE,),
}


IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif", "bmp"}


# 功能 C-19、S-06、S-15、S-26、S-36、S-38｜共用程式
def is_image_content(data):
    """內容開頭是不是常見圖片格式（PNG、JPG、GIF、BMP、WebP）。"""
    return (data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"BM"))
            or (data.startswith(b"RIFF") and data[8:12] == b"WEBP"))


# 功能 C-19、S-06、S-15、S-26、S-36、S-38｜共用程式
def check_file_content(filename, data):
    """12-01 使用者決定：上傳時核對檔案內容和副檔名一致（例如 exe 改名成 .pdf 會被擋）；空檔也擋。
    沒列在 FILE_SIGNATURES 的副檔名（例如 txt）只擋空檔。"""
    if not data:
        raise ValueError("這個檔案是空的，請換一個檔案再上傳。")
    extension = str(filename or "").rsplit(".", 1)[-1].lower()
    signatures = FILE_SIGNATURES.get(extension)
    # 12-01 實測：使用者測試資料夾有兩張圖是 WebP 內容、副檔名 .png（手機或通訊軟體另存常見），被擋下。
    # 圖片類只要內容真的是圖片就收，不管副檔名寫的是哪一種圖片格式。
    if extension in IMAGE_EXTENSIONS and is_image_content(data):
        return
    if signatures and not any(data.startswith(signature) for signature in signatures):
        raise ValueError(f"檔案內容和副檔名（.{extension}）不符，請上傳原始檔案，不要只改副檔名。")
    if extension == "txt" and b"\x00" in data[:4096]:
        raise ValueError("這不是文字檔，請上傳原始檔案，不要只改副檔名。")
