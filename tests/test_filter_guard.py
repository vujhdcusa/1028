"""篩選條件矛盾時的伺服器保底與班級排序（2026-12-02）。僅為測試資料。"""
from app.services.filter_guard import class_grade_order, reconcile


def test_reconcile_resets_value_not_in_parent():
    assert reconcile("五資一孝", {"五資五孝", "五資五忠"}, label="班級", parent_text="專五") == (
        "", "班級已改回「全部」：「五資一孝」不在「專五」裡。")
    assert reconcile("五資五孝", {"五資五孝"}, label="班級") == ("五資五孝", None)
    assert reconcile("五資一孝", None, label="班級") == ("五資一孝", None)   # 上層沒選不檢查
    assert reconcile("", {"x"}, label="班級") == ("", None)


def test_class_order_follows_grade_digits():
    names = ["五資一孝", "五資三孝", "五資二孝", "延畢生（不掛班）", "五資五孝", "五資四孝"]
    assert sorted(names, key=class_grade_order) == ["五資一孝", "五資二孝", "五資三孝", "五資四孝", "五資五孝", "延畢生（不掛班）"]


def test_cascade_script_is_loaded_on_every_page():
    from pathlib import Path
    base = (Path(__file__).resolve().parents[1] / "app" / "templates" / "base.html").read_text(encoding="utf-8")
    assert "js/filter-cascade.js" in base
