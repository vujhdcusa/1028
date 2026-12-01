"""12-02：自傳 A4 上打字，每按一個鍵畫面跳走（實測 547～1094px）。
原因是 a4-fit.js 重算頁高時先清空每張紙的高度，捲動位置被往上夾；頁面又設了平滑捲動，捲回去要用 instant。
瀏覽器實測（375／768／1280，張小華，6 個欄位各連打 5 字）修正後位移都是 0；這裡只守住程式不被改回去。"""
from pathlib import Path

SOURCE = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "a4-fit.js").read_text(encoding="utf-8")


def test_refit_restores_scroll_instantly_after_filling_pages():
    refit = SOURCE[SOURCE.index("function refit()"):SOURCE.index("function schedule()")]
    assert refit.index("window.scrollY") < refit.index("fillPages()")          # 先記住位置
    assert 'behavior: "instant"' in refit                                    # 捲回去不能用平滑捲動
    assert "setTimeout(refit" in SOURCE                                       # 打字時走的是 refit
