"""產生 Worker 直接提供的分頁圖示：src/deploy/worker/favicon.ts（內嵌兩張 PNG）。

為什麼要由 Worker 提供：介面用 st.set_page_config 設的圖示是頁面載入後才用程式換上去的，
Safari 不認這種換法；而且瀏覽器抓圖示時不一定帶 cookie，會被密碼閘門擋下（401）。
所以把圖示放在閘門前面，不用登入就拿得到（標誌不是機密）。

圖形來自 src/icon.py，和介面用的是同一份。標誌改了之後重跑：
    .venv/bin/python src/build_favicon.py
"""

import base64
import io
from pathlib import Path

from icon import draw_icon

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "deploy" / "worker" / "favicon.ts"


def png_base64(image):
    buf = io.BytesIO()
    image.save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii"), buf.tell()


def main():
    small, small_bytes = png_base64(draw_icon(64))
    touch, touch_bytes = png_base64(draw_icon(180, rounded=False).convert("RGB"))
    OUT.write_text(
        "// 由 src/build_favicon.py 產生，不要手改。標誌 ※ 的分頁圖示（PNG，base64）。\n"
        f'export const FAVICON_PNG = "{small}";\n'
        f'export const TOUCH_ICON_PNG = "{touch}";\n',
        encoding="utf-8",
    )
    print(f"已寫入 {OUT.relative_to(ROOT)}：分頁圖示 64×64（{small_bytes} bytes）、主畫面圖示 180×180（{touch_bytes} bytes）")


if __name__ == "__main__":
    main()
