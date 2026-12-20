"""chatbot 介面（Streamlit）。

版面原則（docs/service-design.md 第 7 節）：
    左欄是館藏：這次找到的海報圖片與資料。右欄是對話：使用者的輸入與館員的回答。
    兩欄之間用留白分開。回答裡提到的作品，只要圖庫裡有圖，左欄就要放出來。
外觀照 docs/visual-language.md，樣式來自 src/ui/theme.css 加上本檔最後的 Streamlit 對應規則。

執行（在專案根目錄）：
    .venv/bin/streamlit run src/app.py --server.address 127.0.0.1

可用環境變數調整（都有預設值）：
    CHAT_MODEL、CHAT_EFFORT、PROMPT_VERSION
    MAX_TURNS_PER_SESSION   一場對話最多幾輪（預設 12）
    MAX_TURNS_PER_DAY       全站一天最多幾輪（預設 400），用來擋住突然湧入的用量
"""

import html
import io
import json
import os
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chatbot  # noqa: E402
import retrieval  # noqa: E402

ROOT = chatbot.ROOT
MODEL = os.getenv("CHAT_MODEL", chatbot.DEFAULT_MODEL)
EFFORT = os.getenv("CHAT_EFFORT", chatbot.DEFAULT_EFFORT)
PROMPT_VERSION = os.getenv("PROMPT_VERSION", chatbot.DEFAULT_PROMPT_VERSION)
MAX_TURNS_PER_SESSION = int(os.getenv("MAX_TURNS_PER_SESSION", "12"))
MAX_TURNS_PER_DAY = int(os.getenv("MAX_TURNS_PER_DAY", "400"))
MAX_INPUT_CHARS = 300
LOG_DIR = ROOT / "output" / "app_sessions"  # 含使用者輸入，不進 git

ID_PATTERN = r"(?:rijks|met|si|euro|jps|commons|loc|wellcome|pm):[^\s)）,，、]+"
STARTERS = [
    "我要做一張系上講座海報，想要有質感但不要太嚴肅",
    "我想看更多現代的中文海報，去哪裡找？",
    "包浩斯風格的音樂會海報，放在電子看板上",
]

st.set_page_config(page_title="設計參考館員", layout="wide", initial_sidebar_state="collapsed")


# ── 資源 ────────────────────────────────────────────────────────────────
@st.cache_resource(show_spinner="正在打開館藏（第一次要等幾秒）……")
def get_retriever():
    return retrieval.get_shared()  # 容器裡已由 src/serve.py 在啟動時先載入；本機則是這裡第一次呼叫時才載入


@st.cache_data(show_spinner=False, max_entries=600)
def thumb(image_path, side):
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    im = Image.open(ROOT / image_path)
    im.draft("RGB", (side * 2, side * 2))
    im = im.convert("RGB")
    im.thumbnail((side, side))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=82)
    return buf.getvalue()


def theme_css():
    """讀 theme.css 與 app.css，合成一段可以注入 Streamlit 的樣式。

    Streamlit 會過濾注入的 HTML：<style> 的內容只要出現像標籤的字串（theme.css 的紙紋是內嵌 SVG，
    裡面有 <svg …>）就整段丟掉。所以把 url("data:image/svg+xml…") 裡的 < 和 > 換成 %3C、%3E，
    瀏覽器讀起來一樣，檔案本身不用改。
    """
    css = (ROOT / "src" / "ui" / "theme.css").read_text(encoding="utf-8")
    css = re.sub(r'url\("data:image/svg\+xml[^"]*"\)',
                 lambda m: m.group(0).replace("<", "%3C").replace(">", "%3E"), css)
    css += "\n" + (ROOT / "src" / "ui" / "app.css").read_text(encoding="utf-8")
    if "<" in css:
        raise ValueError("樣式裡還有 < 字元，注入後會被 Streamlit 丟掉")
    return css


def today():
    return datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y%m%d")


def daily_count(add=0):
    """讀（並視需要增加）今天全站的對話輪數。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = LOG_DIR / f"usage_{today()}.json"
    try:
        n = json.loads(path.read_text(encoding="utf-8")).get("turns", 0)
    except Exception:
        n = 0
    if add:
        n += add
        path.write_text(json.dumps({"turns": n}), encoding="utf-8")
    return n


def save_record(record):
    folder = LOG_DIR / today()
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"{st.session_state.sid}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


# ── 狀態 ────────────────────────────────────────────────────────────────
retriever = get_retriever()
ss = st.session_state
if "chat" not in ss:
    ss.sid = uuid.uuid4().hex[:12]
    ss.chat = chatbot.ChatSession(retriever, None, PROMPT_VERSION, MODEL, EFFORT)
    ss.history = []  # 畫面上的對話：{"role", "text"}；館員的回答另有 "finds"（這一輪的檢索結果）
    ss.ref = None  # 使用者選的參考作品 id（像這張，但……）
    ss.pending = None  # 由按鈕送出的輸入
    ss.job = None  # 等著送給館員的一輪：(給模型的文字, 畫面上顯示的文字)


def pick_reference(item_id):
    ss.ref = item_id


def clear_reference():
    ss.ref = None


def queue_input(text):
    ss.pending = text


def e(text):
    return html.escape(str(text or ""))


def strip_ids(text):
    """回答裡的作品 id 是給介面對圖用的，顯示時拿掉。"""
    return re.sub(r"\s*[（(]\s*(?:id[:：]\s*)?" + ID_PATTERN + r"\s*[）)]", "", text)


def parse_reasons(text, ids):
    """從回答的「範例」清單裡，取出館員對每張圖寫的理由：{id: 理由}。"""
    out = {}
    lines = text.split("\n")
    for n, line in enumerate(lines):
        for item_id in ids:
            if item_id in out or item_id not in line:
                continue
            after = re.sub(r"^[\s）)\*]*[：:—–\-]?\s*", "", line.split(item_id, 1)[1])
            parts = [after] if after.strip() else []
            for nxt in lines[n + 1 :]:
                t = nxt.strip()
                if not t or t.startswith("#") or re.match(r"^\d+[.、)]", t) or re.search(ID_PATTERN, t):
                    break
                if "http" in t or "｜" in t:  # 第 1 版提示會寫的作者／連結那幾行
                    continue
                parts.append(re.sub(r"^[-*•]\s*(為什麼符合[^：:]*[：:])?\s*", "", t))
            out[item_id] = " ".join(x.strip() for x in parts).replace("**", "").strip()
    return out


def cited_ids(text, shown):
    return [i for i in dict.fromkeys(re.findall(ID_PATTERN, text)) if i in shown]


# ── 左欄：館藏 ──────────────────────────────────────────────────────────
def swatches(c):
    colors = [x for x in (c.get("colors") or []) if x != c.get("ground_color")]
    cells = "".join(f'<span class="sw" style="background:{e(x)}" title="{e(x)}"></span>' for x in colors)
    if c.get("ground_color"):
        cells += f'<span class="sw ground" style="background:{e(c["ground_color"])}" title="底色 {e(c["ground_color"])}"></span>'
    codes = " ".join(colors) + (f'　底色 {c["ground_color"]}' if c.get("ground_color") else "")
    return f'<div class="swatches">{cells}</div><div class="codes">{e(codes)}</div>'


def zoomable(c, key, side, interactive, reason=None, number=None):
    """一張可以點開詳細卡的圖：圖上疊一顆透明的按鈕（樣式在 app.css 的 zoom_）。"""
    if not interactive:
        st.image(thumb(c["image_path"], side), width="stretch")
        return
    with st.container(key=f"zoom_{key}"):
        st.image(thumb(c["image_path"], side), width="stretch")
        if st.button(f"放大看 {c['title'][:30]}", key=f"open_{key}"):
            _to_open.append((c["id"], reason, number))


_to_open = []  # 這一次執行裡被點開的圖；在頁面最後打開詳細卡


def render_example(c, number, key, interactive=True, reason=None):
    with st.container(key=f"mount_{key}" if interactive else f"mount_{key}_{next_static()}"):
        zoomable(c, key, 720, interactive, reason, number)
        st.html(
            f'<div class="cap">{number} · {e(c["id"])} · {e(c["year"])}</div>'
            f'<div class="ttl">{e(c["title"])}</div>'
            f'<div class="leader"><span>作者</span><span class="dots"></span><span>{e(c["creator"])}</span></div>'
            f'<div class="leader"><span>典藏</span><span class="dots"></span><span>{e((c["institution"] or "")[:60])}</span></div>'
            f"{swatches(c)}"
            f'<div class="src"><span class="stamp">{e(c["license"])}</span>'
            f'<a href="{e(c["url"])}" target="_blank" rel="noopener">原始頁面</a></div>'
        )
        if interactive:
            st.button("像這張，但……", key=f"ref_{key}", on_click=pick_reference, args=(c["id"],), width="stretch")


def render_small(c, key, interactive=True):
    with st.container(key=f"small_{key}" if interactive else f"small_{key}_{next_static()}"):
        zoomable(c, f"s_{key}", 300, interactive)
        st.html(f'<div class="cap">{e(c["id"])} · {e(c["year"])}</div>')
        if interactive:
            st.button("選這張", key=f"refs_{key}", on_click=pick_reference, args=(c["id"],), width="stretch")


_static = [0]


def next_static():
    """生成中的畫面會重畫好幾次；每次給容器一個不重複的尾碼。"""
    _static[0] += 1
    return f"s{_static[0]}"


def render_find(find, turn, live=False, interactive=True):
    """一次檢索的結果：被引用的範例放大圖，其餘候選放小圖。"""
    query = find["input"].get("query_zh") or find["input"].get("query_en") or ""
    ref = find["input"].get("reference_id")
    label = f"像 {ref}，但{query}" if ref else query
    st.html(f'<div class="findhead"><span class="tag">第 {turn} 輪</span> <span class="type">{e(label)}</span></div>')
    cands = find["candidates"]
    if not cands:
        st.html('<p class="small">這次沒有找到候選。</p>')
        return
    cited = [c for i in find.get("cited", []) for c in cands if c["id"] == i]
    rest = [c for c in cands if c["id"] not in {x["id"] for x in cited}]
    if live:
        st.html(f'<p class="small">找到 {len(cands)} 張，館員正在挑選……</p>')
        rest, cited = cands, []
    for start in range(0, len(cited), 2):
        cols = st.columns(2, gap="medium")
        for col, (n, c) in zip(cols, list(enumerate(cited, 1))[start : start + 2]):
            with col:
                render_example(c, n, f"{turn}_{find['n']}_{n}", interactive, (find.get("reasons") or {}).get(c["id"]))
    if rest:
        if cited:
            st.html('<hr class="rule-dots"><p class="small">同一次也找到這些：</p>')
        for start in range(0, len(rest), 4):
            cols = st.columns(4, gap="small")
            for col, c in zip(cols, rest[start : start + 4]):
                with col:
                    render_small(c, f"{turn}_{find['n']}_{c['id']}", interactive and not live)


def render_archive(live_find=None, live_turn=None, interactive=True):
    """左欄的館藏窗格：固定高度、自己捲動。窗格的 key 帶著檢索次數，
    所以每次有新結果就是一個新的窗格，會從最上面（最新的結果）開始顯示。"""
    n_finds = sum(len(m.get("finds", [])) for m in ss.history) + (1 if live_find is not None else 0)
    key = f"archive_{n_finds}" if interactive else f"archive_{n_finds}_{next_static()}"
    with st.container(key=key, height=600):
        _render_archive(live_find, live_turn, interactive)


def _render_archive(live_find, live_turn, interactive):
    shown_any = False
    if live_find is not None:
        render_find(live_find, live_turn, live=True)
        shown_any = True
    for turn in range(len(ss.history) - 1, -1, -1):
        for find in ss.history[turn].get("finds", []):
            if shown_any:
                st.html('<hr class="rule-double">')
            render_find(find, ss.history[turn]["turn"], interactive=interactive)
            shown_any = True
    if not shown_any:
        st.html(
            '<div class="emptyshelf"><p>找到的海報會放在這裡。</p>'
            f'<p class="small">館藏是博物館與圖書館開放授權的海報，共 {archive_size():,} 張，多為歷史作品。'
            "範例是用來看懂一種設計做法長什麼樣子，不是讓人照抄。</p></div>"
        )


@st.cache_data(show_spinner=False)
def archive_size():
    return sum(1 for i in retriever.ids if not (retriever.catalog.get(i, {}).get("duplicate_of") or retriever.catalog.get(i, {}).get("excluded")))


# ── 詳細卡：點圖放大 ────────────────────────────────────────────────────
def annotation_rows(c):
    """詳細卡裡「AI 看圖標註」那一段要顯示的 (欄名, 內容)。沒有標註時回傳空清單。

    資料來自離線標註（src/annotate_catalog.py），是模型看圖標的，可能有誤，所以介面上要標明。
    版面不顯示（重跑結果不穩定）；氛圍不顯示（類別名稱取自書籍，公開顯示前要先確認）。
    印製方式只有館方寫明或從圖片看得出來時才有值，並附上依據。
    """
    ann = c.get("annotation") or {}
    join = lambda k: "、".join(ann.get(k) or [])
    process = join("print_process")
    if process and ann.get("print_process_basis"):
        process += f"（{ann['print_process_basis']}）"
    rows = [("物件類型", join("object_type")), ("風格", join("style")), ("主視覺", join("image_type")),
            ("描繪手法", join("drawing")), ("印製方式", process), ("字體", join("type_class")),
            ("用途", join("purpose")), ("圖說", c.get("caption"))]
    return [(k, v) for k, v in rows if v]


@st.dialog("館藏卡", width="large")
def show_detail(item_id, reason=None, number=None):
    """像圖庫檢視頁的詳細卡：左邊大圖，右邊資料；館員選這張的理由放在右邊。"""
    c = ss.chat.shown.get(item_id)
    item = retriever.catalog.get(item_id, {})
    if not c:
        st.html('<p class="small">找不到這件作品的資料。</p>')
        return
    a, b = st.columns([10, 11], gap="large")
    with a:
        with st.container(key="detail_mount"):
            st.image(thumb(c["image_path"], 1400), width="stretch")
            st.html(f'<div class="cap">{e(item.get("source") or c["institution"])} · {e(c["license"])}</div>')
    with b:
        rows = [("作者", c["creator"]), ("年代", item.get("date_text") or c["year"]), ("尺寸", item.get("dimensions")),
                ("來源", item.get("credit") or item.get("source")), ("授權", c["license"])]
        def row(k, v):
            v = str(v)
            if len(v) > 46:  # 太長的值排不進引線那一行：改成欄名在上、內容在下
                v = v[:220] + ("……" if len(v) > 220 else "")
                return f'<div class="longrow"><span class="type">{e(k)}</span><p>{e(v)}</p></div>'
            return f'<div class="leader"><span>{e(k)}</span><span class="dots"></span><span>{e(v)}</span></div>'

        leaders = "".join(row(k, v) for k, v in rows if v)
        ai_rows = annotation_rows(c)
        ai = ('<div class="cap">以下由 AI 看圖標註，可能有誤</div>' + "".join(row(k, v) for k, v in ai_rows)) if ai_rows else ""
        why = ""
        if reason:
            label = f"為什麼選這張（範例 {number}）" if number else "為什麼選這張"
            why = f'<div class="why ticks"><div class="type">{e(label)}</div><p>{e(reason)}</p></div>'
        desc = ""
        if item.get("description"):
            lang = f'<div class="cap">館方說明原文（{e(item.get("description_lang") or "語言不明")}）</div>'
            desc = f'<p class="desc">{e(item["description"][:700])}</p>{lang}'
        st.html(
            f'<div class="cap">No. {e(c["id"])}</div><h2 class="dtitle">{e(c["title"])}</h2><hr class="rule-dots">'
            f"{leaders}{why}{swatches(c)}{ai}{desc}"
            f'<p class="dlink"><a href="{e(c["url"])}" target="_blank" rel="noopener">在原站查看作品頁</a></p>'
        )
        x, y = st.columns(2)
        if x.button("像這張，但……", key="detail_ref", width="stretch"):
            ss.ref = item_id
            st.rerun()
        if y.button("關閉", key="detail_close", width="stretch"):
            st.rerun()


# ── 右欄：對話 ──────────────────────────────────────────────────────────
def render_message(m):
    if m["role"] == "user":
        st.html(f'<div class="ask"><span class="type">你</span><p>{e(m["text"])}</p></div>')
    else:
        st.html('<div class="who"><span class="type">館員</span></div>')
        st.markdown(strip_ids(m["text"]) or "（沒有回答）")
        if m.get("error"):
            st.html(f'<p class="small">出了點問題：{e(m["error"])}</p>')


def run_turn(api_text, display_text, left_slot, right_box):
    """送出一輪：右欄逐字顯示回答，左欄在找到圖的當下先放出來。"""
    turn = ss.chat.turns + 1
    ss.history.append({"role": "user", "text": display_text, "turn": turn})
    with right_box:
        render_message(ss.history[-1])
        st.html('<div class="who"><span class="type">館員</span></div>')
        status = st.empty()
        body = st.empty()
    status.html('<p class="small">館員正在想……</p>')
    text, finds, error, record = "", [], None, None
    for ev in ss.chat.send(api_text):
        if ev["type"] == "text":
            text += ev["text"]
            status.empty()
            body.markdown(strip_ids(text))
        elif ev["type"] == "search":
            finds.append({"n": len(finds) + 1, "input": ev["input"], "candidates": [], "cited": []})
            status.html(f'<p class="small">館員正在查館藏：{e(ev["input"].get("query_zh") or "")}</p>')
        elif ev["type"] == "candidates":
            finds[-1]["candidates"] = ev["candidates"]
            with left_slot.container():
                render_archive(live_find=finds[-1], live_turn=turn, interactive=False)
            status.html(f'<p class="small">找到 {len(ev["candidates"])} 張，館員正在挑選並整理……</p>')
        elif ev["type"] == "error":
            error = ev["message"]
        elif ev["type"] == "done":
            record = ev["record"]
    for f in finds:
        f["cited"] = cited_ids(text, {c["id"] for c in f["candidates"]})
        f["reasons"] = parse_reasons(text, f["cited"])
    ss.history.append({"role": "assistant", "text": text, "turn": turn, "finds": finds, "error": error})
    if record:
        record["session"] = ss.sid
        record["display_user"] = display_text
        save_record(record)
    daily_count(add=1)


# ── 版面 ────────────────────────────────────────────────────────────────
st.html(f"<style>{theme_css()}</style>")

st.html(
    '<header class="masthead"><h1>設計參考館員</h1>'
    '<p class="type">說出你想做的海報，館員會追問、找館藏、整理成一張參考卡。</p></header>'
)

left, right = st.columns([11, 9], gap="large")
with left:
    st.html('<div class="colhead"><span class="type">館藏</span></div>')
    left_slot = st.empty()
with right:
    st.html('<div class="colhead"><span class="type">對話</span></div>')
    # 高度由 app.css 改成跟著視窗；還沒有對話時用矮的版本，把位置留給起始句
    right_box = st.container(key="conversation" if ss.history or ss.job else "conversation_empty", height=420, autoscroll=True)
    controls = st.empty().container()  # 包在 st.empty 裡：回答中換成「請稍候」時，舊的輸入欄會立刻消失

over_session = ss.chat.turns >= MAX_TURNS_PER_SESSION
over_day = daily_count() >= MAX_TURNS_PER_DAY

with right_box:
    if not ss.history:
        st.html('<p class="hello">想做什麼樣的海報？可以直接描述，或從下面選一句開始。</p>')
    for m in ss.history:
        render_message(m)

user_text = None
with controls:
    if ss.job:
        st.html('<p class="small">館員回答中，請稍候……</p>')
    elif over_day:
        st.html('<p class="small">今天的服務量已經用完了，請明天再來。</p>')
    elif over_session:
        st.html(f'<p class="small">這場對話已經到 {MAX_TURNS_PER_SESSION} 輪的上限。重新整理頁面可以開始新的對話。</p>')
    else:
        if not ss.history and not ss.pending:
            for n, s in enumerate(STARTERS):
                st.button(s, key=f"starter_{n}", on_click=queue_input, args=(s,), width="stretch")
        if ss.ref and ss.ref in ss.chat.shown:
            c = ss.chat.shown[ss.ref]
            a, b = st.columns([5, 1], vertical_alignment="center")
            a.html(f'<div class="refchip ticks"><span class="type">像這張</span> {e(c["title"][:40])}<br><span class="cap">{e(c["id"])}</span></div>')
            b.button("取消", key="clear_ref", on_click=clear_reference)
            placeholder = "想怎麼改？例如：暖一點、字再大一點"
        else:
            placeholder = "描述你想做的海報……"
        # 不用 st.chat_input：它按 Enter 就送出，用中文輸入法選字時會誤送。
        # 改成表單：Enter 只換行，按「送出」或 ⌘／Ctrl＋Enter 才送出。
        with st.form("ask", clear_on_submit=True, border=False):
            typed = st.text_area("輸入", placeholder=placeholder, key="input_text", max_chars=MAX_INPUT_CHARS,
                                 height=84, label_visibility="collapsed")
            a, b = st.columns([3, 1], vertical_alignment="center")
            a.html('<p class="hint type">Enter 換行；按「送出」或 ⌘／Ctrl＋Enter 送出</p>')
            sent = b.form_submit_button("送出", width="stretch")
        user_text = typed if sent else None
        if ss.pending and not user_text:
            user_text, ss.pending = ss.pending, None

if ss.job:
    # 這一次執行專門用來回答：輸入欄已經換成「回答中」，左欄先畫不能按的版本
    api_text, display_text = ss.job
    with left_slot.container():
        render_archive(interactive=False)
    run_turn(api_text, display_text, left_slot, right_box)
    ss.job = None
    st.rerun()
elif user_text:
    user_text = user_text.strip()[:MAX_INPUT_CHARS]
    if user_text:
        if ss.ref and ss.ref in ss.chat.shown:
            title = ss.chat.shown[ss.ref]["title"][:30]
            ss.job = (f"像這張（id：{ss.ref}），但{user_text}", f"像〈{title}〉，但{user_text}")
            ss.ref = None
        else:
            ss.job = (user_text, user_text)
        st.rerun()
    with left_slot.container():
        render_archive()
else:
    with left_slot.container():
        render_archive()

if _to_open and not ss.job:
    show_detail(*_to_open[-1])

st.html(
    f'<div class="colophon type">系統提示 {e(ss.chat.prompt_version)} · {e(MODEL)} · 檢索 {e(retrieval.METHOD)}'
    "　｜　授權請以各作品的原始頁面為準；館員不判斷能不能商用。</div>"
)
