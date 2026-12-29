"""篩選條件互相矛盾時的伺服器保底（2026-12-02，設計見 docs/superpowers/specs/2026-12-02-filter-cascade-design.md）。

網址或舊書籤可能帶著「專五＋一年級的班」這種組合，畫面只會顯示 0 筆。路由用 reconcile 把下一層改回「全部」，
並回傳一句說明給畫面顯示；瀏覽器端的 filter-cascade.js 處理即時切換，這裡只保底。
"""

GRADE_DIGITS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5}


# 功能 A-03、A-15、A-22、A-25、A-26、A-27、A-34、F-19、F-23、F-24、F-25、S-45｜共用程式
# 功能 S-48｜共用程式
def reconcile(value, allowed, *, label, parent_text=""):
    """value 不在 allowed 裡就改回空字串（全部），回傳 (新值, 說明或 None)。allowed 是 None 時代表上層沒選，不檢查。"""
    if not value or allowed is None or value in allowed:
        return value, None
    where = f"「{parent_text}」裡" if parent_text else "目前的條件下"
    return "", f"{label}已改回「全部」：「{value}」不在{where}。"


# 功能 A-03、A-10、C-11、F-17、F-18、F-19、F-23、F-24、F-25｜共用程式
def class_grade_order(name):
    """班級排序：依名稱裡**最後一個**年級數字（一～五），再依名稱；「延畢生」這類放最後。原本照字面排會變成一、三、二、五、四。
    取最後一個是因為「五資二孝」開頭的「五」是五專，二才是年級。"""
    text = str(name or "")
    for char in reversed(text):
        if char in GRADE_DIGITS:
            return (GRADE_DIGITS[char], text)
    return (9, text)
