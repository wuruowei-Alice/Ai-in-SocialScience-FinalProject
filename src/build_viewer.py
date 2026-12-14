"""產生圖庫檢視頁：讀統一目錄，輸出一個用瀏覽器直接打開的 HTML。

讀：data/processed/catalog.jsonl、catalog_meta.json（先跑 src/build_catalog.py）
寫：data/processed/viewer.html（本機用，不進 git、不發布；圖片以相對路徑讀 data/raw/）

外觀依 docs/visual-language.md，直接引用 src/ui/theme.css。

用法：python3 src/build_viewer.py
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
OUT = PROCESSED / "viewer.html"

TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>圖庫檢視</title>
<link rel="stylesheet" href="../../src/ui/theme.css">
<style>
.top { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr); gap: var(--gap); align-items: start; }
.big { font: 600 clamp(40px, 6vw, 64px)/1 var(--serif); }
.stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 18px 28px; }
.stats .type { display: block; font-size: 13px; color: var(--ink-soft); }
.stats b { font: 600 28px/1.1 var(--serif); }
.bars { display: grid; gap: 3px; margin-top: 14px; }
.bar { display: grid; grid-template-columns: 4.5em minmax(0, 1fr) 3em; gap: 8px; align-items: center; font: 13px/1.2 var(--type); }
.bar i { display: block; height: 9px; background: var(--ink); }
.bar span:last-child { text-align: end; color: var(--ink-soft); }
.filters { display: flex; flex-wrap: wrap; gap: 14px 22px; align-items: end; }
.filters label { display: block; font-family: var(--type); font-size: 13px; color: var(--ink-soft); }
.filters input[type=search] { width: min(100%, 320px); }
.seg { display: flex; flex-wrap: wrap; gap: 8px; }
.seg button { min-height: 40px; font-size: 14px; box-shadow: 1px 1px 0 var(--ink); }
.count { font-family: var(--type); font-size: 14px; color: var(--ink-soft); margin: 18px 0 14px; }
.grid { display: grid; gap: 22px; grid-template-columns: repeat(auto-fill, minmax(min(100%, 180px), 1fr)); }
.item { margin: 0; cursor: pointer; display: flex; flex-direction: column; }
.item:focus-visible { outline: 2px dotted var(--blue-ink); outline-offset: 4px; }
.item .pic { aspect-ratio: 3 / 4; display: grid; place-items: center; overflow: hidden; background: var(--paper-deep); }
.item .pic img { width: 100%; height: 100%; object-fit: contain; }
.item .t { font-size: 14px; line-height: 1.4; margin-top: 6px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.more { margin: 28px auto 0; display: block; }
dialog { border: 0; padding: 0; background: transparent; max-width: min(960px, 94vw); width: 100%; }
dialog::backdrop { background: rgba(42, 38, 34, .45); }
.detail { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.15fr); gap: var(--gap); max-height: 88vh; overflow: auto; }
.detail .leader { padding-block: 3px; }
.detail .leader > :last-child { overflow-wrap: anywhere; }
.detail .desc { font-size: 15px; color: var(--ink-soft); }
.close { position: sticky; top: 0; float: right; min-height: 40px; }
@media (max-width: 720px) { .top, .detail { grid-template-columns: minmax(0, 1fr); } }
</style>
</head>
<body>

<header class="band block"><div class="wrap top">
  <div>
    <p class="type">設計參考館員 · 圖庫檢視 · 目錄產生於 <span id="built"></span></p>
    <h1>圖庫裡有 <span id="total"></span> 件海報</h1>
    <p class="small" style="margin:0">本機檢視用，資料來自 data/processed/catalog.jsonl。只留連結的作品不下載圖片（DECISIONS 第 6 筆）。</p>
  </div>
  <div>
    <div class="stats" id="stats"></div>
    <div class="bars" id="decades"></div>
  </div>
</div></header>

<main class="band"><div class="wrap">
  <div class="filters">
    <div><label for="q">搜尋標題、作者、說明、編號</label><input id="q" type="search" placeholder="例如 tentoonstelling、1975"></div>
    <div><label for="src">來源</label><select id="src"></select></div>
    <div><label for="dec">年代</label><select id="dec"></select></div>
    <div><label>圖片</label><div class="seg" id="status"></div></div>
  </div>
  <hr class="rule-dots">
  <p class="count" id="count"></p>
  <div class="grid" id="grid"></div>
  <button type="button" class="more" id="more">再顯示 60 件</button>
</div></main>

<dialog id="dlg"><div class="card detail" id="detail"></div></dialog>

<script id="data" type="application/json">__DATA__</script>
<script id="meta" type="application/json">__META__</script>
<script>
{
  const items = JSON.parse(document.getElementById("data").textContent);
  const meta = JSON.parse(document.getElementById("meta").textContent);
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const $ = id => document.getElementById(id);
  const STATUS = { downloaded: "已下載", allowed_not_downloaded: "可下載、未抽到", link_only: "只留連結" };
  const LICENSE = u => !u ? "授權不明" : u.includes("publicdomain/mark") ? "PDM 1.0" : u.includes("publicdomain/zero") ? "CC0"
    : u.includes("licenses/by/") ? "CC BY" : u.includes("InC") ? "In Copyright" : u;
  const img = e => "../../" + e.image_path;
  const PAGE = 60;
  let shown = PAGE, status = "downloaded";  // 預設先看有圖的

  $("built").textContent = (meta.built_at || "").slice(0, 16).replace("T", " ");
  $("total").textContent = meta.total.toLocaleString();
  const stat = (label, n) => `<div><span class="type">${esc(label)}</span><b>${esc(n)}</b></div>`;
  $("stats").innerHTML = Object.entries(meta.by_image_status).map(([k, n]) => stat(STATUS[k] || k, n)).join("")
    + Object.entries(meta.by_source).map(([k, n]) => stat("來源 · " + k, n)).join("")
    + stat("缺欄位", Object.values(meta.problems).reduce((a, b) => a + b, 0));
  const decs = Object.entries(meta.by_decade).filter(([k]) => k !== "None");
  const max = Math.max(...decs.map(([, n]) => n));
  $("decades").innerHTML = decs.map(([k, n]) =>
    `<div class="bar"><span>${esc(k)}s</span><span><i style="width:${(n / max * 100).toFixed(1)}%"></i></span><span>${n}</span></div>`).join("");

  $("src").innerHTML = `<option value="">全部</option>` + Object.keys(meta.by_source).map(s => `<option>${esc(s)}</option>`).join("");
  $("dec").innerHTML = `<option value="">全部</option>` + decs.map(([k]) => `<option value="${esc(k)}">${esc(k)}s</option>`).join("")
    + `<option value="none">缺年代</option>`;
  const segs = [["all", "全部"], ...Object.entries(STATUS)];
  $("status").innerHTML = segs.map(([k, l]) => `<button type="button" data-s="${k}" aria-pressed="${k === status}">${l}</button>`).join("");

  function filtered() {
    const q = $("q").value.trim().toLowerCase(), src = $("src").value, dec = $("dec").value;
    return items.filter(e =>
      (status === "all" || e.image_status === status) &&
      (!src || e.source === src) &&
      (!dec || (dec === "none" ? e.decade == null : String(e.decade) === dec)) &&
      (!q || [e.title, e.creator, e.description, e.id, e.date_text].join(" ").toLowerCase().includes(q)));
  }
  function pic(e) {
    if (e.image_status === "downloaded") return `<div class="pic"><img loading="lazy" src="${esc(img(e))}" alt=""></div>`;
    return `<div class="pic mount empty" style="box-shadow:none;padding:0"><span class="stamp">${esc(e.image_status === "link_only" ? LICENSE(e.license_url) + " · 只留連結" : "未下載")}</span></div>`;
  }
  function render() {
    const list = filtered();
    $("count").textContent = `顯示 ${Math.min(shown, list.length)} / ${list.length} 件（目錄共 ${items.length} 件）`;
    $("grid").innerHTML = list.slice(0, shown).map((e, i) =>
      `<figure class="item mount" tabindex="0" data-id="${esc(e.id)}">${pic(e)}
        <figcaption>${esc(e.id)}<br>${esc(e.date_text || "年代不明")} · ${esc(e.source)}</figcaption>
        <div class="t">${esc(e.title)}</div></figure>`).join("");
    $("more").hidden = shown >= list.length;
  }
  function open(id) {
    const e = items.find(x => x.id === id); if (!e) return;
    const row = (k, v) => v ? `<div class="leader"><span>${esc(k)}</span><span class="dots"></span><span>${esc(v)}</span></div>` : "";
    $("detail").innerHTML = `
      <div>${e.image_status === "downloaded"
        ? `<figure class="mount" style="margin:0"><img src="${esc(img(e))}" alt="${esc(e.title)}"><figcaption>${esc(e.credit)} · ${esc(LICENSE(e.license_url))}</figcaption></figure>`
        : `<figure class="mount empty" style="margin:0"><span class="stamp">${esc(LICENSE(e.license_url))}</span></figure>`}</div>
      <div>
        <button type="button" class="close" id="x">關閉</button>
        <div class="no">No. ${esc(e.id)}</div>
        <h3 style="margin-top:.3em">${esc(e.title)}</h3>
        <hr class="rule-dots" style="margin:.6em 0">
        ${row("作者", e.creator)}${row("年代", e.date_text)}${row("尺寸", e.dimensions)}${row("來源", e.source)}
        ${row("授權", LICENSE(e.license_url))}${row("圖片", STATUS[e.image_status])}${row("檔案", e.image_path)}
        ${e.problems.length ? row("缺欄位", e.problems.join("、")) : ""}
        ${e.description ? `<p class="desc" style="margin-top:12px">${esc(e.description)}<br><span class="type small">原文（${esc(e.description_lang || "?")}）</span></p>` : ""}
        <p style="margin:12px 0 0"><a href="${esc(e.page_url)}" target="_blank" rel="noopener">在原站查看作品頁</a></p>
      </div>`;
    $("x").addEventListener("click", () => $("dlg").close());
    $("dlg").showModal();
  }

  ["q", "src", "dec"].forEach(id => $(id).addEventListener("input", () => { shown = PAGE; render(); }));
  $("status").addEventListener("click", ev => {
    const b = ev.target.closest("button"); if (!b) return;
    status = b.dataset.s; shown = PAGE;
    [...$("status").children].forEach(x => x.setAttribute("aria-pressed", String(x === b)));
    render();
  });
  $("more").addEventListener("click", () => { shown += PAGE; render(); });
  $("grid").addEventListener("click", ev => { const f = ev.target.closest(".item"); if (f) open(f.dataset.id); });
  $("grid").addEventListener("keydown", ev => { if (ev.key === "Enter") { const f = ev.target.closest(".item"); if (f) open(f.dataset.id); } });
  $("dlg").addEventListener("click", ev => { if (ev.target === $("dlg")) $("dlg").close(); });
  render();
}
</script>
</body>
</html>
"""


def safe_json(obj) -> str:
    # 放進 <script> 裡，避免資料中的 </script> 或 <!-- 提前結束標籤
    return json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c")


def main() -> int:
    cat = PROCESSED / "catalog.jsonl"
    meta = PROCESSED / "catalog_meta.json"
    if not cat.exists() or not meta.exists():
        print("找不到統一目錄，請先執行 python3 src/build_catalog.py", file=sys.stderr)
        return 1
    items = [json.loads(l) for l in cat.read_text(encoding="utf-8").splitlines() if l.strip()]
    html = TEMPLATE.replace("__DATA__", safe_json(items)).replace("__META__", safe_json(json.loads(meta.read_text(encoding="utf-8"))))
    OUT.write_text(html, encoding="utf-8")
    print(f"檢視頁 {len(items)} 件 → {OUT.relative_to(ROOT)}（用瀏覽器直接打開）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
