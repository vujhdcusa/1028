"""共用小助手視窗：角色保持一致，對話介面仍使用原送出路徑。"""
import pytest
from tests.test_assistant import app

@pytest.mark.parametrize('name,path', [('stu','/student/learning-profile'), ('teacher','/teacher/dashboard')])
def test_student_and_teacher_receive_accessible_dialog_controls(app, name, path):
    client=app.test_client()
    client.post('/login',data={'username':name,'password':'pw'})
    page=client.get(path).get_data(as_text=True)
    assert page.count('id="assistant-panel"') == 1
    assert 'role="dialog" aria-modal="true"' in page
    assert 'data-assistant-reset' in page and 'data-assistant-expand' in page
    assert 'js/assistant-window.js' in page
    assert 'data-assistant-form' in page and 'maxlength="1500"' in page


def test_launcher_is_placed_again_after_the_mobile_tabbar_appears():
    """P-07：手機底部分頁列由 student-v2.js 稍後才插入；小助手入口要在分頁列出現後重新量位置，不能蓋住第五個分頁。"""
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "app/static/js/assistant-window.js").read_text(encoding="utf-8")
    assert "MutationObserver" in js and "sv2-tabbar" in js.split("MutationObserver", 1)[1]
    assert "addEventListener('load'" in js or 'addEventListener("load"' in js


def test_home_title_stays_above_the_desk_on_phones():
    """P-08：手機首頁標題進場動畫（往上滑 18px）會讓標題下緣被紙張桌面蓋住；標題改只淡入、疊在桌面之上並留間距。"""
    from pathlib import Path
    css = (Path(__file__).resolve().parent.parent / "app/static/css/student-v2/home-desk.css").read_text(encoding="utf-8")
    block = css[css.index(".journey-home .today > .route-map__title"):]
    block = block[:block.index("}")]
    assert "position: relative" in block and "z-index" in block
    assert "animation: home-title-in" in block and "margin-bottom" in block
    assert "@keyframes home-title-in { from { opacity: 0; } to { opacity: 1; } }" in css
