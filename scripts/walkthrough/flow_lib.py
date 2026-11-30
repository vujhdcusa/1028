"""真人流程共用：每一步記做了什麼、花幾秒、停在哪、畫面回饋、截圖；找不到就記「卡住」。"""
import json, os, re, time
from pathlib import Path
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")

FB = r"""() => {
  const pick = sel => [...document.querySelectorAll(sel)].filter(e => e.getBoundingClientRect().width > 0 && (e.innerText || '').trim()).map(e => e.innerText.trim().replace(/\s+/g, ' ').slice(0, 90));
  const body = document.body.innerText || '';
  return {flash: pick('.flash-stack p, .flash').slice(0, 3), status: pick('[role=status]:not(.flash-stack), [role=alert], .alert, .toast, .form-error, .field-error').slice(0, 3),
          h1: (document.querySelector('h1')?.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 30),
          err: /Internal Server Error|Bad Request|Method Not Allowed|Traceback|CSRF/.test(body)};
}"""


class Flow:
    def __init__(self, page, base, out, name):
        self.p, self.base, self.out, self.name = page, base, Path(out), name
        self.steps, self.n = [], 0
        self.out.mkdir(parents=True, exist_ok=True)
        self.dialogs = []
        page.on("dialog", lambda d: (self.dialogs.append(d.message[:100]), d.accept()))

    def log(self, what, t0, ok=True, note=""):
        self.n += 1
        try:
            fb = self.p.evaluate(FB)
        except Exception:
            fb = {}
        shot = self.out / f"{self.name}_{self.n:02d}.png"
        try:
            self.p.screenshot(path=str(shot))
        except Exception:
            shot = ""
        rec = {"n": self.n, "what": what, "ok": ok, "secs": round(time.time() - t0, 1), "url": self.p.url.replace(self.base, "")[:90],
               "fb": fb, "dialogs": list(self.dialogs), "note": note, "shot": str(shot)}
        self.dialogs.clear()
        self.steps.append(rec)
        print(f"{self.name} {self.n:02d} {'✓' if ok else '✗'} {what} ({rec['secs']}s) → {rec['url']} {fb.get('flash') or fb.get('status') or ''} {note}", flush=True)
        return rec

    def go(self, path, what=None):
        t0 = time.time(); self.p.goto(self.base + path, wait_until="load"); self.p.wait_for_timeout(400)
        return self.log(what or f"打開 {path}", t0)

    def click(self, text, what=None, exact=False, within=None, nav=None, wait=600):
        """用看得到的文字點按鈕或連結（像真人）。"""
        t0 = time.time()
        root = self.p.locator(within) if within else self.p
        cands = root.get_by_role("button", name=text, exact=exact).filter(visible=True)
        if cands.count() == 0:
            cands = root.get_by_role("link", name=text, exact=exact).filter(visible=True)
        if cands.count() == 0:
            cands = root.get_by_text(text, exact=exact).filter(visible=True)
        if cands.count() == 0:
            return self.log(what or f"點「{text}」", t0, ok=False, note="找不到這個按鈕或連結（卡住）")
        try:
            if nav:
                with self.p.expect_navigation(timeout=nav * 1000, wait_until="load"):
                    cands.first.click(timeout=5000)
            else:
                cands.first.click(timeout=5000)
            self.p.wait_for_timeout(wait)
            return self.log(what or f"點「{text}」", t0)
        except Exception as exc:
            return self.log(what or f"點「{text}」", t0, ok=False, note="點了沒反應或逾時：" + str(exc).split("\n")[0][:80])

    def fill(self, label, value, what=None):
        t0 = time.time()
        loc = self.p.get_by_label(label).filter(visible=True)
        if loc.count() == 0:
            loc = self.p.get_by_placeholder(label).filter(visible=True)
        if loc.count() == 0:
            return self.log(what or f"填「{label}」", t0, ok=False, note="找不到這個欄位")
        try:
            el = loc.first
            if el.evaluate("e => e.tagName") == "SELECT":
                el.select_option(index=1)
            else:
                el.fill(value)
            return self.log(what or f"填「{label}」", t0)
        except Exception as exc:
            return self.log(what or f"填「{label}」", t0, ok=False, note=str(exc).split("\n")[0][:80])

    def note(self, what, note):
        return self.log(what, time.time(), note=note)

    def save(self):
        (self.out / f"{self.name}.json").write_text(json.dumps(self.steps, ensure_ascii=False, indent=1), encoding="utf-8")


def login(page, base, user, portal):
    page.goto(base + portal); tok = page.locator("input[name=csrf_token]").first.get_attribute("value")
    page.request.post(base + portal, form={"username": user, "password": "demo1234", "csrf_token": tok or ""})
