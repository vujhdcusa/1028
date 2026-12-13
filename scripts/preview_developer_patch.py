"""預覽、確認套用或還原學生登入歡迎標題。"""

import argparse
from difflib import unified_diff
from hashlib import sha256
from html import escape, unescape
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = "app/templates/login.html"
ORIGINAL = "<h1>歡迎回來。<br>上次整理到哪裡了？</h1>"
COMMENT = "<!-- [開發代理預覽] 需求：更新登入歡迎標題｜策略：只替換此處顯示文字 -->"
TARGET = re.compile(
    re.escape(ORIGINAL) + "|" + re.escape(COMMENT) + r"\r?\n      <h1>([^<\r\n]*)</h1>"
)


def heading_target(source: str) -> re.Match:
    matches = list(TARGET.finditer(source))
    if len(matches) != 1:
        raise ValueError("找不到唯一的原始標題，請手動確認模板。")
    return matches[0]


def current_heading(source: str) -> str | None:
    managed = heading_target(source).group(1)
    return unescape(managed) if managed is not None else None


def replace_heading(source: str, heading: str, newline: str = "\n") -> str:
    if not heading or len(heading) > 80:
        raise ValueError("請輸入 1～80 個字的標題。")
    if not heading.isprintable() or any(char in heading for char in "{}"):
        raise ValueError("標題需為單行純文字，且不得含大括號。")
    target = heading_target(source)
    replacement = f"{COMMENT}{newline}      <h1>{escape(heading)}</h1>"
    if target.group() == replacement:
        raise ValueError("新標題與目前標題相同。")
    return source[:target.start()] + replacement + source[target.end():]


def preview_heading(source: str, heading: str) -> str:
    updated = replace_heading(source, heading)
    return "".join(unified_diff(
        source.splitlines(keepends=True),
        updated.splitlines(keepends=True),
        fromfile=f"a/{TEMPLATE}",
        tofile=f"b/{TEMPLATE}",
    ))


def confirmation_code(source: bytes, updated: bytes) -> str:
    return sha256(sha256(source).digest() + sha256(updated).digest()).hexdigest()[:16]


def fixed_path(root: Path, relative: str) -> Path:
    path = root.resolve() / relative
    if path.resolve() != path:
        raise ValueError("模板或備份路徑含連結，請改用一般專案目錄。")
    return path


def snapshot_path(root: Path, updated: bytes) -> Path:
    digest = sha256(updated).hexdigest()
    return fixed_path(root, f"instance/developer-preview/{digest}.bak")


def replace_file(path: Path, expected: bytes, content: bytes) -> None:
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        staged = Path(temp.name)
    try:
        staged.write_bytes(content)
        if path.read_bytes() != expected:
            raise ValueError("登入模板已變更，操作已取消。")
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def apply_heading(root: Path, source: bytes, updated: bytes, code: str) -> Path:
    if code != confirmation_code(source, updated):
        raise ValueError("確認碼不符，請重新預覽。")
    path = fixed_path(root, TEMPLATE)
    if path.read_bytes() != source:
        raise ValueError("登入模板已變更，請重新預覽。")
    backup = snapshot_path(root, updated)
    backup.parent.mkdir(parents=True, exist_ok=True)
    try:
        with backup.open("xb") as stream:
            stream.write(source)
    except FileExistsError:
        if backup.read_bytes() != source:
            raise ValueError("既有備份內容不符，請手動確認。")
    replace_file(path, source, updated)
    return backup


def restore_heading(root: Path) -> None:
    path = fixed_path(root, TEMPLATE)
    current = path.read_bytes()
    backup = snapshot_path(root, current)
    if not backup.is_file():
        raise ValueError("目前模板與已套用版本不符，或找不到備份。")
    replace_file(path, current, backup.read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("heading", nargs="?", help="要預覽的新標題")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--apply", metavar="確認碼", help="確認後套用並備份")
    action.add_argument("--restore", action="store_true", help="以對應備份還原")
    args = parser.parse_args()
    if args.restore == (args.heading is not None):
        parser.error("請輸入新標題，或單獨使用 --restore。")
    try:
        if args.restore:
            restore_heading(ROOT)
            print("已從備份還原登入標題。")
            return
        raw = fixed_path(ROOT, TEMPLATE).read_bytes()
        source = raw.decode("utf-8")
        heading = args.heading.strip()
        updated = replace_heading(source, heading, "\r\n" if "\r\n" in source else "\n").encode("utf-8")
        if args.apply is not None:
            backup = apply_heading(ROOT, raw, updated, args.apply)
            print(f"已套用登入標題，原檔備份：{backup.relative_to(ROOT)}")
            return
        diff = preview_heading(source.replace("\r\n", "\n"), heading)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(diff, end="")
    print(f"套用確認碼：{confirmation_code(raw, updated)}", file=sys.stderr)


if __name__ == "__main__":
    main()
