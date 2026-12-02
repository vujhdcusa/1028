"""「AI 會用到的資料」：把送給 AI 的事實（build_facts）依類別整理成學生看得懂的清單。

只讀學生本人的資料，不多送任何東西給 AI；清單只顯示給學生本人看。
類別順序：成績、證照，再來是各類經歷（照 journey_service.CATEGORY_LABELS 的順序）。
"""
from types import SimpleNamespace

from flask import url_for

from app.models import CredentialRecord, LearningCourseRecord, Portfolio
from app.services import autobiography_service
from app.services.ai_privacy import outbound_payload
from app.services.journey_service import CATEGORY_LABELS

# 還沒選校系時，沒有「簡章必備」的例外，只套用學生自己標的「不放進備審」
_NO_PROGRAM = SimpleNamespace(items=[])


def _lookup(student, items):
    """依 evidence_id 取回本人的紀錄；別人的紀錄一律查不到。"""
    wanted = {"course": [], "credential": [], "portfolio": []}
    for item in items:
        kind, _, raw = str(item.get("evidence_id", "")).partition(":")
        if kind in wanted and raw.isdigit():
            wanted[kind].append(int(raw))
    models = {"course": LearningCourseRecord, "credential": CredentialRecord, "portfolio": Portfolio}
    found = {}
    for kind, ids in wanted.items():
        if not ids:
            continue
        model = models[kind]
        for record in model.query.filter(model.id.in_(ids), model.student_id == student.id):
            found[f"{kind}:{record.id}"] = record
    return found


OMITTED = "[已省略敏感內容]"


# 功能 S-19、S-66、S-67｜共用程式
def is_sensitive(text):
    """和送給 AI 前的遮蔽用同一個規則：含缺曠、請假、遲到這類字樣的整段會被換成 [已省略敏感內容]。"""
    return outbound_payload(text) == OMITTED


def _describe(item, record):
    """回傳 (類別代號, 類別名稱, 名稱, 編輯連結)。"""
    kind = item.get("evidence_type")
    if kind == "course":
        name = record.course_name if record else autobiography_service.fact_short(item["text"])
        return "course", "成績", name, url_for("student.learning_profile")
    if kind == "credential":
        name = record.credential_name if record else autobiography_service.fact_short(item["text"])
        return "credential", "證照", name, url_for("student.learning_profile_credentials")
    category = record.category if record else None
    label = CATEGORY_LABELS.get(category) or item["text"].split("：", 1)[0]
    name = record.title if record else autobiography_service.fact_short(item["text"])
    edit = url_for("student.portfolio_edit", portfolio_id=record.id) if record else url_for("student.portfolio_list")
    return f"portfolio:{category or label}", label, name, edit


# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程成果
# 功能 S-19、S-66、S-67｜共用程式
def overview(student, program=None, items=None):
    """整理成 {"total", "groups": [{"key", "label", "count", "items": [{"name", "detail", "edit_url"}]}]}。

    items 沒給就用 build_facts(student, program)；program 是 None 時列出全部已確認、沒標「不放備審」的資料。
    """
    if items is None:
        items = autobiography_service.build_facts(student, program or _NO_PROGRAM)["items"]
    records = _lookup(student, items)
    groups = {}
    for item in items:
        key, label, name, edit_url = _describe(item, records.get(item.get("evidence_id")))
        group = groups.setdefault(key, {"key": key, "label": label, "rows": []})
        group["rows"].append({"name": name, "detail": item["text"], "edit_url": edit_url,
                              "skipped": is_sensitive(item["text"])})
    order = ["course", "credential"] + [f"portfolio:{key}" for key in CATEGORY_LABELS]
    ordered = sorted(groups.values(), key=lambda g: order.index(g["key"]) if g["key"] in order else len(order))
    for group in ordered:
        group["count"] = sum(1 for row in group["rows"] if not row["skipped"])
        group["skipped"] = len(group["rows"]) - group["count"]
    skipped = sum(group["skipped"] for group in ordered)
    return {"total": len(items) - skipped, "skipped": skipped, "groups": ordered}


# 功能 S-66、S-67｜共用程式
def modal_payload(data):
    """放進頁面給「AI 分析中」視窗用：只有類別、筆數與名稱，不含內容與連結；會被略過的敏感資料不列。"""
    return {"total": data["total"], "skipped": data["skipped"],
            "groups": [{"label": g["label"], "count": g["count"],
                        "names": [i["name"] for i in g["rows"] if not i["skipped"]]}
                       for g in data["groups"] if g["count"]]}
