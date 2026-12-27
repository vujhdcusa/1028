"""2026-12-28 大測試剩下的小瑕疵（代號 nitE）：疲累、低視力使用者找到的字太小、對比不足、可點處太小。

只改各頁自己的樣板或專屬樣式檔；這裡檢查樣式規則有寫進去，顏色用 WCAG 公式算對比（門檻 4.5）。
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _lum(rgb):
    parts = [v / 255 for v in rgb]
    parts = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(a, b):
    x, y = _lum(a), _lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def hex_rgb(text):
    text = text.lstrip("#")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, share):
    """color-mix(in srgb, a share%, b)"""
    return tuple(a[i] * share + b[i] * (1 - share) for i in range(3))


def test_e08_public_pages_muted_text_contrast():
    """E-08：登入頁、首頁、隱私頁的輔助字在米色底 #f3efe6 上要 4.5 以上；首頁深色底 #131821 也要。"""
    paper = hex_rgb("f3efe6")
    login = read("app/static/css/login-pages.css")
    found = re.search(r'\nbody\[data-page="login"\] \{ --muted: (#[0-9a-f]{6}); \}', login)
    assert found and contrast(hex_rgb(found.group(1)), paper) >= 4.5
    assert '[data-page="login"] .field small { font-size: .875rem; }' in login  # 「學生填學號」原本 12px
    home = read("app/static/css/home-film.css")
    assert '\n[data-page="public-home"] { --muted: var(--ph-soft); }' in home
    light = re.search(r'\[data-page="public-home"\] \{\s*--ph-paper: #f3efe6;[^}]*--ph-soft: (#[0-9a-f]{6})', home)
    dark = re.search(r'html\[data-pub-theme="dark"\] \[data-page="public-home"\] \{ --ph-paper: (#[0-9a-f]{6});[^}]*--ph-soft: (#[0-9a-f]{6})', home)
    assert contrast(hex_rgb(light.group(1)), paper) >= 4.5
    assert contrast(hex_rgb(dark.group(2)), hex_rgb(dark.group(1))) >= 4.5
    privacy = read("app/templates/privacy.html")
    found = re.search(r'html:not\(\[data-theme="dark"\]\) body\[data-page="privacy"\] \{ --muted: (#[0-9a-f]{6}); \}', privacy)
    assert found and contrast(hex_rgb(found.group(1)), paper) >= 4.5


def test_e15_gap_brick_state_text_darker_than_fill():
    """E-15：還沒達成的積木，「還差 N」的字在 30% 填滿色上要 4.5 以上（顏色是畫面上量到的，淺色、深色各一組）。"""
    css = read("app/static/css/student-v2/graduation.css")
    assert ".gb-brick:not(.gb-brick--done):not(.gb-brick--wait) .gb-brick__state { color: color-mix(in srgb, var(--c) 60%, var(--ink)); }" in css
    for warn, ink, card in (((138, 78, 16), (43, 38, 34), (248, 244, 238)), ((226, 168, 101), (236, 227, 214), (40, 35, 30))):
        fill = mix(warn, card, 0.30)
        assert contrast(warn, fill) < 4.5                      # 原本不夠
        assert contrast(mix(warn, ink, 0.60), fill) >= 4.5     # 改完夠了


def test_e19_roster_gap_cell_shows_word_not_only_dot():
    """E-19：缺漏表的格子直接寫「缺」，不是只有紅點。"""
    html = read("app/templates/teacher_roster.html")
    assert '<span class="gap-dot" aria-hidden="true" data-gap-dot="{{ key }}">缺</span>' in html
    rule = re.search(r'\[data-page="teacher-roster"\] \.gap-dot \{([^}]*)\}', html).group(1)
    assert "border-radius: 50%" not in rule and "font-size: .875rem" in rule
    assert "寫「缺」的格子代表這一類還沒有任何資料" in html


def test_e20_calendar_past_events_not_translucent_and_chip_13px():
    """E-20：過去的行程用灰字不半透明；電腦寬度格子內文字 13px（.8125rem）。"""
    css = read("app/static/css/student-schedule-month.css")
    assert ".smonth__cell.is-past .smonth__chip { color: var(--soft); filter: grayscale(.6); }" in css
    assert ".smonth__chip.is-past { color: var(--soft); }" in css
    for old in (".smonth__cell.is-past .smonth__chip { opacity", ".smonth__chip.is-past { opacity: .8", ".smonth__agenda-list li.is-past { opacity"):
        assert old not in css
    assert "html body .smonth .smonth__chip, html body .smonth .smonth__more { font-size: .8125rem; }" in css


def test_e23_admission_todo_link_darker_and_taller():
    """E-23：升學統計的紅字連結加深，點擊範圍上下各多 .75rem（21px → 45px）。"""
    html = read("app/templates/admission_results_stats.html")
    rule = re.search(r"\.work-shell a\.ars-todo \{([^}]*)\}", html).group(1)
    assert "color: color-mix(in srgb, var(--danger) 82%, var(--ink))" in rule
    assert "padding-block: .75rem" in rule and "margin-block: -.75rem" in rule
    danger, ink, panel = (194, 65, 45), (43, 38, 34), (246, 241, 235)
    assert contrast(mix(danger, ink, 0.82), panel) >= 4.5


def test_e26_ai_overview_small_text_14px_and_agent_explained():
    """E-26：AI 總覽的小字至少 .875rem（14px）；第一段說明 Agent 是什麼。"""
    css = read("app/static/css/admin-ai-overview.css")
    sizes = [float(v) for v in re.findall(r"font-size: (0?\.\d+)rem", css)]
    assert sizes and min(sizes) >= 0.875
    # data-no-tip：不加的話會被全站的「?」收起來，畫面上看不到
    assert 'data-no-tip data-agent-plain>名稱裡的「Agent」是指會照規則自己一步一步做事的 AI 程式' in read("app/templates/admin_ai_overview.html")


def test_e25_code_locator_toggle_has_visible_words():
    """E-25：管理員左下角的圓點旁邊有「程式位置」四個字；側欄收合或放右邊時沒有位置，維持圓點。"""
    css = read("app/static/css/code-locator.css")
    assert 'html:not([data-sidebar="collapsed"]):not([data-sidebar-side="right"]) .code-loc__toggle::after { content: "程式位置"; }' in css
