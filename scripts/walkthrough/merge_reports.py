"""把各身分的 report.json、discovery.json 合成一份（頁碼加身分前綴，避免撞號）。"""
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
rows, issues, disc = [], [], []
PFX = {"public": "G", "student": "S", "teacher": "T", "chief": "C", "staff": "A", "admin": "M"}
for role, pfx in PFX.items():
    d = root / role
    if not (d / "report.json").exists():
        print("缺", role); continue
    rep = json.loads((d / "report.json").read_text(encoding="utf-8"))
    for r in rep["rows"]:
        r["pid0"] = r["pid"]; r["pid"] = pfx + r["pid"][1:]; r["dir"] = role; rows.append(r)
    for it in rep["issues"]:
        it["pid"] = pfx + it["pid"][1:] if it["pid"].startswith("P") else it["pid"]; it["dir"] = role; issues.append(it)
    if (d / "discovery.json").exists():
        disc += json.loads((d / "discovery.json").read_text(encoding="utf-8"))
(root / "report.json").write_text(json.dumps({"rows": rows, "issues": issues}, ensure_ascii=False, indent=1), encoding="utf-8")
(root / "discovery.json").write_text(json.dumps(disc, ensure_ascii=False, indent=1), encoding="utf-8")
pages = {(r["role"], r["path"]) for r in rows}
print(f"頁 {len(pages)}、截圖 {sum(1 for r in rows if 'shot' in r)}、待確認 {len(issues)}")
