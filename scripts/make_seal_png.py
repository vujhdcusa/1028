"""把科章照片去背成透明 PNG（2026-11-30）。

用法（在專案根目錄）：
    python scripts/make_seal_png.py [來源照片] [輸出 PNG]
預設來源 instance/seal-source/dept-seal-photo.jpg，輸出 instance/seals/dept-seal.png。

做法在 app/services/seal_image.py（管理員在「功能開關」頁上傳照片時也用同一套）：
用「藍色程度」（B 減去 R、G 平均）判斷哪裡是印泥，白紙與紙紋變透明，筆畫統一成印泥藍，裁掉四周空白。
科章是學校真實印章：輸出檔只放 instance/（.gitignore 已排除），不提交、不推送（2026-11-30 使用者確認專題可使用科章）。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services.seal_image import make_from_file  # noqa: E402

DEFAULT_SOURCE = ROOT / "instance" / "seal-source" / "dept-seal-photo.jpg"
DEFAULT_OUTPUT = ROOT / "instance" / "seals" / "dept-seal.png"

if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SOURCE
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_OUTPUT
    width, height = make_from_file(src, dst)
    print(f"已輸出 {dst}（{width}x{height}）")
