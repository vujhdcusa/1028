"""G2、G-F4：掃描 app/ 底下直接呼叫 AI 的「函式」，每一個都要登記在 ai_catalog 的 calls。

比對單位是「檔案:函式名稱」。同一個檔案裡新增別的 AI 呼叫、或有人偷偷新增沒登記的 AI 功能，這裡會失敗。
會抓的呼叫：generate_json、gemini_client.chat、search_web、AiDecider、ollama_client.*。
"""
import ast
from pathlib import Path

from app.services import ai_catalog

ROOT = Path(__file__).resolve().parents[1]
SKIP = set(ai_catalog.DEFINERS) | {"app/services/ai_catalog.py"}  # 定義或轉接 AI 的檔案、清單檔本身
DIRECT = {"generate_json", "search_web", "AiDecider"}


def call_points(source):
    """原始碼裡每一個直接呼叫 AI 的函式（含類別與巢狀函式的完整名稱，例如 AiDecider.__call__）。"""
    found = set()

    def visit(node, stack):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            stack = stack + [node.name]
        hit = False
        if isinstance(node, ast.Attribute):
            if node.attr in DIRECT:
                hit = True
            elif isinstance(node.value, ast.Name) and (
                    (node.value.id == "gemini_client" and node.attr == "chat") or node.value.id == "ollama_client"):
                hit = True
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in DIRECT:
            hit = True
        if hit:
            found.add(".".join(stack) or "<module>")
        for child in ast.iter_child_nodes(node):
            visit(child, stack)

    visit(ast.parse(source), [])
    return found


def scan():
    points = set()
    for path in sorted((ROOT / "app").rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel in SKIP:
            continue
        for name in call_points(path.read_text(encoding="utf-8-sig")):
            points.add(f"{rel}:{name}")
    return points


def test_every_ai_call_point_is_in_catalog():
    points = scan()
    assert len(points) >= 15  # 掃描本身有效
    missing = sorted(points - ai_catalog.all_calls())
    assert not missing, f"這些函式直接呼叫 AI，但沒有登記到 app/services/ai_catalog.py 的 calls：{missing}"


def test_catalog_calls_are_real_not_stale():
    stale = sorted(ai_catalog.all_calls() - scan())
    assert not stale, f"清單登記了但程式裡已經找不到的呼叫點：{stale}"


def test_a_new_call_in_an_already_listed_file_is_caught():
    """同一個檔案裡新增別的 AI 呼叫，不能因為「這個檔案已經列過」就放過。"""
    rel = "app/services/autobiography_service.py"
    source = (ROOT / rel).read_text(encoding="utf-8-sig") + (
        "\n\ndef sneaky_new_feature(prompt):\n    return gemini_client.chat([], [], prompt)\n"
        "\n\ndef another(prompt):\n    return ai_gateway.generate_json(prompt, {})\n"
        "\n\ndef searcher(q):\n    return search_web(q)\n")
    new_points = {f"{rel}:{name}" for name in call_points(source)} - ai_catalog.all_calls()
    assert new_points == {f"{rel}:sneaky_new_feature", f"{rel}:another", f"{rel}:searcher"}


def test_catalog_modules_exist_and_keys_unique():
    for item in ai_catalog.ITEMS:
        for rel in item["modules"]:
            assert (ROOT / rel).is_file(), rel
        for call in item["calls"]:
            assert call.split(":")[0] in item["modules"], f"{call} 的檔案沒有列在 {item['key']} 的 modules"
    keys = [item["key"] for item in ai_catalog.ITEMS]
    assert len(keys) == len(set(keys))
    assert {item["group"] for item in ai_catalog.ITEMS} <= {code for code, _ in ai_catalog.GROUPS}


def test_catalog_has_required_features():
    names = "".join(item["name"] for item in ai_catalog.ITEMS)
    for word in ("自傳草稿", "自傳小助手", "小助手聊天", "實習與學習檔案", "專題作品", "獎懲紀錄", "學期檢視", "畢業規定",
                 "導師班級", "實習履歷自傳", "簡章", "巡檢", "資安檢查", "升學 Agent"):
        assert word in names, word


def test_ocr_is_not_an_ai_call_site():
    """OCR 是本機文字辨識，不是 AI：不在清單裡，也不算呼叫點。"""
    for item in ai_catalog.ITEMS:
        assert "ocr" not in item["key"].lower()
        assert not any("ocr" in rel.lower() for rel in item["modules"])
    assert not any("ocr" in point.lower() for point in scan())
