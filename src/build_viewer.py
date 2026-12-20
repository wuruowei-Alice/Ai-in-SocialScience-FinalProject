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
.list { width: 100%; border-collapse: collapse; min-width: 980px; }
.list th { font: 13px/1.3 var(--type); color: var(--ink-soft); text-align: start; padding: 10px 10px 8px; border-bottom: 4px double var(--ink); white-space: nowrap; }
.list th button { all: unset; cursor: pointer; }
.list th button:focus-visible { outline: 2px dotted var(--blue-ink); outline-offset: 2px; }
.list th[aria-sort] button { color: var(--ink); }
.list td { padding: 10px; vertical-align: top; border-bottom: 1px dotted var(--pencil); font-size: 15px; line-height: 1.45; }
.list td.type, .list td .type { font-size: 13px; white-space: nowrap; }
.list tr[data-id] { cursor: pointer; }
.list tr[data-id]:hover td, .list tr[data-id]:focus-visible td { background: var(--paper-light); }
.list tr[data-id]:focus-visible { outline: 2px dotted var(--blue-ink); outline-offset: -2px; }
.list .ttl { min-width: 16em; }
.list .desc { font-size: 13px; color: var(--ink-soft); margin-top: 3px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.list .num { text-align: end; }
.list .st { font: 12px/1.3 var(--type); padding: 1px 6px; border: 1px dotted var(--ink-soft); white-space: nowrap; }
.list .st.link_only { border-color: var(--blue-ink); color: var(--blue-ink); }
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
    <div><label for="hidedup">重複作品</label><label class="type" style="display:flex;gap:6px;align-items:center;min-height:40px;color:var(--ink)"><input id="hidedup" type="checkbox" checked> 隱藏重複的副本與已排除的項目</label></div>
    <div><label>檢視方式</label><div class="seg" id="view">
      <button type="button" data-v="grid" aria-pressed="true">圖片</button>
      <button type="button" data-v="list" aria-pressed="false">清單</button></div></div>
  </div>
  <hr class="rule-dots">
  <p class="count" id="count"></p>
  <div class="grid" id="grid"></div>
  <div class="scroll" id="listwrap" hidden><table class="list"><thead><tr id="head"></tr></thead><tbody id="rows"></tbody></table></div>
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
  const lic = e => e.license_label || LICENSE(e.license_url);
  const PAGE = 60;
  let shown = PAGE, status = "downloaded";  // 預設先看有圖的
  let view = "grid", sortKey = null, sortDir = 1;
  // 清單模式的欄位：[鍵, 標題, 排序用的值]
  const COLS = [
    ["id", "編號", e => e.id],
    ["title", "標題與說明", e => e.title || ""],
    ["creator", "作者", e => e.creator || ""],
    ["year", "年代", e => e.year ?? 99999],
    ["dimensions", "尺寸", e => e.dimensions || ""],
    ["source", "來源", e => e.source || ""],
    ["license", "授權", e => lic(e)],
    ["image_status", "圖片", e => e.image_status],
    ["problems", "缺欄位", e => e.problems.length],
  ];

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
    const hideDup = $("hidedup").checked;
    return items.filter(e =>
      (!hideDup || (!e.duplicate_of && !e.excluded)) &&
      (status === "all" || e.image_status === status) &&
      (!src || e.source === src) &&
      (!dec || (dec === "none" ? e.decade == null : String(e.decade) === dec)) &&
      (!q || [e.title, e.creator, e.description, e.id, e.date_text].join(" ").toLowerCase().includes(q)));
  }
  function pic(e) {
    if (e.image_status === "downloaded") return `<div class="pic"><img loading="lazy" src="${esc(img(e))}" alt=""></div>`;
    return `<div class="pic mount empty" style="box-shadow:none;padding:0"><span class="stamp">${esc(e.image_status === "link_only" ? lic(e) + " · 只留連結" : "未下載")}</span></div>`;
  }
  function cells(e) {
    return `<td class="type">${esc(e.id)}</td>
      <td class="ttl">${esc(e.title)}${e.description ? `<div class="desc">${esc(e.description)}</div>` : ""}</td>
      <td>${esc(e.creator || "—")}</td>
      <td class="type">${esc(e.date_text || "年代不明")}</td>
      <td class="type">${esc(e.dimensions || "—")}</td>
      <td>${esc(e.source)}</td>
      <td class="type">${esc(lic(e))}</td>
      <td><span class="st ${esc(e.image_status)}">${esc(STATUS[e.image_status])}</span></td>
      <td class="num type">${e.problems.length ? esc(e.problems.join("、")) : "0"}</td>`;
  }
  function render() {
    let list = filtered();
    if (sortKey) {
      const f = COLS.find(c => c[0] === sortKey)[2];
      list = [...list].sort((a, b) => { const x = f(a), y = f(b); return (x > y ? 1 : x < y ? -1 : 0) * sortDir; });
    }
    $("grid").hidden = view !== "grid";
    $("listwrap").hidden = view !== "list";
    $("head").innerHTML = COLS.map(([k, l]) =>
      `<th${sortKey === k ? ` aria-sort="${sortDir > 0 ? "ascending" : "descending"}"` : ""}><button type="button" data-k="${k}">${l}${sortKey === k ? (sortDir > 0 ? " ↑" : " ↓") : ""}</button></th>`).join("");
    if (view === "list") {
      $("rows").innerHTML = list.slice(0, shown).map(e => `<tr tabindex="0" data-id="${esc(e.id)}">${cells(e)}</tr>`).join("");
      $("grid").innerHTML = "";
    }
    $("count").textContent = `顯示 ${Math.min(shown, list.length)} / ${list.length} 件（目錄共 ${items.length} 件）`;
    if (view === "grid") $("grid").innerHTML = list.slice(0, shown).map((e, i) =>
      `<figure class="item mount" tabindex="0" data-id="${esc(e.id)}">${pic(e)}
        <figcaption>${esc(e.id)}<br>${esc(e.date_text || "年代不明")} · ${esc(e.source)}</figcaption>
        <div class="t">${esc(e.title)}</div></figure>`).join("");
    $("more").hidden = shown >= list.length;
  }
  const dupLink = id => `<a href="#" data-open="${esc(id)}">${esc(id)}</a>`;
  function dupRows(e) {
    const r = (k, html) => `<div class="leader"><span>${esc(k)}</span><span class="dots"></span><span>${html}</span></div>`;
    return (e.excluded ? r("已排除", ({not_poster: "不是海報（人工判定）", no_image: "下載到的不是作品圖（預設圖示）", photo_of_object: "實物照片，不是海報本身"}[e.excluded] || esc(e.excluded))) : "")
      + (e.duplicate_of ? r("重複", "副本，主筆是 " + dupLink(e.duplicate_of)) : "")
      + (e.duplicates ? r("重複", "另有副本 " + e.duplicates.map(dupLink).join("、")) : "")
      + (e.possible_duplicates ? r("可能重複", "標題與年代相同：" + e.possible_duplicates.map(dupLink).join("、")) : "");
  }
  function open(id) {
    const e = items.find(x => x.id === id); if (!e) return;
    const row = (k, v) => v ? `<div class="leader"><span>${esc(k)}</span><span class="dots"></span><span>${esc(v)}</span></div>` : "";
    $("detail").innerHTML = `
      <div>${e.image_status === "downloaded"
        ? `<figure class="mount" style="margin:0"><img src="${esc(img(e))}" alt="${esc(e.title)}"><figcaption>${esc(e.credit)} · ${esc(lic(e))}</figcaption></figure>`
        : `<figure class="mount empty" style="margin:0"><span class="stamp">${esc(lic(e))}</span></figure>`}</div>
      <div>
        <button type="button" class="close" id="x">關閉</button>
        <div class="no">No. ${esc(e.id)}</div>
        <h3 style="margin-top:.3em">${esc(e.title)}</h3>
        <hr class="rule-dots" style="margin:.6em 0">
        ${row("作者", e.creator)}${row("年代", e.date_text)}${row("尺寸", e.dimensions)}${row("來源", e.source)}
        ${row("授權", lic(e))}${row("圖片", STATUS[e.image_status])}${row("檔案", e.image_path)}${row("圖片尺寸", e.image_size_note)}
        ${dupRows(e)}
        ${e.problems.length ? row("缺欄位", e.problems.join("、")) : ""}
        ${e.description ? `<p class="desc" style="margin-top:12px">${esc(e.description)}<br><span class="type small">原文（${esc(e.description_lang || "?")}）</span></p>` : ""}
        <p style="margin:12px 0 0"><a href="${esc(e.page_url)}" target="_blank" rel="noopener">在原站查看作品頁</a></p>
      </div>`;
    $("x").addEventListener("click", () => $("dlg").close());
    $("dlg").showModal();
  }

  ["q", "src", "dec", "hidedup"].forEach(id => $(id).addEventListener("input", () => { shown = PAGE; render(); }));
  $("detail").addEventListener("click", ev => { const a = ev.target.closest("a[data-open]"); if (a) { ev.preventDefault(); $("dlg").close(); open(a.dataset.open); } });
  $("status").addEventListener("click", ev => {
    const b = ev.target.closest("button"); if (!b) return;
    status = b.dataset.s; shown = PAGE;
    [...$("status").children].forEach(x => x.setAttribute("aria-pressed", String(x === b)));
    render();
  });
  $("more").addEventListener("click", () => { shown += PAGE; render(); });
  $("grid").addEventListener("click", ev => { const f = ev.target.closest(".item"); if (f) open(f.dataset.id); });
  $("grid").addEventListener("keydown", ev => { if (ev.key === "Enter") { const f = ev.target.closest(".item"); if (f) open(f.dataset.id); } });
  $("rows").addEventListener("click", ev => { const r = ev.target.closest("tr[data-id]"); if (r) open(r.dataset.id); });
  $("rows").addEventListener("keydown", ev => { if (ev.key === "Enter") { const r = ev.target.closest("tr[data-id]"); if (r) open(r.dataset.id); } });
  $("head").addEventListener("click", ev => {
    const b = ev.target.closest("button"); if (!b) return;
    if (sortKey === b.dataset.k) sortDir = -sortDir; else { sortKey = b.dataset.k; sortDir = 1; }
    render();
  });
  $("view").addEventListener("click", ev => {
    const b = ev.target.closest("button"); if (!b) return;
    view = b.dataset.v; shown = PAGE;
    [...$("view").children].forEach(x => x.setAttribute("aria-pressed", String(x === b)));
    render();
  });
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
    items = [json.loads(l) for l in cat.read_text(encoding="utf-8").split("\n") if l.strip()]
    html = TEMPLATE.replace("__DATA__", safe_json(items)).replace("__META__", safe_json(json.loads(meta.read_text(encoding="utf-8"))))
    OUT.write_text(html, encoding="utf-8")
    print(f"檢視頁 {len(items)} 件 → {OUT.relative_to(ROOT)}（用瀏覽器直接打開）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
