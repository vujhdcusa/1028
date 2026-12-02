"""A4 備審預覽與 Word 匯出共用的版型。"""


def _layout(name, description, motif, body, interior, accent, panel, *, light_heading=False):
    return {
        "name": name, "description": description, "motif": motif, "body": body, "interior": interior,
        "accent": accent, "panel_fill": panel,
        "heading_fill": panel if light_heading else accent,
        "heading_ink": accent if light_heading else "FFFFFF",
    }

DEFAULT = "classic"
LAYOUTS = {
    "classic": {"name": "正式簡潔", "description": "沿用原有標楷體排版。"},
    "structured": {"name": "深藍側欄", "description": "頂部章名橫跨全頁，簡歷側欄獨立放基本資料。",
                   "heading_fill": "193451", "heading_ink": "FFFFFF", "panel_fill": "E8EFF8", "interior": "sidebar"},
    "accent": {"name": "墨綠色塊", "description": "全寬卡片逐項垂直堆疊，適合內容較長的資料。",
               "heading_fill": "126758", "heading_ink": "FFFFFF", "panel_fill": "EAF4EE", "interior": "cards"},
    "editorial": {"name": "暖橙雙欄", "description": "等寬雙欄，目錄與讀書計畫左右均分。",
                  "heading_fill": "FBE6D5", "heading_ink": "783B20", "panel_fill": "FFF3E9", "interior": "columns"},
    "ink": _layout("霧藍細線", "目錄以三欄表格呈現，讀書計畫為留白單欄。", "rule", "plain", "index",
                   "234765", "DDE9F3", light_heading=True),
    "pine": _layout("松林框頁", "目錄和簡歷分成同大小的方框，每列放兩格。", "frame", "plain", "cards",
                    "355440", "E4EDE4", light_heading=True),
    "plum": _layout("酒紅書封", "白底配淡玫瑰書名帶，目錄沿中間軸線左右交錯。", "jacket", "ruled", "index",
                    "743B4D", "F5ECEF", light_heading=True),
    "clay": _layout("陶紅對頁", "目錄和讀書計畫先放全寬首項，再排左寬右窄雙欄。", "split", "columns", "columns",
                    "AD5438", "F8E5DD"),
    "ocean": _layout("海青章頁", "章名與基本資料在右側窄欄，正文留在左側。",
                     "band", "sidebar", "sidebar",
                     "154D62", "E1EFF2"),
    "linen": _layout("亞麻書冊", "目錄與讀書計畫集中在頁中央，簡歷首項跨欄。", "folio", "blocks", "cards",
                     "625032", "F1E9D6", light_heading=True),
    "graphite": _layout("石墨簡報", "目錄每列三張章節卡，簡歷以兩欄摘要呈現。", "step", "plain", "index",
                        "303C4B", "E5E9EE", light_heading=True),
    "indigo": _layout("靛青條帶", "章名固定在左欄，右欄用條帶分隔內容。", "rail", "blocks", "sidebar",
                      "364979", "E6EBF7"),
}


# 這份自傳選的版面樣式（沒選就用預設）
# 功能 S-53、S-59、S-60、S-63、S-66、S-67、S-69、T-18、T-19｜共用程式
def selected(draft):
    key = draft.content_json.get("autobiography_layout") if draft else None
    return key if key in LAYOUTS else DEFAULT
