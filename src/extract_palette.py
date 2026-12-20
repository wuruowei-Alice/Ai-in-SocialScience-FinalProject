"""為目錄裡每一張已下載的海報算出 5 個主色（離線前處理，不呼叫任何 API、不下載）。

檔案：src/extract_palette.py
輸入：data/processed/catalog.jsonl（由 src/build_catalog.py 產生）
      只取 image_status == "downloaded" 的列；圖檔路徑在 image_path（相對專案根目錄，位於 data/raw/，只讀不寫）
輸出：data/processed/palette.jsonl（每張圖一行；id 為「來源代號:館藏號」，和 catalog.jsonl 一致，可直接用 id 合併）
      data/processed/palette_check.html（隨機抽樣的人眼檢查頁，樣式引用 src/ui/theme.css）
      data/processed/palette_cool_check.html（冷色對照頁：依冷色量分段各抽幾張，給人看例子決定「冷色調」的門檻）
建立：2026-12-19 Claude（設計參考館員專案）
異動：2026-12-20 Claude — 使用者決定暖色占 30% 以上不算冷色調：is_cool_tone 多一個條件；方法字串改為 v8
      2026-12-20 Claude — 冷色對照頁最上面加一段，列出算冷色調但暖色占三成以上的海報（給使用者決定要不要加條件）；色票資料不變
      2026-12-20 Claude — 使用者看對照頁後決定冷色調門檻為 0.07：加入 is_cool_tone；檢查頁與對照頁標出門檻，
      並跳過目錄裡 excluded 的項目；方法字串改為 v7
      2026-12-20 Claude — 使用者要冷色的對照頁：加入 cool_amount 欄位與 build_cool_page（palette_cool_check.html）；方法字串改為 v6
      2026-12-19 Claude — 使用者決定暖色改用文獻公式：加入 heat_mean、heat_warm_ratio（Ou 等 2004），
      原本的 warm_ratio、warm_ratio_no_ground 保留對照；方法字串改為 v5
      2026-12-19 Claude — 使用者同意建議：加入 ground_index 與 warm_ratio_no_ground（底色判斷、扣掉底色後的暖色占比），
      檢查頁把底色排到最後並標示；方法字串改為 v4
      2026-12-19 Claude — 使用者決定先裁掉掃描背景：加入 find_trim_box 與 trim_box 欄位，方法字串改為 v3
      2026-12-19 Claude — 看檢查頁後加入 transparency 旗標與外圈顏色／一致度（掃描背景會被算進色票，見 LOG.md 同日紀錄）；
      方法字串由 lab_kmeans_v1 改為 v2，舊結果會自動重算

做法（每張圖）：
  1. 縮到長邊 SAMPLE_LONG_EDGE px（面積平均），把像素依 RGB 每色版 BIN_BITS 位元併成色格，記每格的平均色與像素數。
  2. 色格平均色轉成 CIE L*a*b*（D65），在 Lab 空間做加權 k-means，先分 INITIAL_CLUSTER_COUNT 群。
  3. 反覆把 Lab 距離最近的兩群合併，直到剩 PALETTE_COLOR_COUNT 群（讓同一片紙色不會占掉好幾個名額）。
  4. 各群的 Lab 重心轉回 sRGB 色碼，依占畫面比例由大到小排序。
  5. 由 5 個色碼與比例算出簡單數值：平均明度、平均彩度、暖色占比、無彩色占比。只算數值，不對應到標籤清單的詞。
     另外標出「底色」（面積最大的淺色低彩度色，多半是紙），並算「扣掉底色後的暖色占比」：
     泛黃的紙本身落在暖色相，會讓舊海報的暖色占比普遍偏高；扣掉底色，以及「紙被墨蓋住一部分」的混色
     （在 Lab 空間落在底色到黑的連線附近）之後，剩下的才是設計用的顏色。
     colors、proportions 仍照面積排，不因底色改變；參考卡要把底色移到最後或另外標示時，用 ground_index。
     暖冷另外用文獻的公式算一份（heat_mean、heat_warm_ratio）：Ou、Luo、Woodcock、Wright (2004) 的 colour heat，
     Heat = −0.5 + 0.02 (C*)^1.07 cos(h − 50°)，C*、h 是 CIELAB 彩度與色相角。
     出處：Color Research & Application 29(5), 381–389（Part III）第 385 頁式 (5)，原文說此式在 Part I 發展
     （29(3), 232–240；20 個色樣、31 位觀察者）。2026-12-19 讀的是 Part III，Part I 原文未讀。
     對應標籤時建議用這一份；warm_ratio、warm_ratio_no_ground 是本程式自訂的門檻，留著對照。
     冷的一邊另算 cool_amount（冷色量）：無彩色在公式裡是 −0.5，所以取「比無彩色更冷的部分」依面積加權，
     即 Σ 比例 × max(0, −0.5 − Heat)。灰、白、黑與暖色都貢獻 0；顏色越藍、越鮮豔、面積越大，數值越高。
     文獻沒有給「多冷才算冷色調」的界線。門檻由使用者看 palette_cool_check.html 的例子決定：
     2026-12-20 定為 cool_amount ≥ 0.07（對照頁 E 段與 F 段之間；docs/DECISIONS.md 第 27 筆），
     而且暖色占比 heat_warm_ratio 要低於 0.30（看過冷暖並用的 26 張後決定；DECISIONS 第 30 筆），結果記在 is_cool_tone。
     目錄裡標了 excluded 的項目（不是海報等，DECISIONS 第 23 筆）仍會算色票，但兩個檢查頁不抽它們、也不計入張數。
  6. 量縮圖最外圈（寬度為短邊的 EDGE_RING_RATIO）的主要顏色與一致度。
  7. 裁掉掃描背景（在第 2 步分群之前做）：館方掃描常帶黑色背景、色卡或襯板，不裁會被算進色票。
     外圈大致是同一種底色時，沿欄、列找「非底色像素夠多」的最長連續區段當作海報範圍（色卡和海報之間隔著底色，
     所以會被排除）。裁完後檢查新範圍的外圈：如果還有很多底色，表示那是海報自己的底（例如黑底海報、
     留白很多的告示），就不裁。另外兩個限制：底色必須是中性的黑或灰（白色、米色的外圈多半是紙邊，不裁）；
     被裁掉的非底色像素不能太多（太多表示裁到海報本身，不裁）。只用顏色判斷，不做傾斜校正。
     裁了的圖在 trim_box 記下範圍。

只用 Pillow 與標準函式庫（.venv 沒有 numpy）。結果是決定性的：同一張圖、同一組參數，重跑得到相同色碼。

palette.jsonl 每行欄位：
  id            目錄 ID
  status        "ok" 或 "error"
  colors        色碼清單（#rrggbb），依比例由大到小；通常 5 個，圖本身不到 5 種顏色時較少（flags 會有 few_colors）
  proportions   各色占畫面比例（和 colors 同順序，總和為 1）
  mean_lightness  平均明度：Σ 比例 × L*（0 黑～100 白）
  mean_chroma     平均彩度：Σ 比例 × C*ab（0 為無彩色；純紅約 104）
  heat_mean       平均 Heat：Σ 比例 × Heat（Ou 等 2004 的公式；純紅約 +2.3、中灰 −0.5、純藍約 −1.4）
  heat_warm_ratio 暖色占比（文獻公式）：Heat > HEAT_WARM_MIN 的顏色的比例總和
  is_cool_tone    是否算冷色調：cool_amount ≥ COOL_TONE_AMOUNT_MIN 而且 heat_warm_ratio < COOL_TONE_WARM_RATIO_MAX（兩個門檻都是使用者決定的）
  cool_amount     冷色量：Σ 比例 × max(0, −0.5 − Heat)。0 表示沒有比無彩色更冷的顏色；目前最大值約 0.71（整張藍）
  warm_ratio      暖色占比（自訂門檻）：彩度 ≥ NEUTRAL_CHROMA_MAX 且色相落在暖色範圍的比例總和
  neutral_ratio   無彩色占比：彩度 < NEUTRAL_CHROMA_MAX 的比例總和（冷色占比 = 1 − warm_ratio − neutral_ratio）
  ground_index    底色在 colors 裡的位置（0 起算）；沒有符合條件的底色是 null。
                  條件：L* ≥ GROUND_LIGHTNESS_MIN、C* ≤ GROUND_CHROMA_MAX、占比 ≥ GROUND_SHARE_MIN，取其中占比最大的
  warm_ratio_no_ground  扣掉底色後的暖色占比：不是底色、也不是紙墨混色的暖色，占「底色以外面積」的比例。
                  沒有底色時等於 warm_ratio
  edge_color      縮圖最外圈最常見的顏色（#rrggbb）
  edge_uniformity 外圈像素中，和 edge_color 的 Lab 距離在 EDGE_DELTA_E_MAX 內的比例（接近 1 表示四周是同一種底色）
  trim_box        裁掉掃描背景後留下的範圍 [左, 上, 右, 下]，以原圖寬高的比例表示（0–1）；沒有裁是 null。
                  colors、proportions 與上面四個數值都是用裁過的範圍算的；edge_color、edge_uniformity 量的是原圖
  flags         grayscale（灰階）、single_hue（有彩色的主色都在同一色相附近）、low_variety（5 色彼此很接近）、
                few_colors（不足 5 色）、transparency（圖有透明區，透明處當成白底來算）
  method        參數字串；和目前程式的參數不同的舊結果會重算
  status 為 "error" 時只有 id、status、error（錯誤類型與訊息）、image_path

用法：
  .venv/bin/python src/extract_palette.py                # 只算還沒有結果的圖，然後產生檢查頁
  .venv/bin/python src/extract_palette.py --force        # 全部重算
  .venv/bin/python src/extract_palette.py --check-only   # 不算色票，只重新產生檢查頁與冷色對照頁
  .venv/bin/python src/extract_palette.py --limit 50 --output /tmp/p.jsonl --check-page /tmp/p.html   # 小樣本試跑
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures
import datetime
import html
import json
import math
import os
import pathlib
import random
import sys
import time
import urllib.parse

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "data" / "processed" / "catalog.jsonl"
DEFAULT_PALETTE_PATH = ROOT / "data" / "processed" / "palette.jsonl"
DEFAULT_CHECK_PAGE_PATH = ROOT / "data" / "processed" / "palette_check.html"
DEFAULT_COOL_PAGE_PATH = ROOT / "data" / "processed" / "palette_cool_check.html"
THEME_CSS_PATH = ROOT / "src" / "ui" / "theme.css"

# ── 常數與門檻（只在這裡改） ─────────────────────────────
DOWNLOADED_STATUS = "downloaded"    # catalog.jsonl 的 image_status；和 src/build_catalog.py 的 DOWNLOADED 相同
SAMPLE_LONG_EDGE = 160              # 取樣時縮到的長邊（px）；最多約 25,600 個像素
BIN_BITS = 5                        # 每色版保留的位元數；5 → 每色版 32 階，同一格內色差約在 3 個 Lab 單位內
INITIAL_CLUSTER_COUNT = 8           # 先分幾群
PALETTE_COLOR_COUNT = 5             # 合併到剩幾群（服務設計：色票 5 個色碼）
KMEANS_MAX_ITERATIONS = 30
KMEANS_SHIFT_TOLERANCE = 0.5        # 各群重心移動都小於這個 Lab 距離就停
# Ou、Luo、Woodcock、Wright (2004) colour heat：Heat = 截距 + 係數 × (C*)^指數 × cos(h − 中心色相)
# 來自 Color Research & Application 29(5), 381–389 第 385 頁式 (5)；四個數字照原文，不要改
OU_HEAT_INTERCEPT = -0.5
OU_HEAT_COEFFICIENT = 0.02
OU_HEAT_CHROMA_EXPONENT = 1.07
OU_HEAT_HUE_CENTER = 50.0
HEAT_WARM_MIN = 0.0                 # Heat 大於此值算暖。★ 這個分界是本程式的讀法：0 是原實驗量表的中點，原文沒有說它是絕對的暖冷交界
NEUTRAL_CHROMA_MAX = 8.0            # C*ab 低於此值視為無彩色（黑、白、灰），不算暖也不算冷
WARM_HUE_START = 330.0              # 暖色的 Lab 色相角範圍：330°（洋紅偏紅）經 0° 到 110°（黃）
WARM_HUE_END = 110.0                #   參考：sRGB 純紅約 40°、黃約 103°、綠約 136°、藍約 306°、洋紅約 328°
GROUND_LIGHTNESS_MIN = 70.0         # 底色（多半是紙）的條件：L* 至少這麼亮
GROUND_CHROMA_MAX = 25.0            #   C* 不超過此值（泛黃的紙約 10–20；印出來的黃、粉紅底會超過，不算底色）
GROUND_SHARE_MIN = 0.2              #   占畫面至少兩成
GROUND_AXIS_DELTA_E_MAX = 8.0       # 顏色到「底色—黑」連線的 Lab 距離在此值內，視為紙被墨蓋住一部分的混色
GRAYSCALE_CHROMATIC_SHARE_MAX = 0.005   # 有彩色像素（C* ≥ NEUTRAL_CHROMA_MAX）不到 0.5% → 標 grayscale
SINGLE_HUE_SPREAD_MAX = 25.0        # 有彩色的主色離平均色相都在 25° 內 → 標 single_hue
LOW_VARIETY_DELTA_E_MAX = 15.0      # 主色兩兩之間最大 Lab 距離小於此值 → 標 low_variety
TRANSPARENT_SHARE_MIN = 0.005       # 不是完全不透明的像素達 0.5% → 標 transparency（透明處一律當成白底來算）
EDGE_RING_RATIO = 0.03              # 外圈寬度 = 縮圖短邊的 3%（至少 2 px）
EDGE_BIN_BITS = 4                   # 找外圈最常見顏色時每色版保留的位元數
EDGE_DELTA_E_MAX = 10.0             # 外圈像素和 edge_color 的 Lab 距離在此值內算「同一種底色」
EDGE_UNIFORM_MIN = 0.85             # 只用在結尾的統計摘要：一致度達此值算「外圈是同一種底色」
EDGE_DARK_LIGHTNESS_MAX = 25.0      # edge_color 的 L* 低於此值算「深色外圈」（結尾的統計摘要與裁邊的放寬條件都用它）
TRIM_EDGE_UNIFORM_MIN = 0.6         # 外圈至少這個比例是同一種底色才考慮裁（帶色卡的掃描外圈不會完全一致，所以門檻放低）
TRIM_BACKGROUND_LIGHTNESS_MAX = 88.0    # 底色的 L* 高於此值不裁：白色或很淺的外圈多半是海報自己的紙邊
TRIM_BACKGROUND_CHROMA_MAX = 10.0       # 底色的 C* 高於此值不裁：掃描襯板是中性的黑或灰，米色、泛黃的外圈多半是紙
TRIM_LOST_CONTENT_MAX = 0.10            # 被裁掉的非底色像素占全圖非底色像素的比例上限；超過多半是裁到海報本身 → 不裁
TRIM_LOST_CONTENT_MAX_DARK = 0.25       # 深色襯板（L* < EDGE_DARK_LIGHTNESS_MAX）常附色卡與灰階條，它們也算非底色，所以放寬
                                        # 兩個上限是看對照圖訂的：深色底 0.21–0.23 的都裁對、0.26 以上都裁錯；灰底 0.10 以上對錯混雜
TRIM_DELTA_E_MAX = 12.0             # 像素和底色的 Lab 距離在此值內算背景
TRIM_CONTENT_FRACTION_MIN = 0.3     # 一欄（列）裡非背景像素達這個比例才算「有內容」
TRIM_REMOVED_AREA_MIN = 0.03        # 裁掉的面積不到 3% 就不裁
TRIM_KEPT_AREA_MIN = 0.12           # 裁完剩不到 12% 就不裁（多半是判斷錯）
TRIM_REMAINING_BACKGROUND_MAX = 0.35    # 裁完後新外圈仍有這麼多底色 → 底色是海報自己的 → 不裁
TRIM_INSET_PIXELS = 1               # 裁切線再往內縮幾個縮圖像素，避開海報邊緣的陰影與歪斜露出的底色
PROPORTION_SUM_TOLERANCE = 0.001    # 品質查核：比例總和離 1 的容許誤差
CHECK_SAMPLE_SIZE = 40              # 檢查頁抽幾張
COOL_TONE_AMOUNT_MIN = 0.07         # ★ cool_amount 達此值算冷色調。使用者 2026-12-20 看 palette_cool_check.html 決定
                                    #   （E 段 0.07–0.10 仍算、F 段 0.05–0.07 開始不算；docs/DECISIONS.md 第 27 筆），不是文獻數值
COOL_PAGE_BAND_EDGES = [0.30, 0.20, 0.15, 0.10, 0.07, 0.05, 0.03, 0.01]   # 冷色對照頁的分段下限（由高到低）；只影響頁面怎麼分段，不是門檻
COOL_TONE_WARM_RATIO_MAX = 0.30     # ★ 暖色占比 heat_warm_ratio 達此值就不算冷色調（冷暖並用）。使用者 2026-12-20 看對照頁
                                    #   「冷暖並用」那 26 張後決定（docs/DECISIONS.md 第 30 筆），不是文獻數值
COOL_PAGE_SAMPLES_PER_BAND = 8      # 冷色對照頁每一段抽幾張
CHECK_SAMPLE_SEED = 115             # 檢查頁抽樣種子（固定才能重現同一頁）
ERROR_MESSAGE_MAX_LENGTH = 200

FLAG_LABELS = {
    "grayscale": "灰階",
    "single_hue": "單一色相",
    "low_variety": "顏色很接近",
    "few_colors": "不足 5 色",
    "transparency": "有透明區（當白底算）",
}
TRIMMED_LABEL = "已裁掉外圈底色"
COOL_TONE_LABEL = "冷色調"
GROUND_LABEL = "底色"


def method_string(initial_cluster_count: int) -> str:
    return (f"lab_kmeans_v7;heat=ou2004/{HEAT_WARM_MIN};cool={COOL_TONE_AMOUNT_MIN}/{COOL_TONE_WARM_RATIO_MAX};ground={GROUND_LIGHTNESS_MIN:.0f}/{GROUND_CHROMA_MAX:.0f}/{GROUND_SHARE_MIN}/{GROUND_AXIS_DELTA_E_MAX:.0f};"
            f"edge={SAMPLE_LONG_EDGE};bits={BIN_BITS};"
            f"k0={initial_cluster_count};k={PALETTE_COLOR_COUNT};trim={TRIM_EDGE_UNIFORM_MIN}/{TRIM_BACKGROUND_LIGHTNESS_MAX:.0f}/{TRIM_BACKGROUND_CHROMA_MAX:.0f}/{TRIM_LOST_CONTENT_MAX}/{TRIM_LOST_CONTENT_MAX_DARK}/{TRIM_KEPT_AREA_MIN}")


# ── 色彩空間轉換：sRGB（D65）↔ CIE L*a*b* ────────────────
WHITE_X, WHITE_Y, WHITE_Z = 0.95047, 1.0, 1.08883
LAB_EPSILON = 216 / 24389
LAB_KAPPA = 24389 / 27


def srgb_to_lab(red: float, green: float, blue: float) -> tuple[float, float, float]:
    """red、green、blue 為 0–255。"""
    linear = []
    for value in (red, green, blue):
        v = value / 255
        linear.append(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
    r, g, b = linear
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / WHITE_X
    y = (0.2126729 * r + 0.7151522 * g + 0.0721750 * b) / WHITE_Y
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / WHITE_Z
    fx, fy, fz = (t ** (1 / 3) if t > LAB_EPSILON else (LAB_KAPPA * t + 16) / 116 for t in (x, y, z))
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def lab_to_hex(lightness: float, a: float, b: float) -> str:
    fy = (lightness + 16) / 116
    fx, fz = fy + a / 500, fy - b / 200
    x, y, z = (f ** 3 if f ** 3 > LAB_EPSILON else (116 * f - 16) / LAB_KAPPA for f in (fx, fy, fz))
    x, y, z = x * WHITE_X, y * WHITE_Y, z * WHITE_Z
    linear = (
        3.2404542 * x - 1.5371385 * y - 0.4985314 * z,
        -0.9692660 * x + 1.8760108 * y + 0.0415560 * z,
        0.0556434 * x - 0.2040259 * y + 1.0572252 * z,
    )
    channels = []
    for v in linear:
        v = 12.92 * v if v <= 0.0031308 else 1.055 * (max(v, 0) ** (1 / 2.4)) - 0.055
        channels.append(round(255 * min(max(v, 0.0), 1.0)))   # 超出 sRGB 色域的重心直接截到邊界
    return "#{:02x}{:02x}{:02x}".format(*channels)


def hex_to_lab(color_hex: str) -> tuple[float, float, float]:
    return srgb_to_lab(int(color_hex[1:3], 16), int(color_hex[3:5], 16), int(color_hex[5:7], 16))


def chroma_of(a: float, b: float) -> float:
    return math.hypot(a, b)


def hue_of(a: float, b: float) -> float:
    return math.degrees(math.atan2(b, a)) % 360


def is_warm_hue(hue: float) -> bool:
    return hue >= WARM_HUE_START or hue < WARM_HUE_END


def ou_heat(a: float, b: float) -> float:
    """Ou 等 (2004) 的 colour heat（暖為正、冷為負）。只用到 CIELAB 的彩度與色相角，和明度無關。"""
    return (OU_HEAT_INTERCEPT + OU_HEAT_COEFFICIENT * chroma_of(a, b) ** OU_HEAT_CHROMA_EXPONENT
            * math.cos(math.radians(hue_of(a, b) - OU_HEAT_HUE_CENTER)))


# ── 讀圖 → 色格 ──────────────────────────────────────
def load_image_rgb(image_file: pathlib.Path) -> tuple[Image.Image, float]:
    """讀圖並轉成 RGB。回傳（RGB 圖，不是完全不透明的像素比例）。讀不到會丟出例外，由呼叫端記錄。"""
    transparent_share = 0.0
    with Image.open(image_file) as image_original:
        image_original.draft("RGB", (SAMPLE_LONG_EDGE * 2, SAMPLE_LONG_EDGE * 2))   # JPEG 解碼時先縮，省時間
        if image_original.mode in ("RGBA", "LA", "PA") or "transparency" in image_original.info:
            image_rgba = image_original.convert("RGBA")
            alpha_histogram = image_rgba.getchannel("A").histogram()
            transparent_share = 1 - alpha_histogram[255] / sum(alpha_histogram)
            image_rgb = Image.new("RGB", image_rgba.size, (255, 255, 255))
            image_rgb.paste(image_rgba, mask=image_rgba.getchannel("A"))    # 透明處當成白紙
        else:
            image_rgb = image_original.convert("RGB")                        # 灰階、CMYK、色盤圖都轉成 RGB
    return image_rgb, transparent_share


def shrink_image(image_rgb: Image.Image) -> Image.Image:
    """縮到長邊 SAMPLE_LONG_EDGE（面積平均）。不改動傳進來的圖。"""
    image_small = image_rgb.copy()
    image_small.thumbnail((SAMPLE_LONG_EDGE, SAMPLE_LONG_EDGE), Image.Resampling.BOX)
    return image_small


def count_color_bins(image_small: Image.Image) -> list[tuple[float, float, float, float]]:
    """把縮圖的像素併成色格。回傳 [(L*, a*, b*, 像素數), ...]，依像素數由多到少。"""
    pixel_colors = image_small.getcolors(maxcolors=image_small.width * image_small.height)
    if not pixel_colors:
        raise ValueError("圖片沒有像素")

    shift = 8 - BIN_BITS
    bin_sums: dict[int, list[float]] = {}
    for pixel_count, (red, green, blue) in pixel_colors:
        key = ((red >> shift) << (2 * BIN_BITS)) | ((green >> shift) << BIN_BITS) | (blue >> shift)
        sums = bin_sums.get(key)
        if sums is None:
            bin_sums[key] = [pixel_count, red * pixel_count, green * pixel_count, blue * pixel_count]
        else:
            sums[0] += pixel_count
            sums[1] += red * pixel_count
            sums[2] += green * pixel_count
            sums[3] += blue * pixel_count
    color_bins = []
    for pixel_count, red_sum, green_sum, blue_sum in bin_sums.values():
        lightness, a, b = srgb_to_lab(red_sum / pixel_count, green_sum / pixel_count, blue_sum / pixel_count)
        color_bins.append((lightness, a, b, float(pixel_count)))
    # 品質查核：色格的像素數總和要等於縮圖的像素數
    if round(sum(color_bin[3] for color_bin in color_bins)) != image_small.width * image_small.height:
        raise ValueError("色格像素數總和與縮圖像素數不符")
    color_bins.sort(key=lambda color_bin: (-color_bin[3], color_bin[0], color_bin[1], color_bin[2]))   # 固定順序，結果才可重現
    return color_bins


def measure_edge(image_small: Image.Image) -> tuple[str, float]:
    """量縮圖最外圈：最常見的顏色，以及外圈像素中和它接近的比例。"""
    width, height = image_small.size
    ring_width = max(2, round(min(width, height) * EDGE_RING_RATIO))
    ring_strips = [
        image_small.crop((0, 0, width, ring_width)),                              # 上
        image_small.crop((0, height - ring_width, width, height)),                # 下
        image_small.crop((0, ring_width, ring_width, height - ring_width)),       # 左
        image_small.crop((width - ring_width, ring_width, width, height - ring_width)),   # 右
    ]
    shift = 8 - EDGE_BIN_BITS
    ring_bins: dict[tuple[int, int, int], list[float]] = {}
    for strip in ring_strips:
        if strip.width == 0 or strip.height == 0:
            continue
        for pixel_count, (red, green, blue) in strip.getcolors(maxcolors=strip.width * strip.height):
            sums = ring_bins.setdefault((red >> shift, green >> shift, blue >> shift), [0, 0, 0, 0])
            sums[0] += pixel_count
            sums[1] += red * pixel_count
            sums[2] += green * pixel_count
            sums[3] += blue * pixel_count
    ring_colors = [(srgb_to_lab(red_sum / pixel_count, green_sum / pixel_count, blue_sum / pixel_count), pixel_count)
                   for pixel_count, red_sum, green_sum, blue_sum in ring_bins.values()]
    edge_lab = max(ring_colors, key=lambda item: (item[1], item[0]))[0]
    ring_pixel_total = sum(pixel_count for _, pixel_count in ring_colors)
    edge_uniformity = sum(pixel_count for color_lab, pixel_count in ring_colors
                          if math.dist(color_lab, edge_lab) <= EDGE_DELTA_E_MAX) / ring_pixel_total
    return lab_to_hex(*edge_lab), round(edge_uniformity, 4)


# ── 裁掉掃描背景 ─────────────────────────────────────
def longest_content_span(content_counts: list[int], line_length: int) -> tuple[int, int]:
    """content_counts 是每一欄（或列）的非背景像素數。回傳「有內容」的最長連續區段 [開始, 結束)。"""
    count_min = TRIM_CONTENT_FRACTION_MIN * line_length
    span_best, span_start = (0, 0), None
    for index, content_count in enumerate(content_counts + [-1]):       # 結尾補一個「沒內容」，收掉最後一段
        if content_count >= count_min:
            if span_start is None:
                span_start = index
        elif span_start is not None:
            if index - span_start > span_best[1] - span_best[0]:
                span_best = (span_start, index)
            span_start = None
    return span_best


def find_trim_box(image_small: Image.Image, edge_color: str, edge_uniformity: float) -> tuple[int, int, int, int] | None:
    """在縮圖上找海報範圍（左, 上, 右, 下；右與下不含）。不該裁或判斷不可靠時回傳 None。"""
    edge_lab = hex_to_lab(edge_color)
    if (edge_uniformity < TRIM_EDGE_UNIFORM_MIN or edge_lab[0] > TRIM_BACKGROUND_LIGHTNESS_MAX
            or chroma_of(edge_lab[1], edge_lab[2]) > TRIM_BACKGROUND_CHROMA_MAX):
        return None
    width, height = image_small.size
    content_rows = find_content_rows(image_small, edge_lab)

    left, top, right, bottom = 0, 0, width, height
    for _ in range(2):      # 欄、列各看兩輪：第二輪只在第一輪留下的範圍內算，不被上下（左右）的底色稀釋
        column_counts = [sum(content_rows[row][column] for row in range(top, bottom)) for column in range(width)]
        left, right = longest_content_span(column_counts, bottom - top)
        if right - left < 2:
            return None
        row_counts = [sum(content_rows[row][left:right]) for row in range(height)]
        top, bottom = longest_content_span(row_counts, right - left)
        if bottom - top < 2:
            return None
    # 有裁到的那一邊再往內縮一點
    left = left + TRIM_INSET_PIXELS if left > 0 else left
    top = top + TRIM_INSET_PIXELS if top > 0 else top
    right = right - TRIM_INSET_PIXELS if right < width else right
    bottom = bottom - TRIM_INSET_PIXELS if bottom < height else bottom
    kept_area_share = (right - left) * (bottom - top) / (width * height)
    if right - left < 2 or bottom - top < 2 or kept_area_share < TRIM_KEPT_AREA_MIN or 1 - kept_area_share < TRIM_REMOVED_AREA_MIN:
        return None
    # 新範圍的外圈如果還有很多底色，底色就是海報自己的（黑底海報、留白很多的告示）→ 不裁
    ring_width = max(1, round(min(right - left, bottom - top) * EDGE_RING_RATIO))
    ring_content = ring_total = 0
    for row in range(top, bottom):
        if row < top + ring_width or row >= bottom - ring_width:
            ring_content += sum(content_rows[row][left:right])
            ring_total += right - left
        else:
            ring_content += sum(content_rows[row][left:left + ring_width]) + sum(content_rows[row][right - ring_width:right])
            ring_total += 2 * ring_width
    if 1 - ring_content / ring_total > TRIM_REMAINING_BACKGROUND_MAX:
        return None
    # 被裁掉的應該幾乎全是底色；如果全圖的非底色像素有不少落在框外（標題、圖），多半是裁到海報本身 → 不裁
    content_total = sum(map(sum, content_rows))
    content_kept = sum(sum(content_rows[row][left:right]) for row in range(top, bottom))
    lost_content_share = (content_total - content_kept) / content_total
    lost_content_max = TRIM_LOST_CONTENT_MAX_DARK if edge_lab[0] < EDGE_DARK_LIGHTNESS_MAX else TRIM_LOST_CONTENT_MAX
    if lost_content_share > lost_content_max:
        return None
    return left, top, right, bottom


def find_content_rows(image_small: Image.Image, background_lab: tuple[float, float, float]) -> list[list[int]]:
    """逐像素標出是不是「非底色」（1 = 和底色的 Lab 距離超過 TRIM_DELTA_E_MAX）。回傳 [列][欄]。"""
    width, height = image_small.size
    shift, half_bin = 8 - BIN_BITS, 1 << (8 - BIN_BITS - 1)
    is_content_by_bin: dict[tuple[int, int, int], int] = {}
    content_flat = []
    for red, green, blue in image_small.getdata():
        key = (red >> shift, green >> shift, blue >> shift)
        is_content = is_content_by_bin.get(key)
        if is_content is None:      # 同一色格只算一次距離（用色格中心）
            bin_center_lab = srgb_to_lab(*((channel << shift) + half_bin for channel in key))
            is_content = is_content_by_bin[key] = int(math.dist(bin_center_lab, background_lab) > TRIM_DELTA_E_MAX)
        content_flat.append(is_content)
    return [content_flat[row * width:(row + 1) * width] for row in range(height)]


# ── 加權 k-means（Lab）＋合併 ─────────────────────────
def weighted_kmeans(color_bins: list[tuple[float, float, float, float]], cluster_count: int) -> list[list[float]]:
    """回傳各群 [權重, L*, a*, b*]（空群已去掉）。起始點用決定性的做法：
    第一個取像素最多的色格，之後每次取「像素數 × 到最近起始點的距離平方」最大的色格。"""
    point_count = len(color_bins)
    centers = [list(color_bins[0][:3])]
    nearest_distance_squared = [math.inf] * point_count
    while len(centers) < cluster_count:
        center_l, center_a, center_b = centers[-1]
        best_index, best_score = -1, 0.0
        for index, (lightness, a, b, weight) in enumerate(color_bins):
            distance_squared = (lightness - center_l) ** 2 + (a - center_a) ** 2 + (b - center_b) ** 2
            if distance_squared < nearest_distance_squared[index]:
                nearest_distance_squared[index] = distance_squared
            score = weight * nearest_distance_squared[index]
            if score > best_score:
                best_index, best_score = index, score
        if best_index < 0:          # 不同的顏色比要分的群數少（例如純色圖）
            break
        centers.append(list(color_bins[best_index][:3]))

    cluster_sums = []
    for _ in range(KMEANS_MAX_ITERATIONS):
        cluster_sums = [[0.0, 0.0, 0.0, 0.0] for _ in centers]
        for lightness, a, b, weight in color_bins:
            best_cluster, best_distance = 0, math.inf
            for cluster_index, (center_l, center_a, center_b) in enumerate(centers):
                distance_squared = (lightness - center_l) ** 2 + (a - center_a) ** 2 + (b - center_b) ** 2
                if distance_squared < best_distance:
                    best_cluster, best_distance = cluster_index, distance_squared
            sums = cluster_sums[best_cluster]
            sums[0] += weight
            sums[1] += weight * lightness
            sums[2] += weight * a
            sums[3] += weight * b
        largest_shift = 0.0
        for cluster_index, (weight, l_sum, a_sum, b_sum) in enumerate(cluster_sums):
            if weight == 0:
                continue            # 空群：重心留在原地，最後去掉
            center_new = [l_sum / weight, a_sum / weight, b_sum / weight]
            largest_shift = max(largest_shift, math.dist(center_new, centers[cluster_index]))
            centers[cluster_index] = center_new
        if largest_shift < KMEANS_SHIFT_TOLERANCE:
            break
    return [[weight, l_sum / weight, a_sum / weight, b_sum / weight]
            for weight, l_sum, a_sum, b_sum in cluster_sums if weight > 0]


def merge_closest_clusters(clusters_initial: list[list[float]], target_count: int) -> list[list[float]]:
    """反覆合併 Lab 重心最近的兩群（重心取加權平均），直到剩 target_count 群。"""
    clusters_merged = [list(cluster) for cluster in clusters_initial]
    while len(clusters_merged) > target_count:
        closest_pair, closest_distance = (0, 1), math.inf
        for first in range(len(clusters_merged)):
            for second in range(first + 1, len(clusters_merged)):
                distance = math.dist(clusters_merged[first][1:], clusters_merged[second][1:])
                if distance < closest_distance:
                    closest_pair, closest_distance = (first, second), distance
        first, second = closest_pair
        weight_first, weight_second = clusters_merged[first][0], clusters_merged[second][0]
        weight_total = weight_first + weight_second
        clusters_merged[first] = [weight_total] + [
            (clusters_merged[first][axis] * weight_first + clusters_merged[second][axis] * weight_second) / weight_total
            for axis in (1, 2, 3)]
        del clusters_merged[second]
    return clusters_merged


# ── 由色碼算數值 ─────────────────────────────────────
def find_ground_index(colors_lab: list[tuple[float, float, float]], proportions: list[float]) -> int | None:
    """底色：夠亮、彩度低、面積夠大的顏色裡占比最大的那一個（多半是紙）。沒有就回傳 None。"""
    ground_index = None
    for index, ((lightness, a, b), proportion) in enumerate(zip(colors_lab, proportions)):
        if (lightness >= GROUND_LIGHTNESS_MIN and chroma_of(a, b) <= GROUND_CHROMA_MAX and proportion >= GROUND_SHARE_MIN
                and (ground_index is None or proportion > proportions[ground_index])):
            ground_index = index
    return ground_index


def distance_to_ground_axis(color_lab: tuple[float, float, float], ground_lab: tuple[float, float, float]) -> float:
    """顏色到「底色—黑（L*=0）」線段的 Lab 距離。墨蓋住部分紙面的混色會落在這條線附近。"""
    axis_length_squared = sum(component ** 2 for component in ground_lab)
    position = sum(color * ground for color, ground in zip(color_lab, ground_lab)) / axis_length_squared
    position = min(max(position, 0.0), 1.0)
    return math.dist(color_lab, [position * component for component in ground_lab])


def summarize_palette(colors: list[str], proportions: list[float]) -> dict:
    """只用色碼與比例計算（所以別人拿 palette.jsonl 就能重算）。"""
    colors_lab = [hex_to_lab(color_hex) for color_hex in colors]
    ground_index = find_ground_index(colors_lab, proportions)
    mean_lightness = mean_chroma = warm_ratio = neutral_ratio = warm_share_no_ground = 0.0
    heat_mean = heat_warm_ratio = cool_amount = 0.0
    for index, ((lightness, a, b), proportion) in enumerate(zip(colors_lab, proportions)):
        chroma = chroma_of(a, b)
        mean_lightness += proportion * lightness
        mean_chroma += proportion * chroma
        heat = ou_heat(a, b)
        heat_mean += proportion * heat
        if heat > HEAT_WARM_MIN:
            heat_warm_ratio += proportion
        cool_amount += proportion * max(0.0, OU_HEAT_INTERCEPT - heat)      # 比無彩色（Heat = 截距）更冷的部分
        if chroma < NEUTRAL_CHROMA_MAX:
            neutral_ratio += proportion
        elif is_warm_hue(hue_of(a, b)):
            warm_ratio += proportion
            is_ground_related = ground_index is not None and (
                index == ground_index
                or distance_to_ground_axis((lightness, a, b), colors_lab[ground_index]) <= GROUND_AXIS_DELTA_E_MAX)
            if not is_ground_related:
                warm_share_no_ground += proportion
    area_without_ground = 1.0 if ground_index is None else 1 - proportions[ground_index]
    return {
        "mean_lightness": round(mean_lightness, 1),
        "mean_chroma": round(mean_chroma, 1),
        "heat_mean": round(heat_mean, 3),
        "heat_warm_ratio": round(min(heat_warm_ratio, 1.0), 4),
        "is_cool_tone": (round(cool_amount, 3) >= COOL_TONE_AMOUNT_MIN
                         and round(min(heat_warm_ratio, 1.0), 4) < COOL_TONE_WARM_RATIO_MAX),
        "cool_amount": round(cool_amount, 3),
        "warm_ratio": round(min(warm_ratio, 1.0), 4),
        "neutral_ratio": round(min(neutral_ratio, 1.0), 4),
        "ground_index": ground_index,
        "warm_ratio_no_ground": round(min(warm_share_no_ground / area_without_ground, 1.0), 4) if area_without_ground > 0 else 0.0,
    }


def palette_flags(color_bins, transparent_share: float, colors: list[str], proportions: list[float]) -> list[str]:
    flags = []
    pixel_total = sum(color_bin[3] for color_bin in color_bins)
    chromatic_share = sum(weight for _, a, b, weight in color_bins if chroma_of(a, b) >= NEUTRAL_CHROMA_MAX) / pixel_total
    colors_lab = [hex_to_lab(color_hex) for color_hex in colors]
    if chromatic_share < GRAYSCALE_CHROMATIC_SHARE_MAX:
        flags.append("grayscale")
    else:
        chromatic = [(hue_of(a, b), proportion) for (_, a, b), proportion in zip(colors_lab, proportions)
                     if chroma_of(a, b) >= NEUTRAL_CHROMA_MAX]
        if chromatic:
            mean_hue = math.degrees(math.atan2(
                sum(proportion * math.sin(math.radians(hue)) for hue, proportion in chromatic),
                sum(proportion * math.cos(math.radians(hue)) for hue, proportion in chromatic)))
            spread = max(abs((hue - mean_hue + 180) % 360 - 180) for hue, _ in chromatic)
            if spread <= SINGLE_HUE_SPREAD_MAX:
                flags.append("single_hue")
    if len(colors) >= 2 and max(math.dist(first, second) for index, first in enumerate(colors_lab)
                                for second in colors_lab[index + 1:]) < LOW_VARIETY_DELTA_E_MAX:
        flags.append("low_variety")
    if len(colors) < PALETTE_COLOR_COUNT:
        flags.append("few_colors")
    if transparent_share >= TRANSPARENT_SHARE_MIN:
        flags.append("transparency")
    return flags


def extract_palette(task: tuple[str, str, int]) -> dict:
    """處理一張圖（在子行程執行）。任何錯誤都變成 status = "error" 的一列，不中斷整批。"""
    catalog_id, image_path, initial_cluster_count = task
    try:
        image_rgb, transparent_share = load_image_rgb(ROOT / image_path)
        image_small_untrimmed = shrink_image(image_rgb)
        edge_color, edge_uniformity = measure_edge(image_small_untrimmed)
        trim_box_pixels = find_trim_box(image_small_untrimmed, edge_color, edge_uniformity)
        if trim_box_pixels is None:
            trim_box, image_small = None, image_small_untrimmed
        else:
            small_width, small_height = image_small_untrimmed.size
            trim_box = [round(trim_box_pixels[0] / small_width, 3), round(trim_box_pixels[1] / small_height, 3),
                        round(trim_box_pixels[2] / small_width, 3), round(trim_box_pixels[3] / small_height, 3)]
            # 從較大的原圖裁再縮，取樣密度才不會因為裁邊變低
            image_small = shrink_image(image_rgb.crop((
                round(trim_box[0] * image_rgb.width), round(trim_box[1] * image_rgb.height),
                round(trim_box[2] * image_rgb.width), round(trim_box[3] * image_rgb.height))))
        color_bins = count_color_bins(image_small)
        clusters_initial = weighted_kmeans(color_bins, initial_cluster_count)
        clusters_final = merge_closest_clusters(clusters_initial, PALETTE_COLOR_COUNT)
        clusters_final.sort(key=lambda cluster: -cluster[0])
        pixel_total = sum(cluster[0] for cluster in clusters_final)
        colors = [lab_to_hex(*cluster[1:]) for cluster in clusters_final]
        proportions = [round(cluster[0] / pixel_total, 4) for cluster in clusters_final]
        proportions[0] = round(1 - sum(proportions[1:]), 4)     # 四捨五入的誤差併進最大的一色，讓總和剛好是 1
        # 品質查核：比例總和要是 1
        if abs(sum(proportions) - 1) > PROPORTION_SUM_TOLERANCE:
            raise ValueError(f"比例總和不是 1：{sum(proportions):.4f}")
        return {
            "id": catalog_id,
            "status": "ok",
            "colors": colors,
            "proportions": proportions,
            **summarize_palette(colors, proportions),
            "edge_color": edge_color,
            "edge_uniformity": edge_uniformity,
            "trim_box": trim_box,
            "flags": palette_flags(color_bins, transparent_share, colors, proportions),
            "method": method_string(initial_cluster_count),
        }
    except Exception as error:   # noqa: BLE001  讀不到、格式壞掉、太大等，全部記下來後跳過
        message = str(error).replace(str(ROOT), ".")[:ERROR_MESSAGE_MAX_LENGTH]
        return {"id": catalog_id, "status": "error", "error": f"{type(error).__name__}: {message}", "image_path": image_path}


# ── 讀寫 ─────────────────────────────────────────────
def read_jsonl(path: pathlib.Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def read_existing_palette(path: pathlib.Path) -> dict[str, dict]:
    """同一個 id 出現多次時取最後一筆（中斷後重跑、--force 追加的情況）。壞掉的行略過。"""
    palette_by_id = {}
    if path.exists():
        with path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                    palette_by_id[row["id"]] = row
                except (json.JSONDecodeError, KeyError, TypeError):
                    continue
    return palette_by_id


def write_palette(path: pathlib.Path, rows: list[dict]) -> None:
    path_temporary = path.with_suffix(path.suffix + ".tmp")
    with path_temporary.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    os.replace(path_temporary, path)


# ── 檢查頁 ───────────────────────────────────────────
CHECK_PAGE_STYLE = """
.sheet { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 460px), 1fr)); gap: var(--gap); }
.entry { display: grid; grid-template-columns: minmax(0, 46%) minmax(0, 1fr); gap: 18px; align-items: start; }
.entry .mount { margin: 0; }
.entry .picture { position: relative; overflow: hidden; }
/* 裁切範圍：框外蓋一層半透明紙色（表示沒算進色票），框線用藍黑墨水虛線 */
.entry .trim-outline { position: absolute; outline: 1.5px dashed var(--blue-ink); pointer-events: none;
  box-shadow: 0 0 0 1.5px var(--paper-light), 0 0 0 999px rgba(250, 248, 243, .72); }
.entry .no { overflow-wrap: anywhere; }
.entry .heading { margin: 0 0 .5em; font-size: 16px; line-height: 1.4; }
.ratio-bar { display: flex; height: 14px; outline: .75px solid var(--ink-soft); margin-bottom: 12px; }
.swatches { list-style: none; margin: 0 0 12px; padding: 0; display: grid; gap: 6px; }
.swatches li { display: grid; grid-template-columns: 44px 1fr auto; gap: 10px; align-items: center; font-size: 15px; }
.swatches .chip { height: 32px; outline: .75px solid var(--ink-soft); }
.entry .leader { font-size: 15px; line-height: 1.5; }
.entry .flags { margin-top: 10px; display: flex; flex-wrap: wrap; gap: 6px; }
@media (max-width: 520px) { .entry { grid-template-columns: 1fr; } }
"""


def relative_url(target: pathlib.Path, page_directory: pathlib.Path) -> str:
    return urllib.parse.quote(os.path.relpath(target, page_directory).replace(os.sep, "/"))


def build_check_page(page_path: pathlib.Path, palette_rows: list[dict], catalog_by_id: dict[str, dict],
                     sample_size: int, sample_seed: int, palette_path: pathlib.Path) -> int:
    rows_ok = sorted((row for row in palette_rows if row["status"] == "ok" and row["id"] in catalog_by_id),
                     key=lambda row: row["id"])
    rows_error = [row for row in palette_rows if row["status"] == "error"]
    rows_sampled = random.Random(sample_seed).sample(rows_ok, min(sample_size, len(rows_ok)))
    page_directory = page_path.resolve().parent

    cards = []
    for row in rows_sampled:
        entry = catalog_by_id[row["id"]]
        year_text = f"（{entry['year']}）" if entry.get("year") else ""
        ratio_bar = "".join(f'<span style="flex:{proportion} 0 0;background:{color}"></span>'
                            for color, proportion in zip(row["colors"], row["proportions"]))
        # 色塊照參考卡的排法：底色移到最後並標示，其餘照面積；上面的橫條維持照面積
        ground_index = row.get("ground_index")
        card_order = [index for index in range(len(row["colors"])) if index != ground_index]
        card_order += [] if ground_index is None else [ground_index]
        swatches = "".join(
            f'<li><span class="chip" style="background:{row["colors"][index]}"></span>'
            f'<span class="type">{row["colors"][index]}'
            + (f' <span class="tag">{GROUND_LABEL}</span>' if index == ground_index else "")
            + f'</span><span class="type">{row["proportions"][index] * 100:.1f}%</span></li>'
            for index in card_order)
        values = "".join(
            f'<div class="leader"><span>{label}</span><span class="dots"></span><span class="type">{value}</span></div>'
            for label, value in (
                ("平均明度 L*", row["mean_lightness"]),
                ("平均彩度 C*", row["mean_chroma"]),
                ("平均 Heat（Ou 2004）", f'{row["heat_mean"]:+.2f}'),
                ("暖色占比（Heat > 0）", f'{row["heat_warm_ratio"] * 100:.0f}%'),
                ("冷色量", f'{row["cool_amount"]:.2f}'),
                ("暖色占比（自訂門檻）", f'{row["warm_ratio"] * 100:.0f}%'),
                ("　扣掉底色後", f'{row["warm_ratio_no_ground"] * 100:.0f}%'),
                ("無彩色占比", f'{row["neutral_ratio"] * 100:.0f}%'),
                ("外圈顏色", f'{row["edge_color"]} {row["edge_uniformity"] * 100:.0f}%'),
            ))
        flags = "".join(f'<span class="tag">{html.escape(FLAG_LABELS.get(flag, flag))}</span>' for flag in row["flags"])
        trim_outline = ""
        if row.get("trim_box"):
            box_left, box_top, box_right, box_bottom = row["trim_box"]
            trim_outline = (f'<div class="trim-outline" style="left:{box_left * 100:.1f}%;top:{box_top * 100:.1f}%;'
                            f'width:{(box_right - box_left) * 100:.1f}%;height:{(box_bottom - box_top) * 100:.1f}%"></div>')
            flags += f'<span class="tag blue">{TRIMMED_LABEL}</span>'
        if row.get("is_cool_tone"):
            flags += f'<span class="tag">{COOL_TONE_LABEL}</span>'
        cards.append(f"""<article class="card entry">
  <figure class="mount"><div class="picture"><img loading="lazy" src="{relative_url(ROOT / entry['image_path'], page_directory)}" alt="">{trim_outline}</div></figure>
  <div>
    <div class="no">{html.escape(row['id'])}</div>
    <p class="heading">{html.escape(entry.get('title') or '（無標題）')}{year_text}</p>
    <div class="ratio-bar" title="五色占畫面的比例">{ratio_bar}</div>
    <ol class="swatches">{swatches}</ol>
    {values}
    <div class="flags">{flags}</div>
  </div>
</article>""")

    generated_at = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    method = rows_ok[0]["method"] if rows_ok else "（沒有結果）"
    page = f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>色票檢查頁｜設計參考館員</title>
<link rel="stylesheet" href="{relative_url(THEME_CSS_PATH, page_directory)}">
<style>{CHECK_PAGE_STYLE}</style>
</head>
<body>
<header class="band block"><div class="wrap">
  <h1>色票檢查頁</h1>
  <p>從已算出色票的 {len(rows_ok)} 張海報隨機抽 {len(rows_sampled)} 張（抽樣種子 {sample_seed}），圖片旁是程式算出的 5 個主色，
  橫條是 5 色占畫面的比例（照面積由大到小）。下面的色塊照參考卡的排法：標「底色」的（面積最大的淺色低彩度色，
  多半是紙）移到最後，其餘照面積。請用眼睛核對色票像不像這張圖。
  圖上有藍色虛線框、框外變淡的，表示程式把框外當成掃描背景裁掉了，色票只算框內。
  暖冷有兩套：「平均 Heat」與「暖色占比（Heat > 0）」用 Ou 等人 2004 年的公式，正值偏暖、負值偏冷；
  「自訂門檻」是程式原本的算法，留著對照。「外圈顏色」是原圖最外圈最常見的顏色，後面的百分比是外圈有多少像素接近這個顏色。</p>
  <p class="small type">由 src/extract_palette.py 產生 · {html.escape(generated_at)} · 資料 {html.escape(palette_path.name)} ·
  讀取失敗 {len(rows_error)} 張 · 方法 {html.escape(method)}</p>
</div></header>
<main class="band"><div class="wrap sheet">
{chr(10).join(cards)}
</div></main>
</body>
</html>
"""
    page_path.write_text(page, encoding="utf-8")
    return len(rows_sampled)


COOL_PAGE_STYLE = """
.band-heading { display: flex; flex-wrap: wrap; align-items: baseline; gap: .4em 1.2em; margin: 1.8em 0 .8em; }
.band-heading h2 { margin: 0; }
.cool-sheet { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 210px), 1fr)); gap: var(--gap); align-items: start; }
.threshold { margin: 2.2em 0 .6em; background: var(--gray); }
.cool-sheet figure { margin: 0; }
.cool-sheet figcaption { overflow-wrap: anywhere; }   /* 有些館藏號很長又沒有可斷行的地方，不加會把頁面撐寬 */
.cool-sheet .ratio-bar { height: 16px; margin: 6px 0 0; }
"""


def build_cool_page(page_path: pathlib.Path, palette_rows: list[dict], catalog_by_id: dict[str, dict],
                    sample_seed: int, palette_path: pathlib.Path) -> int:
    """冷色對照頁：把海報依 cool_amount 由高到低分段，每段隨機抽幾張，讓人看例子決定門檻。回傳抽出的張數。"""
    rows_ok = sorted((row for row in palette_rows if row["status"] == "ok" and row["id"] in catalog_by_id),
                     key=lambda row: row["id"])
    page_directory = page_path.resolve().parent
    random_generator = random.Random(sample_seed)
    band_lower_edges = COOL_PAGE_BAND_EDGES + [0.0]

    def figure_html(row: dict, caption: str) -> str:
        ratio_bar = "".join(f'<span style="flex:{proportion} 0 0;background:{color}"></span>'
                            for color, proportion in zip(row["colors"], row["proportions"]))
        image_url = relative_url(ROOT / catalog_by_id[row["id"]]["image_path"], page_directory)
        return (f'<figure class="mount"><img loading="lazy" src="{image_url}" alt="">'
                f'<div class="ratio-bar" title="五色占畫面的比例">{ratio_bar}</div>'
                f'<figcaption>{html.escape(row["id"])}<br>{caption}</figcaption></figure>')

    # 最上面一段：冷色量達標、但暖色太多所以不算冷色調的海報，全部列出（依暖色占比由高到低）
    rows_mixed = sorted((row for row in rows_ok if row["cool_amount"] >= COOL_TONE_AMOUNT_MIN
                         and row["heat_warm_ratio"] >= COOL_TONE_WARM_RATIO_MAX),
                        key=lambda row: (-row["heat_warm_ratio"], row["id"]))
    figures_mixed = [figure_html(row, f'<strong>暖色 {row["heat_warm_ratio"] * 100:.0f}%</strong> · 冷色量 {row["cool_amount"]:.2f}'
                                      f' · 平均 Heat {row["heat_mean"]:+.2f}') for row in rows_mixed]
    section_mixed = f"""<section id="mixed">
  <div class="band-heading"><h2>冷暖並用：冷色量達標，但暖色占 {COOL_TONE_WARM_RATIO_MAX * 100:.0f}% 以上，不算冷色調</h2>
  <span class="type">共 {len(rows_mixed)} 張，全部列出，依暖色占比由高到低</span></div>
  <p>這些海報的冷色量都在門檻以上，但畫面裡同時有不少暖色（Heat 大於 0 的顏色），所以不算冷色調
  （使用者 2026-12-20 看這一段決定：暖色占 {COOL_TONE_WARM_RATIO_MAX * 100:.0f}% 以上不算）。</p>
  <div class="cool-sheet">
{chr(10).join(figures_mixed)}
  </div>
</section>
<hr>"""
    sections, count_sampled, count_cumulative, upper_edge = [], 0, 0, None
    for band_index, lower_edge in enumerate(band_lower_edges):
        rows_in_band = [row for row in rows_ok if row["cool_amount"] >= lower_edge
                        and (upper_edge is None or row["cool_amount"] < upper_edge)]
        count_cumulative += len(rows_in_band)
        rows_sampled = sorted(random_generator.sample(rows_in_band, min(COOL_PAGE_SAMPLES_PER_BAND, len(rows_in_band))),
                              key=lambda row: -row["cool_amount"])
        count_sampled += len(rows_sampled)
        band_letter = chr(ord("A") + band_index)
        range_text = (f"{lower_edge:.2f} 以上" if upper_edge is None
                      else f"{lower_edge:.2f}–{upper_edge:.2f}" if lower_edge > 0 else f"{upper_edge:.2f} 以下")
        cumulative_text = (f"冷色量 {lower_edge:.2f} 以上共 {count_cumulative} 張" if lower_edge > 0
                           else "其餘全部（含冷色量為 0 的）")
        figures = [figure_html(row, f'冷色量 {row["cool_amount"]:.2f} · 平均 Heat {row["heat_mean"]:+.2f}'
                                    f' · 彩度 {row["mean_chroma"]:.0f}') for row in rows_sampled]
        sections.append(f"""<section>
  <div class="band-heading"><h2>{band_letter} 段　冷色量 {range_text}</h2>
  <span class="type">這一段 {len(rows_in_band)} 張，下面抽 {len(rows_sampled)} 張</span>
  <span class="tag">{cumulative_text}</span></div>
  <div class="cool-sheet">
{chr(10).join(figures)}
  </div>
</section>""")
        next_lower_edge = band_lower_edges[band_index + 1] if band_index + 1 < len(band_lower_edges) else None
        if lower_edge >= COOL_TONE_AMOUNT_MIN and next_lower_edge is not None and next_lower_edge < COOL_TONE_AMOUNT_MIN:
            count_cool_tone = sum(1 for row in rows_ok if row["is_cool_tone"])
            sections.append(
                f'<div class="ticks threshold"><strong>門檻在這裡：冷色量 {COOL_TONE_AMOUNT_MIN:.2f} 以上，'
                f'而且暖色占比低於 {COOL_TONE_WARM_RATIO_MAX * 100:.0f}%，才算冷色調。</strong>'
                f'這條線以上有 {count_cumulative} 張，扣掉冷暖並用的 {len(rows_mixed)} 張，共 {count_cool_tone} 張算冷色調。'
                f'<span class="small">（使用者 2026-12-20 看這一頁決定）</span></div>')
        upper_edge = lower_edge
    # 品質查核：每張海報都要落在某一段
    if count_cumulative != len(rows_ok):
        print(f"警告：冷色對照頁的分段只涵蓋 {count_cumulative} 張，應為 {len(rows_ok)} 張", file=sys.stderr)

    generated_at = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    page = f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>冷色對照頁｜設計參考館員</title>
<link rel="stylesheet" href="{relative_url(THEME_CSS_PATH, page_directory)}">
<style>{CHECK_PAGE_STYLE}{COOL_PAGE_STYLE}</style>
</head>
<body>
<header class="band block"><div class="wrap">
  <h1>冷色對照頁</h1>
  <p>這一頁用來決定：一張海報的「冷色量」要多高，才說它是冷色調。下面把 {len(rows_ok)} 張海報依冷色量由高到低分成
  {len(band_lower_edges)} 段，每段隨機抽 {COOL_PAGE_SAMPLES_PER_BAND} 張。目前的門檻是冷色量 {COOL_TONE_AMOUNT_MIN:.2f} 以上（灰底那一列標出位置），
  而且暖色占比低於 {COOL_TONE_WARM_RATIO_MAX * 100:.0f}%。分段裡抽到的海報沒有套用暖色條件，所以門檻以上的幾段仍可能出現冷暖並用的海報。</p>
  <p>冷色量的算法：用 Ou 等人 2004 年的公式算每個顏色的 Heat（灰、白、黑是 −0.5），只取比灰更冷的部分，依面積加權加總。
  灰、白、黑與暖色都是 0；顏色越藍、越鮮豔、面積越大，數值越高。圖下的橫條是 5 色占畫面的比例。</p>
  <p class="small type">由 src/extract_palette.py 產生 · {html.escape(generated_at)} · 資料 {html.escape(palette_path.name)} · 抽樣種子 {sample_seed}</p>
</div></header>
<main class="band"><div class="wrap">
{section_mixed}
{chr(10).join(sections)}
</div></main>
</body>
</html>
"""
    page_path.write_text(page, encoding="utf-8")
    return count_sampled + len(rows_mixed)


# ── 主流程 ───────────────────────────────────────────
def main() -> int:
    parser = argparse.ArgumentParser(description="為已下載的海報算 5 個主色，輸出 palette.jsonl 與檢查頁")
    parser.add_argument("--force", action="store_true", help="已有結果的圖也重算（預設跳過）")
    parser.add_argument("--limit", type=int, default=None, help="只處理前 N 張待算的圖（試跑用）")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2), help="平行行程數（預設為核心數的一半）")
    parser.add_argument("--initial-clusters", type=int, default=INITIAL_CLUSTER_COUNT,
                        help=f"k-means 先分幾群再合併成 {PALETTE_COLOR_COUNT} 群（預設 {INITIAL_CLUSTER_COUNT}；設成 {PALETTE_COLOR_COUNT} 等於不合併）")
    parser.add_argument("--output", type=pathlib.Path, default=DEFAULT_PALETTE_PATH, help="色票輸出檔（預設 data/processed/palette.jsonl）")
    parser.add_argument("--check-page", type=pathlib.Path, default=DEFAULT_CHECK_PAGE_PATH, help="檢查頁輸出檔")
    parser.add_argument("--check-sample", type=int, default=CHECK_SAMPLE_SIZE, help=f"檢查頁抽幾張（預設 {CHECK_SAMPLE_SIZE}）")
    parser.add_argument("--check-seed", type=int, default=CHECK_SAMPLE_SEED, help=f"檢查頁抽樣種子（預設 {CHECK_SAMPLE_SEED}）")
    parser.add_argument("--cool-page", type=pathlib.Path, default=DEFAULT_COOL_PAGE_PATH, help="冷色對照頁輸出檔")
    parser.add_argument("--check-only", action="store_true", help="不算色票，只重新產生檢查頁與冷色對照頁")
    parser.add_argument("--no-check", action="store_true", help="不產生檢查頁與冷色對照頁")
    arguments = parser.parse_args()
    if arguments.initial_clusters < PALETTE_COLOR_COUNT:
        parser.error(f"--initial-clusters 不能小於 {PALETTE_COLOR_COUNT}")

    time_start = time.monotonic()
    catalog_downloaded = [entry for entry in read_jsonl(CATALOG_PATH)
                          if entry.get("image_status") == DOWNLOADED_STATUS and entry.get("image_path")]
    catalog_by_id = {entry["id"]: entry for entry in catalog_downloaded}
    # 品質查核：目錄 ID 不可重複，否則色票無法一對一合併回目錄
    if len(catalog_by_id) != len(catalog_downloaded):
        print(f"錯誤：catalog.jsonl 已下載的列有重複 ID（{len(catalog_downloaded)} 列、{len(catalog_by_id)} 個 ID）", file=sys.stderr)
        return 1

    method_current = method_string(arguments.initial_clusters)
    palette_existing = read_existing_palette(arguments.output)
    count_other_method = sum(1 for catalog_id, row in palette_existing.items()
                             if catalog_id in catalog_by_id and row.get("status") == "ok" and row.get("method") != method_current)

    def needs_processing(catalog_id: str) -> bool:
        row = palette_existing.get(catalog_id)
        return arguments.force or row is None or row.get("status") != "ok" or row.get("method") != method_current

    tasks = [] if arguments.check_only else [
        (entry["id"], entry["image_path"], arguments.initial_clusters)
        for entry in catalog_downloaded if needs_processing(entry["id"])]
    if arguments.limit is not None:
        tasks = tasks[:arguments.limit]
    count_skipped = len(catalog_downloaded) - len(tasks)
    print(f"已下載 {len(catalog_downloaded)} 張；這次要算 {len(tasks)} 張，略過 {count_skipped} 張"
          + (f"（其中 {count_other_method} 張是舊參數的結果，會重算）" if count_other_method and not arguments.check_only else ""))

    palette_updated = dict(palette_existing)
    rows_new = []
    if tasks:
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        # 邊算邊追加，中斷後重跑可接續；全部算完再整理成目錄順序
        with arguments.output.open("a", encoding="utf-8") as f, \
                concurrent.futures.ProcessPoolExecutor(max_workers=arguments.workers) as executor:
            for row in executor.map(extract_palette, tasks, chunksize=8):
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                rows_new.append(row)
                palette_updated[row["id"]] = row
                if len(rows_new) % 200 == 0:
                    f.flush()
                    print(f"  {len(rows_new)}/{len(tasks)}（{time.monotonic() - time_start:.0f} 秒）", flush=True)

    palette_rows = [palette_updated[entry["id"]] for entry in catalog_downloaded if entry["id"] in palette_updated]
    count_dropped = len(palette_updated) - len(palette_rows)      # 目錄裡已不是「已下載」的舊列
    if tasks or count_dropped:
        write_palette(arguments.output, palette_rows)

    rows_ok = [row for row in palette_rows if row["status"] == "ok"]
    rows_error = [row for row in palette_rows if row["status"] == "error"]
    count_missing = len(catalog_downloaded) - len(palette_rows)
    seconds = time.monotonic() - time_start
    print(f"這次處理 {len(rows_new)} 張：成功 {sum(1 for row in rows_new if row['status'] == 'ok')}、"
          f"失敗 {sum(1 for row in rows_new if row['status'] == 'error')}，花了 {seconds:.1f} 秒")
    print(f"{arguments.output} 目前共 {len(palette_rows)} 列：ok {len(rows_ok)}、error {len(rows_error)}"
          + (f"；移除 {count_dropped} 列（目錄裡已不是已下載）" if count_dropped else ""))
    print(f"  flags：{dict(collections.Counter(flag for row in rows_ok for flag in row['flags']))}")
    rows_uniform_edge = [row for row in rows_ok if row.get("edge_uniformity", 0) >= EDGE_UNIFORM_MIN]
    count_dark_edge = sum(1 for row in rows_uniform_edge if hex_to_lab(row["edge_color"])[0] < EDGE_DARK_LIGHTNESS_MAX)
    print(f"  外圈是同一種底色（一致度 ≥ {EDGE_UNIFORM_MIN}）：{len(rows_uniform_edge)} 張，其中深色外圈（L* < {EDGE_DARK_LIGHTNESS_MAX:.0f}）{count_dark_edge} 張")
    print(f"  文獻公式（Ou 等 2004）：heat_mean > 0 的 {sum(1 for row in rows_ok if row.get('heat_mean', -1) > 0)} 張；"
          f"heat_warm_ratio ≥ 0.8 的 {sum(1 for row in rows_ok if row.get('heat_warm_ratio', 0) >= 0.8)} 張、"
          f"≥ 0.5 的 {sum(1 for row in rows_ok if row.get('heat_warm_ratio', 0) >= 0.5)} 張")
    print(f"  冷色調（cool_amount ≥ {COOL_TONE_AMOUNT_MIN} 且 heat_warm_ratio < {COOL_TONE_WARM_RATIO_MAX}）：{sum(1 for row in rows_ok if row.get('is_cool_tone'))} 張")
    print(f"  有底色（ground_index 不是 null）：{sum(1 for row in rows_ok if row.get('ground_index') is not None)} 張；"
          f"warm_ratio ≥ 0.8：{sum(1 for row in rows_ok if row['warm_ratio'] >= 0.8)} 張，"
          f"warm_ratio_no_ground ≥ 0.8：{sum(1 for row in rows_ok if row.get('warm_ratio_no_ground', 0) >= 0.8)} 張")
    print(f"  裁掉掃描背景：{sum(1 for row in rows_ok if row.get('trim_box'))} 張")
    if rows_error:
        print(f"  失敗原因：{dict(collections.Counter(row['error'].split(':')[0] for row in rows_error))}")
        for row in rows_error[:20]:
            print(f"    {row['id']}  {row['error']}")
    # 品質查核：每一張已下載的圖都要有一列（ok 或 error）
    if count_missing:
        print(f"警告：還有 {count_missing} 張已下載的圖沒有結果（用了 --limit 或 --check-only？）", file=sys.stderr)

    if not arguments.no_check:
        # 目錄裡標了 excluded 的項目（不是海報等）不放進檢查頁；色票仍然有算
        catalog_for_pages = {catalog_id: entry for catalog_id, entry in catalog_by_id.items() if not entry.get("excluded")}
        print(f"  檢查頁跳過目錄裡 excluded 的 {len(catalog_by_id) - len(catalog_for_pages)} 張")
        count_sampled = build_check_page(arguments.check_page, palette_rows, catalog_for_pages,
                                         arguments.check_sample, arguments.check_seed, arguments.output)
        print(f"檢查頁 {arguments.check_page}：抽 {count_sampled} 張")
        if rows_ok and all("cool_amount" in row for row in rows_ok):
            count_cool_sampled = build_cool_page(arguments.cool_page, palette_rows, catalog_for_pages, arguments.check_seed, arguments.output)
            print(f"冷色對照頁 {arguments.cool_page}：共 {count_cool_sampled} 張圖（分段抽樣加上冷暖並用的那一段）")
        else:
            print("冷色對照頁沒有產生：有些列是舊參數的結果，沒有 cool_amount（先不加 --check-only 重跑一次）", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
