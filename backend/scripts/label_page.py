"""Blind labelling page for the fidelity evaluation (opened directly from disk, no server).

The merchant-eye verdict is recorded first; only then are the AI curve, window and contact sheets shown,
so the labels are not anchored on the model's answer.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def _clip(res: dict) -> dict:
    fid = res.get("fidelity") or {}
    return {
        "id": res["task_id"],
        "video": "../../" + res["video"],
        "keyframe": ("../../" + res["keyframe"]) if res.get("keyframe") else "",
        "product": res.get("product") or "",
        "title": res.get("title") or "",
        "recipe": res.get("recipe") or "",
        "refMode": res.get("ref_mode") or "",
        "model": res.get("model") or "",
        "need": res.get("need"),
        "duration": fid.get("duration"),
        "samples": [{"t": s["t"], "raw": s["raw"], "score": s["score"], "product": s["product"],
                     "defect": s.get("defect", ""), "where": s.get("where", "")} for s in fid.get("samples", [])],
        "glitches": fid.get("glitches", []),
        "artifacts": fid.get("artifacts"),
        "action": fid.get("action_match"),
        "static": fid.get("static"),
        "summary": fid.get("summary", ""),
        "suggestion": fid.get("suggestion", ""),
        "sheets": ["sheets/" + s for s in fid.get("sheets", [])],
        "window": res.get("window"),
        "newPassed": res.get("new_passed"),
        "oldPassed": res.get("old_passed"),
        "oldSummary": (res.get("old_qc") or {}).get("summary", ""),
        "error": res.get("error", ""),
    }


def write_label_page(results: dict, out: Path) -> Path:
    clips = [_clip(r) for r in results.values()]
    # Stable shuffle so clips are not grouped by product or by the old QC verdict.
    clips.sort(key=lambda c: hashlib.md5(c["id"].encode()).hexdigest())
    data = json.dumps(clips, ensure_ascii=False).replace("</", "<\\/")
    path = out / "label.html"
    path.write_text(PAGE.replace("__DATA__", data), encoding="utf-8")
    return path


PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>保真标注</title>
<style>
:root{--canvas:#F7F3EC;--card:#FFFDF9;--subtle:#EEE8DE;--line:#DBD0C2;--ink:#29241E;--ink2:#5C5145;--muted:#6A5D50;
--coffee:#8F4431;--coffee-h:#753525;--sel:#F2E2D8;--ok:#32624C;--ok-bg:#E6F1E7;--warn:#9A6420;--warn-bg:#F6EBD9;--bad:#9B2D2A;--bad-bg:#F6E1DF;--user:#2F5D8A}
*{box-sizing:border-box}
body{margin:0;background:var(--canvas);color:var(--ink);font:15px/1.55 "Microsoft YaHei UI","PingFang SC",system-ui,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--card);border-bottom:1px solid var(--line);padding:12px 20px;display:flex;flex-wrap:wrap;gap:12px;align-items:center}
h1{font:600 19px/1.2 "Songti SC","SimSun",serif;margin:0 12px 0 0}
.progress{flex:1;min-width:160px;height:8px;background:var(--subtle);border-radius:99px;overflow:hidden}
.progress i{display:block;height:100%;background:var(--coffee);transition:width .22s}
.count{font-variant-numeric:tabular-nums;color:var(--ink2);font-size:14px}
button{font:inherit;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--ink);padding:7px 14px;cursor:pointer}
button:hover{border-color:#9C8B77}
button.primary{background:var(--coffee);border-color:var(--coffee);color:#FFF9EE}
button.primary:hover{background:var(--coffee-h)}
button:focus-visible{outline:2px solid var(--coffee);outline-offset:2px}
main{max-width:1280px;margin:0 auto;padding:18px 20px 60px}
.strip{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:16px}
.strip button{padding:2px 0;width:34px;font-size:12px;font-variant-numeric:tabular-nums}
.strip .cur{border-color:var(--coffee);box-shadow:0 0 0 2px var(--sel)}
.strip .l-ok{background:var(--ok-bg)}.strip .l-partial{background:var(--warn-bg)}.strip .l-bad{background:var(--bad-bg)}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px}
.grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr) 340px;gap:16px;align-items:start}
@media (max-width:1024px){.grid{grid-template-columns:1fr 1fr}.panel{grid-column:1/-1}}
@media (max-width:640px){.grid{grid-template-columns:1fr}}
.media{display:flex;flex-direction:column;gap:8px}
.media img,.media video{width:100%;max-height:68vh;object-fit:contain;background:#1d1915;border-radius:12px}
.cap{font-size:13px;color:var(--muted)}
.meta{font-size:13px;color:var(--ink2);margin:0 0 12px}
.meta b{color:var(--ink)}
.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0}
.speed button{padding:4px 10px;font-size:13px}.speed .on{background:var(--sel);border-color:var(--coffee)}
.time{font-variant-numeric:tabular-nums;font-size:22px;font-weight:600}
.verdict{display:grid;gap:8px;margin:14px 0}
.verdict label{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border:1px solid var(--line);border-radius:12px;cursor:pointer}
.verdict input{margin-top:4px;accent-color:var(--coffee)}
.verdict label:has(input:checked){border-color:var(--coffee);background:var(--sel)}
.verdict small{display:block;color:var(--muted)}
.range{display:none;gap:8px;align-items:center;flex-wrap:wrap;margin:6px 0 10px}
.range.show{display:flex}
.range input{width:72px;font:inherit;padding:5px 8px;border:1px solid var(--line);border-radius:8px;font-variant-numeric:tabular-nums}
textarea{width:100%;min-height:58px;font:inherit;padding:8px;border:1px solid var(--line);border-radius:10px;background:#fff}
.reveal{margin-top:16px}
.locked{color:var(--muted);font-size:14px;padding:14px;border:1px dashed var(--line);border-radius:12px;text-align:center}
.tag{display:inline-block;font-size:12px;padding:2px 8px;border-radius:99px;margin-right:6px}
.t-ok{background:var(--ok-bg);color:var(--ok)}.t-bad{background:var(--bad-bg);color:var(--bad)}.t-na{background:var(--subtle);color:var(--ink2)}
.reason{font-size:16px;margin:8px 0}
svg{width:100%;height:auto;display:block}
.sheets{display:flex;gap:10px;flex-wrap:wrap;margin-top:12px}
.sheets img{width:calc(50% - 5px);min-width:240px;border-radius:10px;cursor:zoom-in}
.kbd{font-size:12px;color:var(--muted)}
dialog{border:0;border-radius:14px;padding:0;max-width:96vw}
dialog img{display:block;max-width:96vw;max-height:92vh}
.toast{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);background:var(--ink);color:#fff;padding:8px 16px;border-radius:10px;opacity:0;transition:opacity .22s;pointer-events:none}
.toast.show{opacity:1}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
</style>
</head>
<body>
<header>
  <h1>保真标注</h1>
  <div class="progress" aria-hidden="true"><i id="bar"></i></div>
  <span class="count" id="count"></span>
  <button id="copy">复制全部标注 JSON</button>
  <button id="dl">下载 labels.json</button>
</header>
<main>
  <div class="strip" id="strip" aria-label="片段列表"></div>
  <section class="card">
    <p class="meta" id="meta"></p>
    <div class="grid">
      <div class="media"><img id="kf" alt="首帧（商品外观标准）"><span class="cap">首帧：已核对过的商品外观标准</span></div>
      <div class="media">
        <video id="vid" controls loop muted playsinline preload="auto"></video>
        <div class="row"><span class="time" id="time">0.0s</span><span class="cap" id="dur"></span></div>
        <div class="row speed" id="speed"><button data-r="0.25">0.25×</button><button data-r="0.5">0.5×</button><button data-r="1" class="on">1×</button></div>
      </div>
      <div class="panel">
        <strong>只看商品本身：杯型、颜色层次、冰块、装饰有没有变？</strong>
        <div class="kbd">运镜带来的大小、角度、背景变化不算；480P 偏糊不算。</div>
        <div class="verdict" id="verdict">
          <label><input type="radio" name="v" value="ok"><span>可用<small>全程都是同一件商品，可直接剪进成片（键 1）</small></span></label>
          <label><input type="radio" name="v" value="partial"><span>局部可用<small>某几秒走样，其余能用；请标出走样区间（键 2）</small></span></label>
          <label><input type="radio" name="v" value="bad"><span>不可用<small>整段都不对，或动作根本没发生（键 3）</small></span></label>
        </div>
        <div class="range" id="range">
          走样从 <input id="bs" inputmode="decimal" aria-label="走样开始秒"> <button id="bsNow" type="button">取当前</button>
          到 <input id="be" inputmode="decimal" aria-label="走样结束秒"> <button id="beNow" type="button">取当前</button> 秒
        </div>
        <textarea id="note" placeholder="备注（可选）：哪里不对"></textarea>
        <div class="row"><button class="primary" id="submit">提交并查看 AI 结果</button><button id="next">下一段 →</button></div>
        <div class="kbd">空格 播放/暂停 · ←/→ 上一段/下一段 · 1/2/3 选择</div>
      </div>
    </div>
    <div class="reveal" id="reveal"></div>
  </section>
</main>
<dialog id="zoom"><img id="zoomImg" alt="九宫格放大"></dialog>
<div class="toast" id="toast" role="status"></div>
<script>
const CLIPS = __DATA__;
const KEY = "shopfilm-fidelity-labels-v1";
let labels = {};
try { labels = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) {}
let idx = Math.max(0, CLIPS.findIndex(c => !labels[c.id]));
const $ = id => document.getElementById(id);
const vid = $("vid");

function persist() { try { localStorage.setItem(KEY, JSON.stringify(labels)); } catch (e) {} }
function toast(t) { const el = $("toast"); el.textContent = t; el.classList.add("show"); setTimeout(() => el.classList.remove("show"), 1600); }
function num(v) { const x = parseFloat(String(v).replace("，", ".")); return Number.isFinite(x) ? Math.round(x * 10) / 10 : null; }

function renderStrip() {
  const done = CLIPS.filter(c => labels[c.id]).length;
  $("count").textContent = `${done} / ${CLIPS.length}`;
  $("bar").style.width = `${(done / CLIPS.length) * 100}%`;
  $("strip").innerHTML = CLIPS.map((c, i) => {
    const l = labels[c.id];
    return `<button class="${i === idx ? "cur" : ""} ${l ? "l-" + l.verdict : ""}" data-i="${i}" aria-label="第 ${i + 1} 段">${i + 1}</button>`;
  }).join("");
}

function show(i) {
  idx = (i + CLIPS.length) % CLIPS.length;
  const c = CLIPS[idx];
  $("meta").innerHTML = `<b>第 ${idx + 1} 段</b> · ${c.product || "未命名商品"} · ${c.title || ""} · 镜头动作 ${c.recipe || "—"}${c.refMode === "none" ? "（过程镜头，不出现成品）" : ""} · 成片需要 ${c.need ?? "—"} 秒`;
  $("kf").src = c.keyframe || "";
  vid.src = c.video; vid.playbackRate = currentRate; vid.play().catch(() => {});
  const l = labels[c.id];
  document.querySelectorAll('#verdict input').forEach(r => r.checked = !!l && r.value === l.verdict);
  $("bs").value = l && l.bad_start != null ? l.bad_start : "";
  $("be").value = l && l.bad_end != null ? l.bad_end : "";
  $("note").value = l ? (l.note || "") : "";
  syncRange();
  renderStrip();
  renderReveal();
}

function syncRange() {
  const v = document.querySelector('#verdict input:checked');
  $("range").classList.toggle("show", !!v && v.value === "partial");
}

function color(s) { return s == null ? "#B7AC9E" : s >= 10 ? "#32624C" : s >= 7 ? "#C08A2E" : "#9B2D2A"; }

function curve(c, label) {
  const W = 760, H = 150, L = 34, R = 10, T = 12, B = 26;
  const dur = c.duration || 1;
  const x = t => L + (t / dur) * (W - L - R);
  const y = s => T + (1 - (s - 2) / 8) * (H - T - B);
  let g = "";
  for (const s of [3, 7, 10]) g += `<line x1="${L}" x2="${W - R}" y1="${y(s)}" y2="${y(s)}" stroke="#E5DBCE" stroke-dasharray="${s === 7 ? "4 4" : "0"}"/><text x="${L - 6}" y="${y(s) + 4}" text-anchor="end" font-size="11" fill="#6A5D50">${s}</text>`;
  for (let t = 0; t <= dur + 1e-6; t += 1) g += `<text x="${x(t)}" y="${H - 8}" text-anchor="middle" font-size="11" fill="#6A5D50">${t}s</text>`;
  const w = c.window;
  if (w && w.ok !== null) {
    const fill = w.ok ? "rgba(50,98,76,.14)" : "rgba(155,45,42,.10)";
    g += `<rect x="${x(w.start)}" y="${T}" width="${x(w.start + w.span) - x(w.start)}" height="${H - T - B}" fill="${fill}" stroke="${w.ok ? "#32624C" : "#9B2D2A"}" stroke-width="1.5" rx="4"/>`;
  }
  if (label && label.verdict === "partial" && label.bad_start != null && label.bad_end != null) {
    g += `<rect x="${x(label.bad_start)}" y="${H - B - 6}" width="${Math.max(2, x(label.bad_end) - x(label.bad_start))}" height="6" fill="#2F5D8A" rx="2"><title>你标的走样区间</title></rect>`;
  }
  for (const t of c.glitches || []) g += `<line x1="${x(t)}" x2="${x(t)}" y1="${T}" y2="${H - B}" stroke="#9B2D2A" stroke-dasharray="2 3"/>`;
  const pts = c.samples.filter(s => s.score != null).map(s => `${x(s.t)},${y(s.score)}`).join(" ");
  if (pts) g += `<polyline points="${pts}" fill="none" stroke="#8F4431" stroke-width="2"/>`;
  for (const s of c.samples) {
    const v = s.raw == null ? 2.4 : s.raw;
    g += `<circle cx="${x(s.t)}" cy="${y(v)}" r="5" fill="${color(s.raw)}"><title>${s.t}s · ${s.product}${s.defect ? " · " + s.defect : ""}${s.where ? " · " + s.where : ""}</title></circle>`;
  }
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="逐帧保真曲线">${g}</svg>`;
}

function renderReveal() {
  const c = CLIPS[idx], l = labels[c.id];
  if (!l) { $("reveal").innerHTML = `<div class="locked">提交你的判断后，这里显示 AI 的逐帧曲线和截取窗口。</div>`; return; }
  if (!c.window) { $("reveal").innerHTML = `<div class="locked">这段没有测量结果：${c.error || "未知原因"}</div>`; return; }
  const w = c.window;
  const tag = (ok, yes, no) => ok == null ? `<span class="tag t-na">—</span>` : ok ? `<span class="tag t-ok">${yes}</span>` : `<span class="tag t-bad">${no}</span>`;
  $("reveal").innerHTML = `
    <div class="row">${tag(w.ok, "AI：找到保真窗口", "AI：建议重拍")} ${tag(c.newPassed, "新规则：合格", "新规则：建议重拍")} ${tag(c.oldPassed, "旧质检：合格", "旧质检：建议重拍")}
      <span class="cap">瑕疵 ${c.artifacts}/10 · 动作 ${c.action}/10${c.static ? " · 画面几乎静止" : ""}</span></div>
    <p class="reason">${w.reason_zh}</p>
    ${curve(c, l)}
    <p class="cap">绿/琥珀/红点 = 一致/轻微偏差/明显变化，灰点 = 商品不在画面内；框 = AI 选用的片段；蓝条 = 你标的走样区间；红虚线 = 闪帧。</p>
    <p class="cap">AI 总结：${c.summary || "—"}${c.suggestion ? "　修改建议：" + c.suggestion : ""}</p>
    ${c.oldSummary ? `<p class="cap">旧质检：${c.oldSummary}</p>` : ""}
    <div class="sheets">${c.sheets.map(s => `<img src="${s}" alt="逐帧九宫格" loading="lazy">`).join("")}</div>`;
  document.querySelectorAll(".sheets img").forEach(im => im.onclick = () => { $("zoomImg").src = im.src; $("zoom").showModal(); });
}

function submit() {
  const c = CLIPS[idx];
  const v = document.querySelector('#verdict input:checked');
  if (!v) { toast("先选一个判断"); return false; }
  const rec = { verdict: v.value, note: $("note").value.trim(), at: new Date().toISOString() };
  if (v.value === "partial") {
    const s = num($("bs").value), e = num($("be").value);
    if (s == null || e == null || e < s) { toast("请填写走样的起止秒"); return false; }
    rec.bad_start = s; rec.bad_end = e;
  }
  labels[c.id] = rec; persist(); renderStrip(); renderReveal();
  return true;
}

let currentRate = 1;
$("speed").onclick = e => { const b = e.target.closest("button"); if (!b) return; currentRate = +b.dataset.r; vid.playbackRate = currentRate;
  document.querySelectorAll("#speed button").forEach(x => x.classList.toggle("on", x === b)); };
vid.ontimeupdate = () => { $("time").textContent = vid.currentTime.toFixed(1) + "s"; };
vid.onloadedmetadata = () => { $("dur").textContent = `共 ${vid.duration.toFixed(1)} 秒`; };
$("verdict").onchange = syncRange;
$("bsNow").onclick = () => { $("bs").value = vid.currentTime.toFixed(1); };
$("beNow").onclick = () => { $("be").value = vid.currentTime.toFixed(1); };
$("submit").onclick = submit;
$("next").onclick = () => show(idx + 1);
$("strip").onclick = e => { const b = e.target.closest("button"); if (b) show(+b.dataset.i); };
$("zoom").onclick = () => $("zoom").close();
function exportText() { return JSON.stringify(labels, null, 1); }
$("copy").onclick = async () => {
  try { await navigator.clipboard.writeText(exportText()); toast("已复制"); }
  catch (e) { const t = document.createElement("textarea"); t.value = exportText(); document.body.appendChild(t); t.select(); document.execCommand("copy"); t.remove(); toast("已复制"); }
};
$("dl").onclick = () => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([exportText()], { type: "application/json" })); a.download = "labels.json"; a.click(); };
document.addEventListener("keydown", e => {
  if (e.target.closest("input,textarea")) return;
  if (e.key === " ") { e.preventDefault(); vid.paused ? vid.play() : vid.pause(); }
  else if (e.key === "ArrowRight") show(idx + 1);
  else if (e.key === "ArrowLeft") show(idx - 1);
  else if (["1", "2", "3"].includes(e.key)) { const r = document.querySelectorAll('#verdict input')[+e.key - 1]; r.checked = true; syncRange(); }
});
show(idx);
</script>
</body>
</html>
"""
