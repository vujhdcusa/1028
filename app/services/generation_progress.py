"""AI 寫自傳時的即時進度（2026-12-22）。

為什麼有這個檔：以前按下「AI 寫初稿」後，畫面只能用計時器假裝在跑。現在伺服器每做完一步、
AI 每寫完一段，就在這裡記一筆（幾點幾分、第幾段、幾個字），畫面每秒來問一次，照這裡的紀錄顯示。
畫面上亮的每一格都對得到這裡的一筆紀錄，不是用時間猜的。

資料只放在記憶體：重開系統就清空，也不寫進資料庫。只記段落標題和字數，不記段落內容。
只有按下按鈕的那位學生本人問得到自己的進度。
"""
import re
import threading
import time
from datetime import datetime

from flask import g, has_request_context

# 畫面上的步驟名稱在這裡改；順序就是顯示順序
STAGES = [
    ("facts", "讀你已確認的資料"),
    ("prompt", "檢查內容，整理成給 AI 的題目"),
    ("writing", "AI 寫初稿"),
    ("saving", "核對出處，存成草稿"),
]
KEEP_SECONDS = 600   # 做完後紀錄留 10 分鐘
MAX_JOBS = 200       # 最多同時留幾份，超過就丟最舊的
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_LOCK = threading.Lock()
_JOBS = {}


def _clock():
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]


# 開始記錄一次產生；token 是瀏覽器隨機產生的代號
# 功能 S-67｜共用程式
def begin(token, user_id):
    if not token or not _TOKEN.match(token) or not has_request_context():
        return False
    now = time.monotonic()
    with _LOCK:
        for key in [key for key, job in _JOBS.items() if job["finished"] and now - job["finished"] > KEEP_SECONDS]:
            del _JOBS[key]
        while len(_JOBS) >= MAX_JOBS:
            del _JOBS[min(_JOBS, key=lambda key: _JOBS[key]["started"])]
        if token in _JOBS:   # 同一個代號不能用兩次，免得蓋掉別人的紀錄
            return False
        _JOBS[token] = {"user_id": user_id, "started": now, "started_at": _clock(), "finished": None, "ok": None,
                        "stage": None, "stage_started": {}, "stage_seconds": {}, "details": {}, "outline": [],
                        "streaming": False, "chars": 0, "paragraphs": [], "events": []}
    g.generation_progress_token = token
    return True


def _job():
    if not has_request_context():
        return None
    return _JOBS.get(getattr(g, "generation_progress_token", None))


def active():
    return _job() is not None


def _event(job, kind, text):
    job["events"].append({"at": _clock(), "elapsed": round(time.monotonic() - job["started"], 1), "kind": kind, "text": text})


# 進到下一步（上一步自動算完成並記下花了幾秒）
def stage(key, streaming=False):
    job = _job()
    if not job:
        return
    now = time.monotonic()
    with _LOCK:
        previous = job["stage"]
        if previous and previous not in job["stage_seconds"]:
            job["stage_seconds"][previous] = round(now - job["stage_started"][previous], 1)
        job["stage"] = key
        job["stage_started"][key] = now
        job["streaming"] = job["streaming"] or bool(streaming)
        _event(job, "stage", dict(STAGES).get(key, key))


def detail(key, text):
    job = _job()
    if job:
        with _LOCK:
            job["details"][key] = str(text)[:60]


def outline(titles):
    job = _job()
    if job:
        with _LOCK:
            job["outline"] = [str(title)[:30] for title in titles][:20]


# AI 目前一共回了幾個字（邊寫邊更新）
def chars(count):
    job = _job()
    if job:
        job["chars"] = int(count)


# AI 寫完一段
def paragraph(title, count):
    job = _job()
    if not job:
        return
    with _LOCK:
        item = {"title": str(title).strip()[:30], "chars": int(count), "at": _clock(),
                "elapsed": round(time.monotonic() - job["started"], 1)}
        job["paragraphs"].append(item)
        _event(job, "paragraph", f"第 {len(job['paragraphs'])} 段「{item['title']}」{item['chars']} 字")


def streaming_started():
    """AI 閘道改用邊寫邊送時呼叫：畫面才知道段落會一格一格來。"""
    job = _job()
    if job is not None:
        with _LOCK:
            job["streaming"] = True


def rewind():
    """這一家 AI 寫到一半失敗、要換下一家：已回報的段落作廢，從零開始算（留一筆紀錄）。"""
    job = _job()
    if job is not None:
        with _LOCK:
            had = bool(job["paragraphs"] or job["chars"])
            job["paragraphs"], job["chars"], job["streaming"] = [], 0, False
            if had:
                _event(job, "rewind", "這個 AI 中途失敗，改用下一個，重新開始")


def paragraph_count():
    job = _job()
    return len(job["paragraphs"]) if job else 0


def finish(ok=True):
    job = _job()
    if not job or job["finished"]:
        return
    now = time.monotonic()
    with _LOCK:
        current = job["stage"]
        if current and current not in job["stage_seconds"]:
            job["stage_seconds"][current] = round(now - job["stage_started"][current], 1)
        job["finished"], job["ok"] = now, bool(ok)
        _event(job, "done", "完成" if ok else "沒有完成")


# 給畫面看的進度；不是本人的代號一律當作不存在
# 功能 S-67｜共用程式
def snapshot(token, user_id):
    job = _JOBS.get(token) if token and _TOKEN.match(token) else None
    if not job or job["user_id"] != user_id:
        return None
    now = time.monotonic()
    with _LOCK:
        order = [key for key, _ in STAGES]
        reached = order.index(job["stage"]) if job["stage"] in order else -1
        stages = []
        for index, (key, label) in enumerate(STAGES):
            if key in job["stage_seconds"]:
                state, seconds = "done", job["stage_seconds"][key]
            elif key == job["stage"]:
                state, seconds = "now", round(now - job["stage_started"][key], 1)
            else:  # 沒經過的步驟（例如沒接 AI 時不會有「AI 寫初稿」）
                state, seconds = ("skipped" if index < reached or job["finished"] else "todo"), None
            stages.append({"key": key, "label": label, "state": state, "seconds": seconds, "detail": job["details"].get(key)})
        return {
            "started_at": job["started_at"], "server_time": _clock(),
            "elapsed": round((job["finished"] or now) - job["started"], 1),
            "done": bool(job["finished"]), "ok": job["ok"], "stages": stages, "outline": list(job["outline"]),
            "streaming": job["streaming"], "chars": job["chars"],
            "paragraphs": [dict(item) for item in job["paragraphs"]], "events": [dict(item) for item in job["events"]],
        }
