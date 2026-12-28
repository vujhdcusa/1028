"""讀 PDF 的元件（pypdfium2）不能好幾條執行緒同時用：實測兩個人同時開，整個網站程式會中止（2026-12-28）。
會讀 PDF 的函式加上 @one_at_a_time，就會一個一個排隊。同一條執行緒裡互相呼叫不會卡住。"""
import threading
from functools import wraps

PDF_LOCK = threading.RLock()


def one_at_a_time(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with PDF_LOCK:
            return function(*args, **kwargs)
    return wrapped
