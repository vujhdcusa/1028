"""名單一次算很多人時，全科共用的規則只讀一次（2026-12-28 測試報告 F022：380 位學生的名單送出 3,320 次查詢）。

用法：with read_once.scope(): 裡面，get(名稱, 讀取函式) 第一次真的讀，之後給同一份；離開就忘掉。
不在 scope 裡時每次照讀，所以其他頁面、改完規則馬上要看到新值的地方完全不受影響。
"""
from contextlib import contextmanager
from contextvars import ContextVar

_kept = ContextVar("read_once_kept", default=None)


@contextmanager
def scope():
    token = _kept.set({})
    try:
        yield
    finally:
        _kept.reset(token)


def get(name, load):
    kept = _kept.get()
    if kept is None:
        return load()
    if name not in kept:
        kept[name] = load()
    return kept[name]
