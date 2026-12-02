"""自傳寫作輔助（2026-11-25 使用者決定：先改自傳生成）。不呼叫 AI，全部用固定規則：

1. 待補空格：材料不夠的地方，草稿留【請補：…】，不准用空話補滿。這裡負責數空格，
   給學生頁（送審前提醒）與導師頁（還有 N 處待補）共用。舊草稿的「（請補上…）」也算。
2. 套話檢查：用固定詞表比對，被標出來的句子在自傳頁用黃底提示學生改寫。詞表要改只改 CLICHES。
"""
import re

# 【請補：是哪一次？卡在哪裡？】；舊版草稿用的「（請補上：題目）」一起算
BLANK_RE = re.compile(r"【請補[:：]?[^】]*】|（請補上[^）]*）")


# 找出自傳文字裡還沒填的空格（例如【　】）
# 功能 S-66、S-67｜共用程式
def blanks(text):
    return BLANK_RE.findall(text or "")


# 功能 S-66、S-67｜共用程式
def count_blanks(content):
    """一份草稿（content_json，或直接給段落清單）裡還有幾處待補。"""
    paragraphs = content.get("paragraphs", []) if isinstance(content, dict) else (content or [])
    return sum(len(blanks(p.get("text", ""))) for p in paragraphs)


# 自傳常見套話：審查老師一眼看得出是範本或 AI 寫的。只放「幾乎不會出現在具體敘述裡」的說法，避免誤標。
CLICHES = (
    "從小就對", "從小我就", "濃厚的興趣", "濃厚興趣", "深深吸引", "深深地吸引",
    "讓我學會了", "讓我明白了", "讓我體會到", "的重要性", "團隊合作的重要",
    "在這個過程中", "在過程中我學到", "透過這次經驗", "透過這個經驗", "這段經驗讓我",
    "秉持", "抱持著", "期許自己", "獲益良多", "受益匪淺", "終身受用", "寶貴的經驗", "難能可貴",
    "一步一腳印", "精益求精", "不斷精進", "持續精進", "自我提升", "學以致用", "貢獻所學",
    "盡一份心力", "回饋社會", "培養了我", "奠定了", "良好的基礎", "堅定了我", "熱忱",
    "積極主動", "認真負責", "樂於學習", "綜上所述", "總而言之", "成為一名優秀的",
)
_NOT_ONLY = re.compile(r"不僅[^。！？]{0,30}更")
_SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]?")


def cliche_hits(text):
    """回傳 [{"sentence": 整句, "phrase": 套到的詞}]，一句只回報一次。"""
    hits = []
    for sentence in _SENTENCE.findall(text or ""):
        sentence = sentence.strip()
        if not sentence or BLANK_RE.fullmatch(sentence):
            continue
        phrase = next((p for p in CLICHES if p in sentence), None)
        if not phrase and _NOT_ONLY.search(sentence):
            phrase = "不僅…更…"
        if phrase:
            hits.append({"sentence": sentence, "phrase": phrase})
    return hits
