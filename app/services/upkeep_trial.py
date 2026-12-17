"""規則檔存檔前的試跑（2026-12-17 使用者）：用還沒存的內容跑一次，只把結果顯示出來，不寫進任何資料。

- 讀簡章的規則：貼一段簡章文字，真的問一次 AI。不核對、不存候選，只看 AI 照新規則會怎麼答。
- 小助手的文件：打一個問題，看會不會找到這份文件的哪一段（不用 AI）。
- 自己決定步驟的 Agent（找簡章、官方來源巡查）沒辦法只貼一段文字試，存檔後派它查一所學校。
"""
from app.services import upkeep_files

TOOL_AGENTS = ("find-brochure", "source-patrol")
MAX_SAMPLE = 12_000


def mode(kind, name):
    """這份可以怎麼試：ai 貼簡章文字／ask 打問題／None 不能試。"""
    if kind == "skill":
        return None if name in TOOL_AGENTS else "ai"
    return "ask" if kind == "doc" else None


def _question(name, sample):
    """(送給 AI 的文字, 回答格式)；和正式執行用同一支程式組，才看得出真正的效果。"""
    from app.services import admission_agent_service as joint
    from app.services import admission_channel_agents as channels
    from app.services import admission_forms_agent as forms
    from app.services import admission_score_reader as scores
    from app.models import AdmissionProgram

    if name == "extract-joint-brochure":
        return joint._extract_prompt(["資訊管理"], sample), joint.EXTRACT_SCHEMA
    if name == "required-forms-agent":
        program = AdmissionProgram(program_code="000000", school_name="試跑的學校", department_name="資訊管理系")
        return forms._prompt([program], [sample]), forms.SCHEMA
    if name == "read-total-scoring":
        return scores.prompt("試跑的學校", "招生管道", ["資訊管理系"], [sample], (1,)), scores.SCHEMA
    channel = next((key for key, row in channels.CHANNELS.items() if row["skill"] == name), next(iter(channels.CHANNELS)))
    return channels._prompt("試跑的學校", channel, "這個", f"【PDF 第 1 頁】\n{sample}", []), channels.OPEN_SCHEMA


def run_ai(name, content, sample, generate=None):
    """回傳 (AI 的回答, 用哪一家 AI)。"""
    from app.services import ai_gateway
    sample = (sample or "").strip()
    if not 50 <= len(sample) <= MAX_SAMPLE:
        raise upkeep_files.UpkeepError(f"試跑的簡章文字要 50～{MAX_SAMPLE:,} 個字")
    with upkeep_files.draft("skill", name, upkeep_files.clean(content)):
        prompt, schema = _question(name, sample)
    generate = generate or (lambda text, shape: ai_gateway.generate_json(text, shape, feature="admission_agent"))
    return generate(prompt, schema)


def ask(name, content, question):
    """回傳 [(段落標題, 節錄, 是不是這份文件)]。"""
    from app.services import knowledge_service
    question = (question or "").strip()[:100]
    if len(question) < 2:
        raise upkeep_files.UpkeepError("請打一個學生會問的問題")
    content = upkeep_files.clean(content)
    with upkeep_files.draft("doc", name, content):
        found = knowledge_service.search(question)
    title = upkeep_files.title_of("doc", name, content)
    return [(row["heading"] or row["title"], row["text"][:200], row["title"] == title) for row in found]
