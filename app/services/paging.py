"""長清單分頁（2026-11-30 走查 W01～W03：主任、科助名單手機要捲 276 屏）。

每頁固定 30 筆；搭配 `partials/pager.html`。清單或 SQLAlchemy 查詢都可以分。
"""

import math

PER_PAGE = 30


# 功能 A-15、F-19、F-24｜共用程式
def page_number(value):
    """網址上的 page 參數轉成正整數；亂填就回第 1 頁。"""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 1
    return number if number > 0 else 1


# 功能 A-15、F-19、F-24｜共用程式
def paginate(source, page, per_page=PER_PAGE):
    """回傳 {items, page, pages, total, start}；超過最後一頁就停在最後一頁。

    `source` 是 list 就切片；是查詢物件就只撈這一頁（count＋offset／limit）。
    `start` 是這一頁第一筆的序號（從 1 起算，沒有資料時是 0）。
    """
    total = len(source) if isinstance(source, (list, tuple)) else source.order_by(None).count()
    pages = max(1, math.ceil(total / per_page))
    page = min(page_number(page), pages)
    offset = (page - 1) * per_page
    if isinstance(source, (list, tuple)):
        items = list(source[offset:offset + per_page])
    else:
        items = source.offset(offset).limit(per_page).all()
    return {"items": items, "page": page, "pages": pages, "total": total, "start": offset + 1 if total else 0}
