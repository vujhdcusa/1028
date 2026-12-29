"""「入口藏起來」分析：每個 GET 頁面（排除下載、API、檔案）在走查時有沒有看得到的入口。
入口分級：側欄／頂端列／底部列（nav）＞首頁或主線頁第一屏＞只在深層頁面才有＞完全沒看到連結。
"""
import json, re, sys
from collections import defaultdict
from pathlib import Path

S = Path(sys.argv[1]); audit = Path(sys.argv[2])
routes = json.loads((S / "routes.json").read_text(encoding="utf-8"))
rows = json.loads((audit / "report.json").read_text(encoding="utf-8"))["rows"]
disc = json.loads((audit / "discovery.json").read_text(encoding="utf-8"))
SKIP = re.compile(r"download|export|/api/|\.json|\.ics|/files?/|upload|/uploads|preview|image|thumb|photo|avatar|healthz|/auth/|logout|/static|/raw|/pdf|/docx|/zip|/feed|/callback|/verify|/manifest|/sw\.js|/service-worker|favicon|robots|/qr|/stream|/poll|/status|/token|/webauthn|/passkey|/print|/delete|/remove|/file|/attachment|/search/suggest|/ping|/csv|/xlsx|/tile|/geo", re.I)
pat = []
for r in routes:
    rule = r["rule"]
    if SKIP.search(rule):
        continue
    rx = "^" + re.sub(r"<(?:[^:>]+:)?[^>]+>", r"[^/]+", re.escape(rule).replace(r"\<", "<").replace(r"\>", ">").replace(r"\:", ":")) + "$"
    pat.append((rule, r["ep"], re.compile(rx)))

best = {}  # rule -> (等級, 例子)
RANK = {"nav": 0, "home_fold": 1, "page": 2}
homes = ("/student/dashboard", "/teacher/dashboard", "/staff/dashboard", "/admin", "/")
for r in rows:
    if r.get("width") != 1280 or "links" not in r:
        continue
    for ln in r["links"]:
        path = ln["p"].split("?")[0].split("#")[0]
        lvl = "nav" if ln["nav"] else ("home_fold" if r["path"].split("?")[0] in homes and ln["fold"] else "page")
        for rule, ep, rx in pat:
            if rx.match(path):
                cur = best.get(rule)
                if cur is None or RANK[lvl] < RANK[cur[0]]:
                    best[rule] = (lvl, f"{r['role']} {r['path'][:40]}「{ln['t']}」")
                break
visited = {d["path"].split("?")[0] for d in disc}
L = ["# 入口檢查", "", f"可開的頁面規則 {len(pat)} 條（已排除下載、API、檔案、預覽）。", ""]
groups = defaultdict(list)
for rule, ep, rx in pat:
    if rule in best:
        groups[best[rule][0]].append((rule, ep, best[rule][1]))
    else:
        groups["none"].append((rule, ep, "走查時沒看到任何連結" + ("（但從網址有開到）" if any(rx.match(v) for v in visited) else "")))
names = {"nav": "側欄／頂端列／底部列有入口", "home_fold": "首頁第一屏有入口", "page": "只在其他頁面裡才有入口（要再看是不是主線頁）", "none": "完全沒看到入口"}
for k in ("none", "page", "home_fold", "nav"):
    L += [f"## {names[k]}（{len(groups[k])}）", "", "| 網址規則 | 程式 | 第一個看到的入口 |", "| --- | --- | --- |"]
    for rule, ep, ex in sorted(groups[k]):
        L.append(f"| `{rule}` | `{ep}` | {ex} |")
    L.append("")
(audit / "入口檢查.md").write_text("\n".join(L), encoding="utf-8")
print({k: len(v) for k, v in groups.items()})
