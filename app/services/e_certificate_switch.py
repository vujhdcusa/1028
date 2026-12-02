"""電子獎狀顯示開關：2026-11-30 起預設開啟（原本預設關閉），系統管理員可在「系統設定 → 功能開關」打開。

2026-11-25 起與雙重驗證開關共用 app/services/feature_switches.py；這裡保留舊名稱給既有程式與測試用。
程式、資料表與既有獎狀資料都保留；關閉時只是隱藏入口。每次切換都記入操作紀錄。
"""
from app.services import feature_switches

NAME = "e_certificate"
KEY = feature_switches.SWITCHES[NAME]["key"]


# 讀寫的資料表：系統設定
# 功能 C-16、C-17、C-27、F-17｜共用程式
def is_enabled():
    """目前是否顯示電子獎狀入口；資料表或資料有問題時一律當作關閉。"""
    return feature_switches.is_enabled(NAME)


# 讀寫的資料表：操作稽核紀錄、系統設定
def save(enabled, user):
    """儲存開關並寫入操作紀錄；呼叫端負責 commit。"""
    return feature_switches.save(NAME, enabled, user)
