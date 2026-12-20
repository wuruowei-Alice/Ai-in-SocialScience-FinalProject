"""標誌 ※ 的小圖示（瀏覽器分頁、加到主畫面時用）。圖形和 src/ui/logo.svg 相同（docs/visual-language.md 第 7 節）。

用 Pillow 當場畫，不讀檔。底是紙色的圓角方塊，深色或淺色的分頁列上都看得到。
兩個地方會用到：src/app.py 設定分頁圖示；src/build_favicon.py 產生 Worker 要直接提供的圖示檔。
"""

from PIL import Image, ImageDraw

PAPER, INK = "#f2efe8", "#2a2622"


def draw_icon(size=64, rounded=True):
    """回傳 size×size 的圖示。rounded=False 時底色鋪滿（iOS 會自己裁圓角，透明的角會變黑）。"""
    scale = 4
    n = size * scale
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0) if rounded else PAPER)
    d = ImageDraw.Draw(im)
    if rounded:
        d.rounded_rectangle((0, 0, n - 1, n - 1), radius=round(n * 13 / 64), fill=PAPER)
    k, off = n / 200 * 0.84, n * 0.08

    def at(x, y):
        return off + x * k, off + y * k

    w = 15 * k
    for p0, p1 in (((48, 48), (152, 152)), ((152, 48), (48, 152))):
        d.line([at(*p0), at(*p1)], fill=INK, width=round(w))
        for pt in (p0, p1):  # 線的圓頭
            cx, cy = at(*pt)
            d.ellipse((cx - w / 2, cy - w / 2, cx + w / 2, cy + w / 2), fill=INK)
    for x, y in ((100, 36), (164, 100), (100, 164), (36, 100)):
        cx, cy = at(x, y)
        r = 14.5 * k
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=INK)
    return im.resize((size, size), Image.LANCZOS)
