"""科辦角色判斷集中在這一個檔（2026-11-18 指導老師：科主任與科助是各自獨立的使用者）。

目前登入角色仍是 `User.role == "staff"`，用 `job_title` 區分；之後若要拆成兩種登入角色，
只改這個檔與帳號建立，不必再到各路由找職稱字串。
- 科主任：職稱「主任」「副主任」或「代理主任」。
- 科助：職稱「科助」。
- 其他行政人員：職稱自填，權限同科助以下（不能核准、不能指派班級）。
"""

CHIEF_TITLES = ("主任", "副主任", "代理主任")  # 代理主任：2026-11-28 官網職稱，權限同主任
ASSISTANT_TITLES = ("科助",)


# 很多功能都會用到（共 35 個功能），改這裡會影響全站，改之前先跑完整測試
def is_staff(user):
    return bool(user) and user.role == "staff"


# 很多功能都會用到（共 35 個功能），改這裡會影響全站，改之前先跑完整測試
def is_chief(user):
    """科主任（含副主任）。"""
    return is_staff(user) and (user.job_title or "") in CHIEF_TITLES


# 是不是科助
# 功能 A-31、A-32、A-33、A-42、C-11、F-01、F-02、F-03、F-17、F-19、F-20、F-21｜共用程式
# 功能 F-23、F-24、F-25、F-29、S-15｜共用程式
def is_assistant(user):
    return is_staff(user) and (user.job_title or "") in ASSISTANT_TITLES


def staff_label(user):
    """畫面上的稱呼：科主任（副主任標明）、科助、其他職稱照原樣。"""
    title = (user.job_title or "") if user else ""
    if title == "主任":
        return "科主任"
    if title == "副主任":
        return "科主任（副主任）"
    if title == "代理主任":
        return "科主任（代理）"
    return title or "科辦"
