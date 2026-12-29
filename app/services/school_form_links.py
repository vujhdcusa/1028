"""康寧官網公開表單及下載區。資管科連結指向表單頁，保留官網提供的各種格式。

名稱與網址寫在 app/content/school_form_links.txt；管理員可以在「規則與年度資料」頁改。
"""
from app.services import upkeep_files


# 功能 C-13｜共用程式
def school_form_links():
    """((分類, ((名稱, 網址), ...)), ...)"""
    return upkeep_files.parse_links(upkeep_files.text("links", "school_form_links"))
