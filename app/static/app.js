/* ---------------------------------------------------------------------------
 * ModuleChipFirmwareVersionFlashingAssistant · app/static/app.js
 * Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
 * Licensed under the ZMLM88 Software License (see LICENSE):
 *   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
 * --------------------------------------------------------------------------- */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

// 弹窗文案（confirm / prompt / toast）不进 DOM，翻译器管不到，得自己过一遍词典。
// say() 翻整句；sayf() 是带 {占位符} 的模板，先翻再填值。
const say = (s) => (window.zmlm88T ? window.zmlm88T(s) : s);
const sayf = (s, vars) => (window.zmlm88Msg ? window.zmlm88Msg(s, vars) : s);

// 「注入」单选列（圆点）只在前端渲染，插在品类名列之后、第一个数据列之前，
// 不写进 xlsx，免得打乱表里的合并单元格。

const state = {
  rev: -1,
  file: "",
  sheet: "",
  bounds: null,
  cells: {},
  merges: [],
  colW: {},
  rowH: {},
  covered: new Set(),
  anchorOf: new Map(),
  spanAt: new Map(),
  sel: null,
  selRow: null,
  selGroup: null,      // 选中的品类段（点品类名切换）
  drag: null,          // 正在拖的品类段 {name, over, after}
  edit: null,
  dirty: new Set(),
  undo: [],
  redo: [],
  saving: false,
  saveTimer: null,
  meta: {},
  editor: localStorage.getItem("zmlm88.editor") || "",
  flash: { job: null, timer: null, cols: null, row: 0, hexRow: 0 },
  groups: [],          // 后端按表结构认出来的品类块
  footer: [],          // 最后一块下面的页脚行（作者 / 联系方式之类）
  batch: false,        // 批量删除模式（每行前面出勾选框）
  batchSel: new Set(), // 勾中的行号
  projFilter: null,    // 「所属项目」筛选：null = 不筛；Set = 只显示这些项目（只影响显示，不动 xlsx）
  projPopCol: "",      // 筛选弹层当前挂在哪一列（列字母），空 = 没开
};

/* ------------------------------------------------------------ 基础工具 */

function colNameZMLM88(n) {
  let s = "";
  while (n > 0) {
    n -= 1;
    s = String.fromCharCode(65 + (n % 26)) + s;
    n = Math.floor(n / 26);
  }
  return s;
}

function colNum(s) {
  let n = 0;
  for (const ch of s) n = n * 26 + (ch.charCodeAt(0) - 64);
  return n;
}

function parseRefZMLM88(ref) {
  const m = /^([A-Z]+)(\d+)$/.exec(ref);
  return { c: colNum(m[1]), r: Number(m[2]) };
}

function escapeHtmlZMLM88(s) {
  return String(s).replace(/[&<>"']/g, m => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[m]));
}

async function api(path, method = "GET", body) {
  const opt = { method, headers: {} };
  if (body !== undefined) {
    opt.headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(body);
  }
  const res = await fetch(path, opt);
  const text = await res.text();
  let data = {};
  try { data = JSON.parse(text); } catch (e) { data = { detail: text.slice(0, 200) }; }
  if (!res.ok) {
    const err = new Error(data.detail || ("HTTP " + res.status));
    err.status = res.status;
    throw err;
  }
  return data;
}

let toastTimer = null;
let suppressClick = false;      // 刚拖完那一次 click 要吃掉，别顺带选中行/品类
function toast(msg, ms = 2400) {
  const el = $("#toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, ms);
}

function setChipZMLM88(text, kind) {
  const el = $("#chip");
  el.textContent = text;
  el.className = "chip" + (kind ? " " + kind : "");
}

function showBannerZMLM88(html, kind = "warn") {
  const el = $("#banner");
  el.className = "banner" + (kind === "err" ? " err" : "");
  el.innerHTML = html;
  el.hidden = false;
}

function hideBanner() {
  $("#banner").hidden = true;
}

function editorName() {
  return state.editor || "未署名";
}

/* ------------------------------------------------------------ 数据加载与渲染 */

function indexMerges() {
  state.covered.clear();
  state.anchorOf.clear();
  state.spanAt.clear();
  for (const [r1, c1, r2, c2] of state.merges) {
    state.spanAt.set(r1 + "," + c1, { rowspan: r2 - r1 + 1, colspan: c2 - c1 + 1 });
    for (let r = r1; r <= r2; r++) {
      for (let c = c1; c <= c2; c++) {
        if (r === r1 && c === c1) continue;
        state.covered.add(r + "," + c);
        state.anchorOf.set(r + "," + c, r1 + "," + c1);
      }
    }
  }
}

function cellStyle(st) {
  const parts = [];
  if (st.bg) parts.push("background:" + st.bg);
  if (st.color) parts.push("color:" + st.color);
  if (st.bold) parts.push("font-weight:600");
  if (st.italic) parts.push("font-style:italic");
  if (st.align) parts.push("text-align:" + st.align);
  if (st.valign) parts.push("vertical-align:" + st.valign);
  return parts.join(";");
}

/* Excel 里那种纯黄底（#FFFF00）原样显示，跟线上那版（旧版内网那套）一致。
   想让它淡一点就把 FILL_SOFT 调小（0.26 大约是三成黄）。 */
const FILL_SOFT = 1;

function softBg(bg) {
  if (!bg || FILL_SOFT >= 1) return bg;
  const m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(String(bg).trim());
  if (!m) return bg;
  let h = m[1];
  if (h.length === 3) h = h.split("").map(c => c + c).join("");
  const r = parseInt(h.slice(0, 2), 16), g = parseInt(h.slice(2, 4), 16), b = parseInt(h.slice(4, 6), 16);
  if (r > 246 && g > 246 && b > 246) return bg;          // 本来就是白/近白，不用动
  return "rgba(" + r + "," + g + "," + b + "," + FILL_SOFT + ")";
}

/* 只给大标题、品类名这种整块底色用 */
function softStyleAttr(style) {
  if (!style) return "";
  const st = Object.assign({}, style);
  if (st.bg) st.bg = softBg(st.bg);
  const css = cellStyle(st);
  return css ? ' style="' + css + '"' : "";
}

function updateSub() {
  const b = state.bounds;
  if (!b) return;
  const m = state.meta || {};
  // 这几个词是按句子拼出来的，DOM 翻译器认不出整句，所以在拼的时候就先翻好
  const T = window.zmlm88T || (s => s);
  const zh = !window.zmlm88GetLang || window.zmlm88GetLang() === "zh";   // 括号也要跟着语种走，别在英文里留全角（）
  const bits = [
    state.file || "",
    T("工作表") + " " + (state.sheet || ""),
    T("行") + " " + b.min_row + "–" + b.max_row + " / " + T("列") + " " + colNameZMLM88(b.min_col) + "–" + colNameZMLM88(b.max_col),
  ];
  bits.push(m.updated_at
    ? T("最后保存") + " " + m.updated_at + (m.updated_by ? (zh ? "（" : " (") + T(m.updated_by) + (zh ? "）" : ")") : "")
    : T("尚未在线保存"));
  const text = bits.filter(Boolean).join(" · ");
  // 顶栏不再单独占一行显示这些信息，鼠标停在文件名上就能看到
  const sub = $("#docSub");
  if (sub) sub.textContent = text;
  const brand = $("#brand");
  if (brand) brand.title = text;
}

/* 页脚联系方式：xlsx 里写中文（跟表头一致），英文界面照着英文摆；老表里写英文的照中文摆。
   只动显示，不动 xlsx。别的页脚文字（芯片系列那类）原样过。 */
const FOOTER_LINES_ZMLM88 = [
  ["相关功能请联系作者：zmlm88@126.com",
   "For related functions, please contact zmlm88@126.com."],
  ["需要相关硬件请联系作者：zmlm88@126.com",
   "If you need related hardware, please contact zmlm88@126.com."],
];

function footerLineZMLM88(ln, zh) {
  const t = ln.trim();
  if (!t) return "";
  for (const pair of FOOTER_LINES_ZMLM88) {
    if (zh && t === pair[1]) return pair[0];
    if (!zh && t === pair[0]) return pair[1];
  }
  return ln;
}

function footerTextZMLM88(v) {
  const raw = String(v == null ? "" : v);
  if (!raw.trim()) return "";
  const zh = (typeof window.zmlm88GetLang === "function" && window.zmlm88GetLang() === "zh");
  const isCjk = (s) => /[\u3400-\u9fff\uf900-\ufaff]/.test(s);
  const out = [];
  for (const ln of raw.split(/\r?\n/)) {
    const one = footerLineZMLM88(ln, zh);
    if (!one.trim()) continue;
    // 英文界面里还剩下的中文行（不认识的句子）就不摆了，宁可少一行也不掺中文
    if (!zh && isCjk(one) && !FOOTER_LINES_ZMLM88.some((p) => one.trim() === p[1])) continue;
    out.push(one);
  }
  return out.join("\n");
}

/* 表头显示名：Excel 里写中文（芯片 / 固件文件 / 备注 / 时间），英文界面照着英文摆；
   老表里写英文的（Chip / Firmware file / Remarks / Time）中文界面照样翻过来。
   只动显示，不动 xlsx；自己改过表头、写了别的词的，原样显示。 */
const HEADER_EN_ZMLM88 = {
  芯片: "Chip",
  芯片型号: "Chip model",
  "芯片/模组": "Chip",
  固件文件: "Firmware file",
  编译烧录文件: "Firmware file",
  烧录文件: "Firmware file",
  备注: "Remarks",
  注释: "Remarks",
  说明: "Description",
  镜像的注释: "Note",
  镜像号: "Image No.",
  时间: "Time",
  日期: "Time",
  所属项目: "Project",
  所属项目名称: "Project",
  项目: "Project",
};

const HEADER_ZH_ZMLM88 = {
  chip: "芯片",
  mcu: "芯片",
  "chip model": "芯片型号",
  "firmware file": "固件文件",
  firmware: "固件文件",
  file: "固件文件",
  remarks: "备注",
  remark: "备注",
  note: "备注",
  notes: "备注",
  time: "时间",
  date: "时间",
  description: "说明",
  "image no.": "镜像号",
  "image no": "镜像号",
  project: "所属项目",
  "belongs to": "所属项目",
};

function headerTextZMLM88(h) {
  const raw = String(h == null ? "" : h);
  const zh = (typeof window.zmlm88GetLang === "function" && window.zmlm88GetLang() === "zh");
  const key = raw.trim();
  if (zh) return HEADER_ZH_ZMLM88[key.toLowerCase()] || raw;
  return HEADER_EN_ZMLM88[key] || raw;
}

function render() {
  renderGroupsZMLM88();
  if (state.selRow) markRow(state.selRow);
}

/* ---------- 分组视图：一段品类一张表 ---------- */

function groupOfRowZMLM88(r) {
  return (state.groups || []).find(g => r >= g.first_row && r <= g.last_row) || null;
}

function groupColValue(r, key) {
  const g = groupOfRowZMLM88(r);
  if (!g) return "";
  const col = g.columns.find(c => c.key === key);
  if (!col) return "";
  const v = cellValueZMLM88(r, col.c);
  return v === null || v === undefined ? "" : String(v).trim();
}

/* 这一行的「文件」叫什么：分组表用「编译烧录文件 / 镜像的注释」列，老表用「镜像的注释」 */
function rowFileHintZMLM88(r) {
  const g = groupOfRowZMLM88(r);
  if (g && (g.columns || []).length) {
    // 只认本段自己的列：有「烧录文件」用「烧录文件」，有「镜像的注释」用注释
    const t = groupColValue(r, "file") || groupColValue(r, "note");
    return t || "";
  }
  return String(flashRowInfo(r).note || "").trim();
}

/* 乐鑫那一段的「芯片」列：点格子弹出自己画的候选列表（比原生 datalist 稳），也能直接敲型号 */

function mcuPopEl() {
  let el = document.getElementById("mcuPop");
  if (!el) {
    el = document.createElement("div");
    el.id = "mcuPop";
    el.className = "mcupop";
    el.hidden = true;
    document.body.appendChild(el);
  }
  return el;
}

function closeMcuPop() {
  const el = document.getElementById("mcuPop");
  if (!el || el.hidden) return;
  el.hidden = true;
  el.dataset.ref = "";
  el.innerHTML = "";
}

function fillMcuPopList(pop, list, cur, kind) {
  const isHs = kind === "hs";
  const ph = isHs
    ? (cur ? "敲芯片名，或从下面选" : "芯片空着就用 " + (HS_CURRENT || "上次那颗") + "，点下面换")
    : "敲型号，或从下面选";
  const hi = String(cur || (isHs ? HS_CURRENT : "") || "").toUpperCase();
  pop.innerHTML =
    '<input class="popin" type="text" autocomplete="off" spellcheck="false" placeholder="' + ph + '">' +
    '<div class="poplist">' + list.map(c =>
      '<div class="popitem' + (c.toUpperCase() === hi ? " on" : "") +
      '" data-no-i18n data-chip="' + escapeHtmlZMLM88(c) + '">' + escapeHtmlZMLM88(c) + '</div>').join("") +
    '</div><div class="popfoot" data-chip=""><span>清空</span></div>';
}

function openMcuPop(cell) {
  const ref = cell.dataset.ref;
  if (!ref) return;
  const pop = mcuPopEl();
  const cur = String((state.cells[ref] || {}).v || "");
  const kind = cell.dataset.kind || "esp";
  const isHs = kind === "hs";
  const gname = ((cell.closest("tr") || {}).dataset || {}).g || "";
  let list = isHs ? HS_CHIPS
    : (kind === "stm" ? stmCandidates(gname) : (kind === "gen" ? mcuCandidates(null, gname) : ESP_CHIPS));
  pop.dataset.ref = ref;
  fillMcuPopList(pop, list, cur, kind);
  pop.hidden = false;

  // 新建品类（gen）的候选只有「本段用过的型号」，第一次用时列表里就自己一条。
  // 去问 J-Link 设备库要同前缀的型号（PY32F030x4 → PY32 家族），异步补进候选。
  if (kind === "gen") {
    loadJlinkChipsZMLM88(cur).then(extra => {
      if (!extra.length || pop.hidden || pop.dataset.ref !== ref) return;
      const merged = [];
      const seen = new Set();
      // 库里的原拼写优先（PY32F030x4 → PY32F030X4），免得同一颗片子两种大小写各占一行
      const canon = new Map();
      extra.forEach(v => canon.set(String(v || "").toUpperCase(), String(v || "")));
      list.forEach(v => {
        const s = String(v == null ? "" : v).trim();
        if (!s) return;
        const k = s.toUpperCase();
        if (seen.has(k)) return;
        seen.add(k);
        merged.push(canon.get(k) || s);
      });
      extra.forEach(v => {
        const s = String(v == null ? "" : v).trim();
        if (!s) return;
        const k = s.toUpperCase();
        if (seen.has(k)) return;
        seen.add(k);
        merged.push(s);
      });
      if (merged.length === list.length) return;
      const typed = (pop.querySelector(".popin") || {}).value || "";
      fillMcuPopList(pop, merged, cur, "gen");
      const inp2 = pop.querySelector(".popin");
      inp2.value = typed;
      inp2.focus();
    });
  }

  // 海思的候选是开机异步取的，第一次点还没到就等一下再补一遍（弹层开着才补）
  if (isHs && !HS_CHIPS.length) {
    loadHsChipsZMLM88().then(() => {
      if (pop.hidden || pop.dataset.ref !== ref || !HS_CHIPS.length) return;
      const typed = (pop.querySelector(".popin") || {}).value || "";
      fillMcuPopList(pop, HS_CHIPS, cur, "hs");
      const inp2 = pop.querySelector(".popin");
      inp2.value = typed;
      inp2.focus();
    });
  }

  const r = cell.getBoundingClientRect();
  const w = Math.max(168, Math.round(r.width));
  pop.style.width = w + "px";
  pop.style.left = Math.round(Math.min(r.left, innerWidth - w - 10)) + "px";
  let top = r.bottom + 3;
  if (top + pop.offsetHeight > innerHeight - 8) top = Math.max(8, r.top - pop.offsetHeight - 4);
  pop.style.top = Math.round(top) + "px";

  const inp = pop.querySelector(".popin");
  inp.value = cur;
  inp.focus();
  inp.select();
}

function commitMcu(ref, val) {
  closeMcuPop();
  if (!ref) return;
  const v = String(val || "").trim();
  const cur = state.cells[ref] ? state.cells[ref].v : null;
  const now = cur === null || cur === undefined ? "" : String(cur);
  if (v === now) return;
  setValueZMLM88(ref, v === "" ? null : v);
}
const ESP_CHIPS = ["ESP8266", "ESP32", "ESP32-S2", "ESP32-C3", "ESP32-S3", "ESP32-C2",
  "ESP32-C6", "ESP32-H2", "ESP32-P4", "ESP32-C61", "ESP32-C5", "ESP32-S31"];

/* J-Link 设备库里的型号：新建品类（普冉 PY32、Nordic 这类）第一次用时，芯片格下拉里
   只有自己一条。按当前型号的「字母+数字」前缀去问后端（PY32F030x4 → PY32 家族全出来）。 */
const JL_CHIPS = {};
function loadJlinkChipsZMLM88(cur) {
  const s = String(cur || "").trim();
  const m = s.match(/^[A-Za-z]+[0-9]+/);
  const pre = m ? m[0] : "";
  if (JL_CHIPS[pre]) return Promise.resolve(JL_CHIPS[pre]);
  return fetch("/api/jlink/devices?q=" + encodeURIComponent(pre), { cache: "no-store" })
    .then(r => r.json())
    .then(d => {
      const list = Array.isArray(d.chips) ? d.chips : [];
      if (list.length) JL_CHIPS[pre] = list;
      return list;
    })
    .catch(() => []);
}

/* STM32 段的芯片候选。只是「记录」用：CubeProgrammer 烧 hex 不看型号，网页这一列照样要能选。
   常见料号垫底，表里已经用过的型号会自动排到前面。 */
const STM_CHIPS = ["STM32F030F4P6", "STM32F030C8T6", "STM32F103C8T6", "STM32F103RCT6",
  "STM32F103VET6", "STM32F401CCU6", "STM32F407VET6", "STM32F411CEU6", "STM32G030F6P6",
  "STM32G431CBT6", "STM32L431CCT6", "STM32H743VIT6"];

/* 候选 = 本段「芯片」列已经出现过的型号（去重，保持顺序）+ 额外的垫底项。
   这样自己填过的型号下次就在列表里，别的品类的型号也不会混进来。 */
function mcuCandidates(extra, groupName) {
  const seen = new Set();
  const out = [];
  const push = v => {
    const s = String(v == null ? "" : v).trim();
    if (!s || seen.has(s.toUpperCase())) return;
    seen.add(s.toUpperCase());
    out.push(s);
  };
  for (const g of state.groups || []) {
    if (groupName && g.name !== groupName) continue;
    const col = (g.columns || []).find(c => c.key === "mcu");
    if (!col) continue;
    for (const row of g.rows || []) {
      const cell = state.cells[col.letter + row.row];
      if (cell && cell.v) String(cell.v).split(/[\s,;/、]+/).forEach(push);
    }
  }
  (extra || []).forEach(push);
  return out;
}

function stmCandidates(groupName) {
  return mcuCandidates(STM_CHIPS, groupName);
}

/* 华为海思那一段的芯片候选，开机从 BurnTool 自己的芯片表里取（/api/chip-list），取不到就给个常用的兜底 */
let HS_CHIPS = [];
let HS_CURRENT = "";                                  // 工具上次用过的那颗（格子空着就按它开）
let hsChipPromise = null;

function loadHsChipsZMLM88() {
  if (!hsChipPromise) {
    hsChipPromise = fetch("/api/chip-list?kind=hs", { cache: "no-store" })
      .then(r => r.json())
      .then(d => {
        if (Array.isArray(d.chips) && d.chips.length) HS_CHIPS = d.chips;
        HS_CURRENT = String(d.current || "");
      })
      .catch(() => {})
      // 取不到就别把这个空结果缓存一辈子（页面比服务先起来时会发生），下次点芯片格再拉一次
      .then(() => { if (!HS_CHIPS.length) hsChipPromise = null; });
  }
  return hsChipPromise;
}

function isEspGroup(name) {
  return /乐鑫|esp/i.test(String(name || ""));
}

function isHisGroup(name) {
  return /海思|hisilicon/i.test(String(name || ""));
}

function isStmGroup(name) {
  return /stm32|stm8|意法/i.test(String(name || ""));
}

/* ---------- 「所属项目」列：每行一个可输入的下拉框 + 表头上的漏斗筛选 ----------
 *
 * 列是 xlsx 里真实存在的（scripts/add-project-column.py 加的），不是前端虚拟出来的，
 * 所以录进来的项目名会跟别的列一样存回表里、跟着备份走。
 * 筛选只是把不匹配的数据行藏起来：xlsx 一个字都不改，刷新页面还认上次的选择。
 */

function projColOf(g) {
  return ((g && g.columns) || []).find(c => c.key === "project") || null;
}

/* 表里有没有这一列：先认后端分组给出的 key=project，老表/老接口再退回按表头文字认 */
function projColLetter() {
  for (const g of state.groups || []) {
    const c = projColOf(g);
    if (c) return c.letter;
  }
  const cols = flashCols();
  return cols.project ? colNameZMLM88(cols.project) : "";
}

/* 这一行填的项目（空格子给空串） */
function projOfRow(r) {
  const c = projColOf(groupOfRowZMLM88(r));
  if (!c) return "";
  const d = state.cells[c.letter + r];
  return d && d.v != null ? String(d.v).trim() : "";
}

function rowEmptyZMLM88(r) {
  const g = groupOfRowZMLM88(r);
  if (!g) return true;
  const one = (g.rows || []).find(x => x.row === r);
  return one ? !!one.empty : false;
}

/* 候选项目：整张表里出现过的都算（一段一段扫，英文/中文排序交给 localeCompare） */
function projOptions() {
  const seen = new Set();
  for (const g of state.groups || []) {
    const c = projColOf(g);
    if (!c) continue;
    for (const row of g.rows || []) {
      const d = state.cells[c.letter + row.row];
      const v = d && d.v != null ? String(d.v).trim() : "";
      if (v) seen.add(v);
    }
  }
  return Array.from(seen).sort((a, b) => a.localeCompare(b, "zh-Hans-CN"));
}

/* 筛选条件：null = 不筛；Set = 只留这些项目。只存浏览器，不动 xlsx */
function projFilterKey() {
  return "zmlm88.projfilter." + (state.file || "") + "." + (state.sheet || "");
}

function loadProjFilter() {
  state.projFilter = null;
  try {
    const raw = JSON.parse(localStorage.getItem(projFilterKey()) || "null");
    if (raw && raw.on && Array.isArray(raw.sel)) state.projFilter = new Set(raw.sel);
  } catch (e) { /* 存的东西坏了就当没筛 */ }
}

function saveProjFilter() {
  try {
    if (!state.projFilter) localStorage.removeItem(projFilterKey());
    else localStorage.setItem(projFilterKey(), JSON.stringify({ on: true, sel: Array.from(state.projFilter) }));
  } catch (e) { /* 私密模式写不了也不影响用 */ }
}

/* 这一行要不要显示：空白行永远留着（方便直接在筛选状态下往上填） */
function projRowVisible(r) {
  const f = state.projFilter;
  if (!f) return true;
  if (rowEmptyZMLM88(r)) return true;
  return f.has(projOfRow(r));
}

/* 筛选弹层里那一串项目 + 行数（没填项目但有内容的行归到「未填」） */
function projFilterItems() {
  const count = new Map();
  let blanks = 0;
  for (const g of state.groups || []) {
    const c = projColOf(g);
    if (!c) continue;
    for (const row of g.rows || []) {
      if (row.empty) continue;
      const d = state.cells[c.letter + row.row];
      const v = d && d.v != null ? String(d.v).trim() : "";
      if (v) count.set(v, (count.get(v) || 0) + 1);
      else blanks++;
    }
  }
  const items = Array.from(count.entries())
    .sort((a, b) => a[0].localeCompare(b[0], "zh-Hans-CN"))
    .map(([name, n]) => ({ name, n, key: name }));
  if (blanks) items.push({ name: say("（未填）"), n: blanks, key: "" });
  return items;
}

/* 勾选状态：Set 里有就算可见 */
function projItemOn(key) {
  const f = state.projFilter;
  return f ? f.has(key) : true;
}

function applyProjFilter() {
  saveProjFilter();
  renderGroupsZMLM88();
  if (state.projPopCol) openProjPop(state.projPopCol, true);   // 弹层跟着重画，别一勾就没了
}

function setProjFilterOn(on) {
  if (!on) state.projFilter = null;
  else if (!state.projFilter) state.projFilter = new Set(projFilterItems().map(it => it.key));
  applyProjFilter();
}

function toggleProjItem(key, on) {
  if (!state.projFilter) state.projFilter = new Set(projFilterItems().map(it => it.key));
  if (on) state.projFilter.add(key); else state.projFilter.delete(key);
  applyProjFilter();
}

function setAllProjItems(on) {
  state.projFilter = on ? new Set(projFilterItems().map(it => it.key)) : new Set();
  applyProjFilter();
}

/* ---------- 漏斗按钮上的弹层 ---------- */

function closeProjPop() {
  const pop = document.getElementById("projPop");
  if (pop) pop.remove();
  state.projPopCol = "";
}

function openProjPop(letter, keepScroll) {
  const anchor = document.querySelector('#groups th.ghp[data-fcol="' + letter + '"]');
  if (!anchor) { closeProjPop(); return; }
  if (state.projPopCol === letter && !keepScroll) { closeProjPop(); return; }   // 再点一下就是收起
  const old = document.getElementById("projPop");
  const oldScroll = old ? (old.querySelector(".fplist") || {}).scrollTop || 0 : 0;
  if (old) old.remove();
  state.projPopCol = letter;

  const items = projFilterItems();
  const onSet = state.projFilter;
  const onCount = items.filter(it => !onSet || onSet.has(it.key)).length;
  const allOn = items.length > 0 && onCount === items.length;
  const noneOn = onCount === 0;

  const pop = document.createElement("div");
  pop.id = "projPop";
  pop.className = "fpop";
  pop.dataset.fcol = letter;
  pop.innerHTML =
    '<div class="fphead">' +
      '<label class="fpall"><input type="checkbox" class="fpallbox"' +
        (allOn ? " checked" : "") + (allOn || noneOn ? "" : " data-indet=1") + '>' +
        '<span>' + escapeHtmlZMLM88(say("全选")) + '</span></label>' +
      '<span class="fpcount">' + escapeHtmlZMLM88(say("已选")) + " " + onCount + "/" + items.length + '</span>' +
    '</div>' +
    '<div class="fplist">' +
      (items.length
        ? items.map(it => '<label class="fpitem"><input type="checkbox" data-key="' + escapeHtmlZMLM88(it.key) + '"' +
            ((!onSet || onSet.has(it.key)) ? " checked" : "") + '>' +
            '<span class="fpname" data-no-i18n>' + escapeHtmlZMLM88(it.name) + '</span>' +
            '<span class="fpn">' + it.n + '</span></label>').join("")
        : '<div class="fpempty">' + escapeHtmlZMLM88(say("这一列还没填过项目")) + '</div>') +
    '</div>' +
    '<div class="fpfoot">' +
      '<button class="fclear">' + escapeHtmlZMLM88(say("清除筛选")) + '</button>' +
      '<button class="fclose">' + escapeHtmlZMLM88(say("关闭")) + '</button>' +
    '</div>';

  document.body.appendChild(pop);
  const box = pop.getBoundingClientRect();
  const r = anchor.getBoundingClientRect();
  let left = r.left;
  if (left + box.width > window.innerWidth - 12) left = window.innerWidth - 12 - box.width;
  let top = r.bottom + 6;
  if (top + box.height > window.innerHeight - 12) top = Math.max(12, r.top - box.height - 6);
  pop.style.left = Math.max(12, left) + "px";
  pop.style.top = Math.max(12, top) + "px";

  const allbox = pop.querySelector(".fpallbox");
  if (allbox && !allOn && !noneOn) allbox.indeterminate = true;
  if (keepScroll) {
    const list = pop.querySelector(".fplist");
    if (list) list.scrollTop = oldScroll;
  }
}

/* 项目单元格里的输入框：回车 / 失焦保存，Esc 还原，选过的立刻成为所有行的候选 */
function projCommit(input) {
  const ref = input.dataset.ref;
  if (!ref) return;
  const raw = String(input.value || "").trim();
  const cur = state.cells[ref] && state.cells[ref].v != null ? String(state.cells[ref].v).trim() : "";
  if (raw === cur) return;
  // 筛选状态下新填的项目先塞进可见集合：不然存完这一行就被自己筛掉了
  if (state.projFilter && raw) { state.projFilter.add(raw); saveProjFilter(); }
  setValueZMLM88(ref, raw === "" ? null : raw);      // 走正常改动流程：脏标记 + 撤销 + 自动保存
  refreshProjDatalist();
  if (state.projPopCol) openProjPop(state.projPopCol, true);   // 弹层里的行数跟着变
}

/* 候选列表跟着数据走：保存完一个项目，所有行的下拉里立刻都能选到 */
function refreshProjDatalist() {
  const dl = document.getElementById("projOptions");
  if (!dl) return;
  const opts = new Set(projOptions());
  $$('#groups input.projinput').forEach(inp => {
    const v = String(inp.value || "").trim();
    if (v) opts.add(v);
  });
  dl.innerHTML = Array.from(opts).sort((a, b) => a.localeCompare(b, "zh-Hans-CN"))
    .map(v => '<option value="' + escapeHtmlZMLM88(v) + '"></option>').join("");
}

function renderGroupsZMLM88() {
  const box = $("#groups");
  if (!box) return;
  closeMcuPop();                                    // 表格要重建了，先把芯片候选弹层收掉
  const groups = state.groups || [];
  if (!groups.length) {
    box.innerHTML = '<div class="g-hint">表里还没认出品类块。组织方式：最左一列竖排合并写品类名' +
      '（STM32 / ESP32-乐鑫 …），它上面一行写表头（芯片 / 编译烧录文件 / 时间），下面若干行记录。</div>';
    return;
  }

  const first = groups[0];
  const cols = first.columns;                       // 同一张表，各段列一致
  const labelLetter = colNameZMLM88(first.label_col);
  const hidden = hiddenSet();
  const pf = state.projFilter;                      // 「所属项目」筛选（null = 不筛）
  const pcol = projColLetter();
  const visCount = new Map();                       // 每段筛完还剩几行：品类的黄块要按这个算高度
  const cutCount = new Map();
  for (const g of groups) {
    let n = 0, cut = 0;
    for (const row of g.rows || []) {
      if (projRowVisible(row.row)) n++; else cut++;
    }
    visCount.set(g.name, n);
    cutCount.set(g.name, cut);
  }
  const out = ['<table class="gsheet"><colgroup><col class="c-rn"><col class="c-label" style="width:' +
    (state.colW[labelLetter] || 132) + 'px"><col class="c-pick">'];
  for (const c of cols) out.push('<col data-c="' + c.letter + '" style="width:' +
    (state.colW[c.letter] || 200) + 'px">');
  out.push('<col class="c-op"></colgroup><tbody>');

  // 最上面那条浅灰带：只标出「注入」「附件」两个前端加的列，不再写 Excel 的列字母
  out.push('<tr class="gcolhead"><th class="rn"></th><th></th><th class="gpickhead">注入</th>');
  for (const c of cols) out.push('<th></th>');
  out.push('<th>附件</th></tr>');

  // 表头上方的大标题（B3:E4 那种横向合并）：整行铺满黄底，右边不留白口子
  const title = sheetTitle(groups);
  if (title) {
    out.push('<tr class="gtitle"><th class="rn">' + title.row + '</th><td colspan="' +
      (cols.length + 3) + '" data-no-i18n' + softStyleAttr(title.style) + '>' + escapeHtmlZMLM88(title.text) + '</td></tr>');
  }

  const headOf = new Map();     // 表头行 -> group
  const rowOf = new Map();      // 数据行 -> { g, empty }
  for (const g of groups) {
    headOf.set(g.header_row, g);
    for (const row of g.rows) rowOf.set(row.row, { g, empty: row.empty });
  }

  const lastRow = groups[groups.length - 1].last_row;
  let curG = "";                                    // 段间空行算上一段的，拖动时一起走
  for (let r = first.header_row; r <= lastRow; r++) {
    const g = headOf.get(r);
    if (g) {
      const name = escapeHtmlZMLM88(g.name);
      const key = escapeHtmlZMLM88(g.name);
      const off = hidden.has(g.name);
      curG = g.name;
      out.push('<tr class="gheadrow' + (state.selGroup === g.name ? " gsel" : "") +
        '" data-g="' + key + '"><th class="rn">' + r + '</th>');
      // 品类名的黄块从表头这一行就开始，一直盖到本段最后一行（跟线上那版一样，名字在整块里居中）
      const ld0 = state.cells[g.label_ref] || {};
      const span = off ? 1 : (visCount.get(g.name) || 0) + 1;
      out.push('<th class="glabel glabeltop' + (off ? " collapsed" : "") + '" rowspan="' + span + '"' +
        softStyleAttr(ld0.s || {}) +
        ' title="按住这里（或这一整行）拖动整个品类段，放到别的品类上/下">' +
        '<span class="grip">≡</span>' +
        (off
          ? '<span data-no-i18n>' + escapeHtmlZMLM88(g.name) + '</span><i>已隐藏 ' + g.rows.length + ' 行</i>'
          : '<span data-no-i18n>' + escapeHtmlZMLM88(g.name) + '</span>' +
            (pf && cutCount.get(g.name) ? '<i>' + escapeHtmlZMLM88(say("筛掉") + " " + cutCount.get(g.name) + " " + say("行")) + '</i>' : '')) + '</th>');
      out.push('<th class="gpick"></th>');
      for (const c of g.columns) {
        if (c.key === "project") {
          // 「所属项目」表头上多一个漏斗：按项目多选筛行，只影响显示，不动 xlsx
          out.push('<th class="gh ghp" data-fcol="' + c.letter + '">' +
            escapeHtmlZMLM88(headerTextZMLM88(c.header)) +
            '<button class="fbtn' + (pf ? " on" : "") + '" data-fcol="' + c.letter + '" title="' +
            escapeHtmlZMLM88(say("按项目筛选")) + '">' + (pf ? "▼" : "▽") + '</button></th>');
          continue;
        }
        out.push('<th class="gh">' + escapeHtmlZMLM88(headerTextZMLM88(c.header)) + '</th>');
      }
      out.push('<th class="gop">' +
        '<button class="gadd" data-group="' + name + '" title="在「' + name + '」最后加一条记录">＋ 记录</button>' +
        '<button class="ghide" data-group="' + name + '" title="' +
        (off ? "把这个品类展开" : "把这个品类折叠起来，只留一行") + '">' + (off ? "展开" : "隐藏") + '</button>' +
        '<button class="gdel" data-group="' + name + '" title="删除整个「' + name +
        '」品类：表头 + 全部 ' + g.rows.length + ' 条记录一起删（会先备份）">删除</button>' +
        '</th></tr>');
      continue;
    }
    const hit = rowOf.get(r);
    if (!hit) {                                    // 段与段之间的空行：照 Excel 合并成一整块空白，只留左边行号
      let n = 1;
      while (r + n <= lastRow && !headOf.has(r + n) && !rowOf.get(r + n)) n++;
      out.push('<tr class="gspacer" data-g="' + escapeHtmlZMLM88(curG) + '"><th class="rn">' + r +
        '</th><td class="gblank" colspan="' + (cols.length + 3) + '" rowspan="' + n + '"></td></tr>');
      for (let k = 1; k < n; k++) {
        out.push('<tr class="gspacer gspacer-next" data-g="' + escapeHtmlZMLM88(curG) + '"><th class="rn">' +
          (r + k) + '</th></tr>');
      }
      r += n - 1;
      continue;
    }
    const gg = hit.g;
    if (hidden.has(gg.name)) continue;             // 这一段折起来了，数据行不摆
    if (!projRowVisible(r)) continue;              // 被「所属项目」筛选掉的，不摆（xlsx 里还在）
    const rc = [state.selGroup === gg.name ? "gsel" : "",
                (state.batch && state.batchSel.has(r)) ? "bsel" : ""].filter(Boolean).join(" ");
    out.push('<tr data-r="' + r + '" data-g="' + escapeHtmlZMLM88(gg.name) + '"' +
      (rc ? ' class="' + rc + '"' : '') + '><th class="rn">' + r + '</th>');
    out.push('<td class="pickcell' + (state.batch ? " batchcell" : "") + '">' + (state.batch
      ? '<input class="batchbox" type="checkbox" value="' + r + '"' +
        (state.batchSel.has(r) ? " checked" : "") + ' title="勾上这一行，最后一起删">'
      : '<input class="pickradio" type="radio" name="pick" value="' + r + '"' +
        (state.selRow === r ? " checked" : "") + ' title="选中第 ' + r + ' 行去注入">') + '</td>');
    for (const c of gg.columns) {
      const ref = c.letter + r;
      const data = state.cells[ref] || { v: null };
      const value = data.v === null || data.v === undefined ? "" : String(data.v);
      if (c.key === "mcu") {
        // 每一段的「芯片」格都点一下弹候选：海思取 BurnTool 芯片表，乐鑫用固定表，
        // STM32 给常见料号（烧录不看它，但网页这一列要留着），其余段只列表里用过的型号。
        const kind = isEspGroup(gg.name) ? "esp"
          : (isHisGroup(gg.name) ? "hs" : (isStmGroup(gg.name) ? "stm" : "gen"));
        out.push('<td data-ref="' + ref + '" class="mcucell"' + styleAttr(data.s || {}) + '>' +
          '<div class="mcukey" data-ref="' + ref + '" data-kind="' + kind + '" title="点一下选芯片，也可以直接敲型号">' +
          (value
            ? '<span class="v" data-no-i18n>' + escapeHtmlZMLM88(value) + '</span>'
            : '<span class="v ph">选芯片</span>') +
          '<span class="ar">▾</span></div></td>');
        continue;
      }
      if (c.key === "project") {
        // 「所属项目」：一个可输入的下拉框（datalist）。选已有的项目，或者直接敲个新的，
        // 回车 / 失焦自动存盘，新名字立刻成为所有行的候选。
        out.push('<td data-ref="' + ref + '" class="projcell"' + styleAttr(data.s || {}) + '>' +
          '<input class="projinput" type="text" data-ref="' + ref + '" list="projOptions" value="' +
          escapeHtmlZMLM88(value) + '" placeholder="' + escapeHtmlZMLM88(say("选或填项目")) +
          '" autocomplete="off" spellcheck="false" data-no-i18n></td>');
        continue;
      }
      out.push('<td data-ref="' + ref + '" data-no-i18n' + styleAttr(data.s || {}) + '>' + escapeHtmlZMLM88(value) + '</td>');
    }
    const saved = localStorage.getItem("zmlm88.hex.row." + r) || "";
    out.push('<td class="gop">' +
      '<button class="attachbtn' + (saved ? " done" : "") + '" data-hex-row="' + r + '" title="' +
      (saved ? "上次上传：" + escapeHtmlZMLM88(saved) + "　" : "") + '上传附件到本机 data\\firmware 目录">' + (saved ? "✓" : "＋") + '</button>' +
      '<button class="dlbtn" data-hex-row="' + r + '" title="从本机 data\\firmware 目录下载这一行的文件">↓</button>' +
      '<button class="rowdel" data-row="' + r + '" title="删除这一条记录">×</button>' +
      '</td></tr>');
  }
  // 最后一块下面的页脚：表底写的作者 / 联系方式 / 芯片系列说明，照 Excel 原样摆出来
  for (const f of state.footer || []) {
    const fr = f.row;
    const vals = {};
    for (const one of f.cells || []) vals[one.letter] = String(one.v == null ? "" : one.v);
    if (f.empty) {
      out.push('<tr class="gspacer"><th class="rn">' + fr +
        '</th><td class="gblank" colspan="' + (cols.length + 3) + '"></td></tr>');
      continue;
    }
    const labelV = vals[labelLetter] || "";
    const parts = [];
    for (const c of cols) {
      const v = footerTextZMLM88(vals[c.letter]);
      if (v) parts.push(v);
    }
    const ld = state.cells[labelLetter + fr] || {};
    out.push('<tr class="gfoot"><th class="rn">' + fr + '</th>' +
      '<td class="gfootlabel" data-no-i18n' + softStyleAttr(ld.s || {}) + '>' + escapeHtmlZMLM88(labelV) + '</td>' +
      '<td class="gfoottext" colspan="' + (cols.length + 1) + '" data-no-i18n>' +
      escapeHtmlZMLM88(parts.join("　|　")) + '</td>' +
      '<td class="gop"></td></tr>');
  }
  out.push("</tbody></table>");
  // 「所属项目」的候选：整张表出现过 + 这次正打着的，每次重画都重算一遍
  if (pcol) {
    const opts = new Set(projOptions());
    $$('#groups input.projinput').forEach(inp => {
      const v = String(inp.value || "").trim();
      if (v && inp.value !== "") opts.add(v);
    });
    out.push('<datalist id="projOptions">' + Array.from(opts)
      .sort((a, b) => a.localeCompare(b, "zh-Hans-CN"))
      .map(v => '<option value="' + escapeHtmlZMLM88(v) + '"></option>').join("") + '</datalist>');
  }
  box.innerHTML = out.join("");
  fitColWidths();
  paintHexButtons();
  updateSub();
}

/* 整张表铺满窗口：行号/品类名/注入/附件这几列宽度固定，多出来的横向空间按原比例分给数据列，
   跟 Excel 里把窗口拉宽后表格跟着变宽一个感觉 */
function fitColWidths() {
  const box = $("#groups");
  if (!box) return;
  const table = box.querySelector("table.gsheet");
  if (!table) return;
  const dataCols = Array.from(table.querySelectorAll("col[data-c]"));
  if (!dataCols.length) return;
  const labelCol = table.querySelector("col.c-label");
  // 品类名那列照 Excel 原宽容易被撑成一大块，压到 168 以内，多出来的让给数据列
  const rawLabel = labelCol ? (parseFloat(labelCol.style.width) || 132) : 132;
  const labelW = Math.max(120, Math.min(rawLabel, 168));
  if (labelCol) labelCol.style.width = labelW + "px";
  // 表格不再铺满整屏：最多 1560 宽、左右各留 16px，再加 1px 边框，剩下的才分给数据列
  const avail = Math.min(1560, box.clientWidth - 32) - 2;
  const opCol = table.querySelector("col.c-op");            // 「＋记录/隐藏/×」那列，宽度跟着 CSS 走
  const opW = opCol ? (parseFloat(getComputedStyle(opCol).width) || 158) : 158;
  const rest = Math.max(240, avail - 44 - labelW - 42 - opW);
  const weights = dataCols.map(el => parseFloat(el.style.width) || 200);
  const sum = weights.reduce((a, b) => a + b, 0) || 1;
  dataCols.forEach((el, i) => {
    el.style.width = Math.max(80, Math.round(rest * weights[i] / sum)) + "px";
  });
}

/* ---------- 品类段的折叠（隐藏）与选中，都只在前端记，不动 xlsx ---------- */

function hideKey() {
  return "zmlm88.hide." + (state.file || "") + "." + (state.sheet || "");
}

function hiddenSet() {
  try {
    const arr = JSON.parse(localStorage.getItem(hideKey()) || "[]");
    return new Set(Array.isArray(arr) ? arr : []);
  } catch (e) {
    return new Set();
  }
}

function setHidden(name, off) {
  const s = hiddenSet();
  if (off) s.add(name); else s.delete(name);
  localStorage.setItem(hideKey(), JSON.stringify(Array.from(s)));
}

function toggleGroup(name) {
  setHidden(name, !hiddenSet().has(name));
  renderGroupsZMLM88();
}

function selectGroup(name) {
  state.selGroup = state.selGroup === name ? null : name;
  $$("#groups tr[data-g]").forEach(tr => tr.classList.toggle("gsel", tr.dataset.g === state.selGroup));
}

/* ---------- 整段拖动排序 ----------
   用指针事件自己实现，不用 HTML5 的 draggable：表格（尤其是 td/th + zoom）里原生的
   drop 事件很不靠谱，经常 dragend 了也不触发 drop。这里按下 → 移动超过 5px 才算拖，
   拖动中实时算落点并画蓝线，松手就整段挪过去。 */

function dragRowsOf(name) {
  return $$("#groups tr[data-g]").filter(tr => tr.dataset.g === name);
}

function clearDropMark() {
  $$("#groups tr.dropbefore, #groups tr.dropafter")
    .forEach(tr => tr.classList.remove("dropbefore", "dropafter"));
}

// 从按下的地方判断是哪一段的抓手：表头整行、品类名那格、左侧行号都算
function dragGrabOf(el) {
  if (!el || !el.closest) return "";
  if (el.closest("button, input, .gop")) return "";        // 按钮和圆点不抢
  const tr = el.closest("#groups tr[data-g]");
  if (!tr) return "";
  if (tr.classList.contains("gheadrow")) return tr.dataset.g;
  if (el.closest("th.glabel, td.glabel, th.rn")) return tr.dataset.g;
  return "";
}

function dragGhost(text) {
  const el = document.createElement("div");
  el.className = "dragghost";
  el.textContent = "移动整段：" + text;
  document.body.appendChild(el);
  return el;
}

function updateDropMark(x, y) {
  const d = state.drag;
  if (!d) return;
  const el = document.elementFromPoint(x, y);
  const tr = el && el.closest ? el.closest("#groups tr[data-g]") : null;
  if (!tr || !tr.dataset.g || tr.dataset.g === d.name) {
    clearDropMark(); d.over = ""; return;
  }
  const name = tr.dataset.g;
  const rows = dragRowsOf(name);
  if (!rows.length) return;
  const top = rows[0].getBoundingClientRect().top;
  const bottom = rows[rows.length - 1].getBoundingClientRect().bottom;
  const after = y > (top + bottom) / 2;               // 上半截插到它前面，下半截插到后面
  if (d.over === name && d.after === after) return;
  clearDropMark();
  (after ? rows[rows.length - 1] : rows[0]).classList.add(after ? "dropafter" : "dropbefore");
  d.over = name;
  d.after = after;
}

function onPointerDown(ev) {
  if (ev.button !== 0 || state.edit) return;
  const name = dragGrabOf(ev.target);
  if (!name) return;
  state.drag = { name, x0: ev.clientX, y0: ev.clientY, active: false,
                 over: "", after: false, ghost: null };
}

function onPointerMove(ev) {
  const d = state.drag;
  if (!d) return;
  const dx = ev.clientX - d.x0;
  const dy = ev.clientY - d.y0;
  if (!d.active) {
    if (Math.abs(dx) < 5 && Math.abs(dy) < 5) return;      // 只是点了一下，不算拖
    d.active = true;
    suppressClick = true;
    dragRowsOf(d.name).forEach(tr => tr.classList.add("dragging"));
    document.body.classList.add("gdragging");
    d.ghost = dragGhost(d.name);
  }
  ev.preventDefault();
  if (d.ghost) {
    d.ghost.style.left = (ev.clientX + 14) + "px";
    d.ghost.style.top = (ev.clientY - 12) + "px";
  }
  updateDropMark(ev.clientX, ev.clientY);
}

function onPointerUp(ev) {
  const d = state.drag;
  if (!d) return;
  state.drag = null;
  if (d.ghost) d.ghost.remove();
  document.body.classList.remove("gdragging");
  clearDropMark();
  $$("#groups tr.dragging").forEach(tr => tr.classList.remove("dragging"));
  if (!d.active) return;                                   // 没动过，当普通点击
  if (ev) ev.preventDefault();
  setTimeout(() => { suppressClick = false; }, 300);        // 保险：没等到 click 也要复位
  const names = (state.groups || []).map(g => g.name);
  if (!d.over) return;                                     // 放到空白处，什么也不做
  const rest = names.filter(n => n !== d.name);
  const to = rest.indexOf(d.over) + (d.after ? 1 : 0);
  const from = names.indexOf(d.name);
  if (to < 0 || to === from) return;                       // 拖回原位
  reorderGroup(d.name, to);
}

async function reorderGroup(name, to) {
  if (state.edit) commitEditZMLM88();
  if (state.dirty.size) await saveNowZMLM88();
  try {
    const d = await api("/api/groups/reorder", "POST", { group: name, to, editor: editorName() });
    await loadStateZMLM88({ silent: true });
    toast("「" + name + "」已挪到第 " + (to + 1) + " 段" + (d.moved > 1 ? "（挪了 " + d.moved + " 步）" : ""));
  } catch (err) {
    toast("拖动失败：" + (err.message || err));
  }
}

/* 整表缩放（不动数据，只是把表格按比例显示） */
const ZOOM_STEPS = ["1", "0.9", "0.8", "0.67", "0.5"];

/* 缩放只认下拉里列出的那几档；存过别的值（比如早先的 1.1）就回落到 100% */
function zoomValue() {
  const raw = String(localStorage.getItem("zmlm88.zoom") || "1").trim();
  return ZOOM_STEPS.indexOf(raw) >= 0 ? raw : "1";
}

function applyZoomZMLM88() {
  const sel = $("#zoomSel");
  const v = sel ? zoomValue() : "1";                  // 下拉去掉了就一直按 100% 显示
  if (sel && String(localStorage.getItem("zmlm88.zoom") || "") !== v) {
    localStorage.setItem("zmlm88.zoom", v);          // 顺手把不合法的旧值清掉
  }
  const z = Number(v) || 1;
  const box = $("#groups");
  if (box) box.style.zoom = z === 1 ? "" : String(z);
  if (sel) sel.value = v;
  fitColWidths();          // 缩放后可视宽度变了，列宽重新分一次
}

/* 表最上方那行横向合并的大标题（「模组烧录工具版本管理」之类） */
function sheetTitle(groups) {
  const b = state.bounds;
  if (!b) return null;
  for (const m of state.merges || []) {
    const r1 = m[0], c1 = m[1], r2 = m[2], c2 = m[3];
    if (r1 !== b.min_row || c2 <= c1) continue;
    if (r2 >= groups[0].header_row) continue;       // 太靠下的不算标题
    const cell = state.cells[colNameZMLM88(c1) + r1] || {};
    const text = cell.v === null || cell.v === undefined ? "" : String(cell.v).trim();
    if (!text) continue;
    return { row: r1, text, style: cell.s || {} };
  }
  return null;
}

function styleAttr(style) {
  const css = style ? cellStyle(style) : "";
  return css ? ' style="' + css + '"' : "";
}

/* ---------- 分组的三个动作：切视图 / 加记录 / 加品类 ---------- */

async function addGroupRow(name) {
  if (!name) return;
  if (state.edit) commitEditZMLM88();
  if (state.dirty.size) await saveNowZMLM88();
  try {
    const d = await api("/api/groups/add-row", "POST", { group: name, editor: editorName() });
    await loadStateZMLM88({ silent: true });
    toast("已在「" + name + "」加一条（第 " + d.row + " 行），填芯片和文件吧");
    const g = groupOfRowZMLM88(d.row);
    const col = g && g.columns.length ? g.columns[0].letter : "C";
    const td = document.querySelector('#groups td[data-ref="' + col + d.row + '"]');
    if (td) { selectCellZMLM88(td.dataset.ref); td.scrollIntoView({ block: "center" }); }
  } catch (err) {
    toast("添加失败：" + (err.message || err));
  }
}

async function deleteGroupRow(row) {
  const g = groupOfRowZMLM88(row);
  if (!g) { toast("这一行不属于任何品类"); return; }
  if (!confirm(sayf("删除「{name}」第 {row} 行这条记录？\n\n" +
                    "保存前会自动备份，误删可从「历史备份」找回。", { name: g.name, row }))) return;
  try {
    await api("/api/groups/delete-row", "POST", { row, editor: editorName() });
    await loadStateZMLM88({ silent: true });
    toast("已删除第 " + row + " 行");
  } catch (err) {
    toast("删除失败：" + (err.message || err));
  }
}

/* ---------- 删整个品类 ---------- */

async function deleteWholeGroup(name) {
  const g = (state.groups || []).find(x => x.name === name);
  if (!g) { toast("没有这个品类"); return; }
  if (state.dirty.size) await saveNowZMLM88();
  const n = g.rows.length;
  if (!confirm(sayf("删除整个品类「{name}」？\n\n" +
                    "会连同表头一起删掉 {total} 行（{n} 条记录）。\n" +
                    "它在「烧录程序」里的登记（data\\tools.db）会一起清掉；上传的 exe 副本也删，指向 Program Files 那种外部路径不动。\n" +
                    "保存前会自动备份，误删可从「历史备份」找回。",
                    { name, total: n + 1, n }))) return;
  try {
    const res = await api("/api/groups/delete", "POST", { group: name, editor: editorName() });
    if (state.selGroup === name) state.selGroup = null;
    toolsStatusZMLM88 = null;                 // 品类没了，登记状态也变了
    await loadStateZMLM88({ silent: true });
    toast(res && res.tool_removed ? "已删除品类：" + name + "（登记表里那条也清了）" : "已删除品类：" + name);
  } catch (err) {
    const st = err && err.status ? "（HTTP " + err.status + "）" : "";
    console.error("删除品类失败", err);
    toast("删除品类失败" + st + "：" + ((err && err.message) || err) + "　可按 Ctrl+F5 刷新后重试");
  }
}

/* ---------- 批量删除 ---------- */

function enterBatch() {
  state.batch = true;
  state.batchSel.clear();
  render();
  renderBatchBarZMLM88();
}

function exitBatch() {
  state.batch = false;
  state.batchSel.clear();
  render();
  renderBatchBarZMLM88();
}

function renderBatchBarZMLM88() {
  const bar = $("#batchBar");
  const btn = $("#btnBatchDel");
  if (!bar) return;
  bar.hidden = !state.batch;
  if (btn) btn.classList.toggle("on", state.batch);
  const n = state.batchSel.size;
  const count = $("#batchCount");
  if (count) count.textContent = String(n);
  const del = $("#batchDo");
  if (del) {
    del.removeAttribute("disabled");            // 别让它一直是灰的（点得动，没勾选会提示怎么勾）
    del.textContent = n ? "删除所选 " + n + " 行" : "删除所选";
    del.classList.toggle("warn", n === 0);
  }
}

function toggleBatchRow(r, on) {
  if (on) state.batchSel.add(r); else state.batchSel.delete(r);
  const tr = document.querySelector('#groups tr[data-r="' + r + '"]');
  const rc = [state.selGroup && tr && tr.dataset.g === state.selGroup ? "gsel" : "",
              state.batchSel.has(r) ? "bsel" : ""].filter(Boolean).join(" ");
  if (tr) tr.className = rc;
  const cb = tr && tr.querySelector("input.batchbox");
  if (cb) cb.checked = state.batchSel.has(r);      // 点行号勾选时也要把方框的勾对上
  renderBatchBarZMLM88();
}

function batchAll(on) {
  const rows = $$("#groups tr[data-r]").map(tr => Number(tr.dataset.r));
  state.batchSel.clear();
  if (on) rows.forEach(r => state.batchSel.add(r));
  render();
  renderBatchBarZMLM88();
}

async function doBatchDelete() {
  const rows = Array.from(state.batchSel).sort((a, b) => a - b);
  if (!rows.length) {
    toast("还没勾选记录：在这一行的任意一格上点一下（或最左边的行号），框里出现勾再点「删除所选」");
    return;
  }
  if (state.dirty.size) await saveNowZMLM88();
  // 顺便说清楚会不会连品类一起没
  const gone = [];
  for (const g of state.groups || []) {
    const span = g.last_row - g.first_row + 1;
    const hit = rows.filter(r => r >= g.first_row && r <= g.last_row).length;
    if (hit && hit >= span) gone.push(g.name);
  }
  const en = window.zmlm88GetLang && window.zmlm88GetLang() === "en";
  const extra = gone.length
    ? sayf("其中「{names}」的记录被全部勾中，整段品类会一起删掉。", { names: gone.join(en ? '", "' : "」「") })
    : "";
  const msg = sayf("删除勾选的 {count} 行（第 {rows} 行）？{extra}" +
    "\n\n保存前会自动备份，误删可从「历史备份」找回。",
    { count: rows.length, rows: rows.join(en ? ", " : "、"), extra });
  if (!confirm(msg)) return;
  try {
    const r = await api("/api/groups/delete-rows", "POST", { rows, editor: editorName() });
    state.batchSel.clear();
    if ((r.groups_removed || []).includes(state.selGroup)) state.selGroup = null;
    if ((r.groups_removed || []).length) toolsStatusZMLM88 = null;   // 整段被删，登记状态也变了
    await loadStateZMLM88({ silent: true });
    renderBatchBarZMLM88();
    toast("已删除 " + (r.rows || []).length + " 行" +
          (r.groups_removed && r.groups_removed.length ? "（含整段：" + r.groups_removed.join("、") + "，登记表里那些也清了）" : ""));
  } catch (err) {
    const st = err && err.status ? " (HTTP " + err.status + ")" : "";
    const msg = say((err && err.message) || String(err));
    console.error("批量删除失败", err);
    toast(say("批量删除失败") + st + ". " + msg + " " + say("可按 Ctrl+F5 刷新后重试"));
    showBannerZMLM88(say("批量删除失败") + st + ". " + msg + " " +
      say("如果表正在 Excel 里打开，请先关掉再删。"), "err");
  }
}

async function addGroup() {
  const raw = prompt(say("新品类名称（例如 涂鸦智能、芯科科技）\n\n会照最后一个品类的样式在表尾加一段：空行 + 表头 + 1 行记录，不够再按「+ Record」。"));
  if (raw === null) return;
  const name = raw.trim();
  if (!name) return;
  if (state.edit) commitEditZMLM88();
  if (state.dirty.size) await saveNowZMLM88();
  try {
    await api("/api/groups/add", "POST", { name, rows: 1, editor: editorName() });
    await loadStateZMLM88({ silent: true });
    toast("已新增品类：" + name);
  } catch (err) {
    toast("新增失败：" + (err.message || err));
  }
}

async function loadStateZMLM88(opts = {}) {
  const d = await api("/api/state");
  state.rev = d.revision;
  state.file = d.file;
  state.sheet = d.sheet;
  state.bounds = d.bounds;
  state.cells = d.cells || {};
  state.colW = d.col_widths || {};
  state.rowH = d.row_heights || {};
  state.merges = d.merges || [];
  state.groups = d.groups || [];
  state.footer = d.footer || [];
  state.flash.cols = null;
  state.meta = { updated_at: d.updated_at, updated_by: d.updated_by };
  loadProjFilter();                       // 「所属项目」筛选按 文件+工作表 记在浏览器里，刷新还认
  indexMerges();
  state.dirty.clear();
  state.undo.length = 0;
  state.redo.length = 0;
  state.edit = null;
  if (state.batch) {                     // 删完再刷新时把已经不在的行从勾选里剔掉
    const alive = new Set();
    state.groups.forEach(g => g.rows.forEach(row => alive.add(row.row)));
    Array.from(state.batchSel).forEach(r => { if (!alive.has(r)) state.batchSel.delete(r); });
  }
  render();
  renderBatchBarZMLM88();
  hideBanner();
  const first = colNameZMLM88(state.bounds.min_col) + state.bounds.min_row;
  selectCellZMLM88(state.sel && tdOf(state.sel) ? state.sel : first);
  if (!opts.silent) setChipZMLM88("已就绪", "ok");
}

/* ------------------------------------------------------------ 单元格定位 */

/* 表格坐标 -> 单元格地址；落在合并格里就换算成左上角那一格 */
function cellAt(r, c) {
  const b = state.bounds;
  if (!b) return null;
  if (r < b.min_row || r > b.max_row || c < b.min_col || c > b.max_col) return null;
  const key = r + "," + c;
  if (state.covered.has(key)) {
    const anchor = state.anchorOf.get(key);
    return anchor ? anchor : null;
  }
  return colNameZMLM88(c) + r;
}

function tdOf(ref) {
  return document.querySelector('#groups td[data-ref="' + ref + '"]');
}

function ensureVisible(td) {
  const wrap = $("#groups");
  const rect = td.getBoundingClientRect();
  const box = wrap.getBoundingClientRect();
  if (rect.top < box.top + 36) wrap.scrollTop -= (box.top + 36) - rect.top;
  else if (rect.bottom > box.bottom) wrap.scrollTop += rect.bottom - box.bottom + 6;
  if (rect.left < box.left + 52) wrap.scrollLeft -= (box.left + 52) - rect.left;
  else if (rect.right > box.right) wrap.scrollLeft += rect.right - box.right + 6;
}

function selectCellZMLM88(ref) {
  $$("td.sel").forEach(el => el.classList.remove("sel"));
  const td = tdOf(ref);
  if (!td) { state.sel = null; return; }
  td.classList.add("sel");
  state.sel = ref;
  if (state.selRow && state.selRow !== parseRefZMLM88(ref).r) clearRowSel();
  ensureVisible(td);
}

/* ------------------------------------------------------------ 整行选中 */

function clearRowSel() {
  state.selRow = null;
  $$("tr.rowsel").forEach(tr => tr.classList.remove("rowsel"));
}

function markRow(r) {
  $$("tr.rowsel").forEach(tr => tr.classList.remove("rowsel"));
  const tr = document.querySelector('tr[data-r="' + r + '"]');
  if (!tr) { state.selRow = null; return false; }
  tr.classList.add("rowsel");
  state.selRow = r;
  $$('#groups input.pickradio').forEach(rd => { rd.checked = Number(rd.value) === r; });
  return true;
}

function selectRow(r) {
  const tr = document.querySelector('tr[data-r="' + r + '"]');
  if (!tr) return;
  const td = tr.querySelector("td[data-ref]");
  if (td) selectCellZMLM88(td.dataset.ref);
  markRow(r);
}

function selectedRow() {
  if (state.selRow) return state.selRow;
  if (state.sel) return parseRefZMLM88(state.sel).r;
  return 0;
}

/* 只在所属品类块里上下左右走，走到头就停 */
function moveSelZMLM88(dr, dc) {
  if (!state.sel) return;
  const p = parseRefZMLM88(state.sel);
  const g = groupOfRowZMLM88(p.r);
  if (!g) return;
  const cols = g.columns.map(c => c.letter);
  const r = p.r + dr;
  const i = cols.indexOf(colNameZMLM88(p.c)) + dc;
  if (r < g.first_row || r > g.last_row || i < 0 || i >= cols.length) return;
  const ref = cols[i] + r;
  if (tdOf(ref)) selectCellZMLM88(ref);
}

/* ------------------------------------------------------------ 编辑 */

function paintCell(ref) {
  const td = tdOf(ref);
  if (!td) return;
  if (state.edit && state.edit.ref === ref) return;
  const d = state.cells[ref] || { v: null };
  const txt = d.v === null || d.v === undefined ? "" : String(d.v);
  const pin = td.querySelector("input.projinput");   // 「所属项目」格里本来就是个输入框
  if (pin) {
    if (pin.value !== txt) pin.value = txt;          // 只换值：写成 textContent 会把下拉框整个抹掉
    td.classList.toggle("dirty", state.dirty.has(ref));
    refreshProjDatalist();
    return;
  }
  const key = td.querySelector(".mcukey .v");   // 乐鑫那格是「文字 + ▾」，只换文字
  if (key) {
    key.textContent = txt || "选芯片";
    key.classList.toggle("ph", !txt);
  } else {
    td.textContent = txt;
  }
  td.classList.toggle("dirty", state.dirty.has(ref));
}

function startEdit(ref, initial) {
  if (!ref) return;
  if (state.edit) commitEditZMLM88();
  const td = tdOf(ref);
  if (!td) return;
  const pin = td.querySelector("input.projinput");
  if (pin) {                    // 双击 / F2 落到项目格：把焦点给那个输入框，别套一层 textarea
    selectCellZMLM88(ref);
    if (initial != null) pin.value = initial;
    pin.focus();
    pin.select();
    return;
  }
  const d = state.cells[ref] || { v: null };
  const cur = d.v === null || d.v === undefined ? "" : String(d.v);
  const ta = document.createElement("textarea");
  ta.className = "cellinput";
  ta.value = initial != null ? initial : cur;
  td.textContent = "";
  td.appendChild(ta);
  state.edit = { ref, td, ta, orig: cur };
  selectCellZMLM88(ref);
  ta.focus();
  if (initial != null) ta.setSelectionRange(ta.value.length, ta.value.length);
  else ta.select();
  ta.addEventListener("keydown", onEditKeydown);
  ta.addEventListener("paste", onEditPaste);
  ta.addEventListener("blur", () => {
    if (state.edit && state.edit.ta === ta) commitEditZMLM88();
  });
}

function commitEditZMLM88() {
  const e = state.edit;
  if (!e) return;
  state.edit = null;
  const raw = e.ta.value;
  const val = raw === "" ? null : raw;
  e.ta.remove();
  const before = e.orig === "" ? null : e.orig;
  const a = val === null ? "" : String(val);
  const b = before === null ? "" : String(before);
  if (a !== b) setValueZMLM88(e.ref, val);
  else paintCell(e.ref);
  selectCellZMLM88(e.ref);
}

function cancelEdit() {
  const e = state.edit;
  if (!e) return;
  state.edit = null;
  e.ta.remove();
  paintCell(e.ref);
  selectCellZMLM88(e.ref);
}

function onEditKeydown(ev) {
  const e = state.edit;
  if (!e) return;
  if (ev.key === "Escape") {
    ev.preventDefault();
    cancelEdit();
    return;
  }
  if (ev.key === "Enter" && !ev.shiftKey) {
    ev.preventDefault();
    commitEditZMLM88();
    moveSelZMLM88(1, 0);
    return;
  }
  if (ev.key === "Tab") {
    ev.preventDefault();
    const dir = ev.shiftKey ? -1 : 1;
    commitEditZMLM88();
    moveSelZMLM88(0, dir);
  }
}

function onEditPaste(ev) {
  const e = state.edit;
  if (!e) return;
  const text = (ev.clipboardData || window.clipboardData).getData("text/plain");
  if (!text || !/\t|\n/.test(text)) return;
  ev.preventDefault();
  const ref = e.ref;
  e.ta.remove();
  state.edit = null;
  paintCell(ref);
  distribute(ref, text);
  selectCellZMLM88(ref);
}

/* ---------- 「芯片」「编译烧录文件」填好后，同一行的「时间」自动写今天 ---------- */

function colKeyOf(ref) {
  const p = parseRefZMLM88(ref);
  const g = groupOfRowZMLM88(p.r);
  if (!g) return "";
  const letter = colNameZMLM88(p.c);
  const c = (g.columns || []).find(x => x.letter === letter);
  return c ? (c.key || "") : "";
}

function timeLetterOf(r) {
  const g = groupOfRowZMLM88(r);
  if (!g) return null;
  const c = (g.columns || []).find(x => x.key === "time");
  return c ? c.letter : null;
}

/* 现在的时间，精确到秒：2026-12-08 07:30:45 */
function nowStrZMLM88() {
  const d = new Date();
  const p = n => String(n).padStart(2, "0");
  return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) +
    " " + p(d.getHours()) + ":" + p(d.getMinutes()) + ":" + p(d.getSeconds());
}

function stampTime(ref, val) {
  if (val === null || val === undefined || String(val).trim() === "") return;
  const key = colKeyOf(ref);
  if (key !== "mcu" && key !== "file") return;        // 只认「芯片」「编译烧录文件」
  const r = parseRefZMLM88(ref).r;
  const letter = timeLetterOf(r);
  if (!letter) return;
  const tref = letter + r;
  if (tref === ref) return;
  const now = nowStrZMLM88();
  const cur = state.cells[tref] ? state.cells[tref].v : null;
  if (cur && String(cur).slice(0, 19) === now) return;   // 同一秒里已经记过，不重复写
  setValueZMLM88(tref, now);                                   // 走正常改动流程，Ctrl+Z 能撤
}

/* ------------------------------------------------------------ 取值与撤销 */

function setValueZMLM88(ref, val, record = true) {
  const cur = state.cells[ref] ? state.cells[ref].v : null;
  if (record) {
    state.undo.push({ ref, before: cur, after: val });
    if (state.undo.length > 300) state.undo.shift();
    state.redo.length = 0;
  }
  state.cells[ref] = Object.assign({}, state.cells[ref] || {}, { v: val });
  state.dirty.add(ref);
  paintCell(ref);
  scheduleSaveZMLM88();
  if (record) stampTime(ref, val);   // 芯片 / 烧录文件填好了，顺手把「时间」记成今天
}

function applyValue(ref, val) {
  state.cells[ref] = Object.assign({}, state.cells[ref] || {}, { v: val });
  state.dirty.add(ref);
  paintCell(ref);
  scheduleSaveZMLM88();
}

/* 选中一格按 Ctrl+C：把这一格的值放进剪贴板。
   页面里没有真正的文本选区（格子是画出来的），不给这一步的话浏览器复制的是空，
   芯片型号想抄到「-Device」那类输入框里就抄不动。 */
function copySelZMLM88() {
  const ref = state.sel;
  if (!ref) return false;
  const d = state.cells[ref];
  const val = d && d.v !== null && d.v !== undefined ? String(d.v) : "";
  if (!val) { toast(say("这一格是空的，没有可复制的")); return true; }
  const put = txt => {
    // 先走 execCommand：一次真实按键就是用户手势，不弹权限框，Chromium / Edge 都照办。
    // 拿不到才退回 async clipboard API（有的环境会弹「允许写剪贴板」）。
    const byExec = () => {
      const ta = document.createElement("textarea");
      ta.value = txt;
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.select();
      let ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      ta.remove();
      return ok;
    };
    if (byExec()) return Promise.resolve();
    if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(txt);
    return Promise.reject(new Error("no clipboard"));
  };
  put(val).then(
    () => toast(sayf("已复制 {ref}：{val}", { ref, val })),
    () => toast(say("复制失败：浏览器没让写剪贴板")));
  return true;
}

function undo() {
  const item = state.undo.pop();
  if (!item) { toast("没有可撤销的操作"); return; }
  state.redo.push(item);
  applyValue(item.ref, item.before);
  selectCellZMLM88(item.ref);
  toast("已撤销");
}

function redo() {
  const item = state.redo.pop();
  if (!item) { toast("没有可重做的操作"); return; }
  state.undo.push(item);
  applyValue(item.ref, item.after);
  selectCellZMLM88(item.ref);
  toast("已重做");
}

function distribute(ref, text) {
  const p = parseRefZMLM88(ref);
  const rows = text.replace(/\r\n?/g, "\n").split("\n");
  if (rows.length && rows[rows.length - 1] === "") rows.pop();
  let count = 0;
  rows.forEach((line, i) => {
    line.split("\t").forEach((raw, j) => {
      const target = cellAt(p.r + i, p.c + j);
      if (!target) return;
      setValueZMLM88(target, raw === "" ? null : raw);
      count += 1;
    });
  });
  toast("已粘贴 " + count + " 个单元格");
}

/* ------------------------------------------------------------ 保存 */

function scheduleSaveZMLM88() {
  setChipZMLM88("未保存", "warn");
  clearTimeout(state.saveTimer);
  state.saveTimer = setTimeout(saveNowZMLM88, 1500);
}

async function saveNowZMLM88() {
  clearTimeout(state.saveTimer);
  if (state.saving) return;
  if (!state.dirty.size) { setChipZMLM88("已保存", "ok"); return; }
  state.saving = true;
  setChipZMLM88("保存中…", "busy");
  const refs = Array.from(state.dirty);
  const updates = refs.map(ref => {
    const d = state.cells[ref] || {};
    return { ref, value: d.v === undefined ? null : d.v };
  });
  try {
    const r = await api("/api/save", "POST", { updates, editor: editorName() });
    state.rev = r.revision;
    state.meta = { updated_at: r.saved_at, updated_by: editorName() };
    refs.forEach(ref => state.dirty.delete(ref));
    refs.forEach(paintCell);
    updateSub();
    hideBanner();
    setChipZMLM88("已保存 " + String(r.saved_at).slice(11), "ok");
    if (r.renamed && r.renamed.length) await afterHexRenameZMLM88(r.renamed);
    // 品类改名了：后端把登记表里那条也搬了名字，前端的就绪缓存作废重取
    if (r.tools_renamed && r.tools_renamed.length) {
      toolsStatusZMLM88 = null;
      r.tools_renamed.forEach(x => toast(sayf("品类改名「{from}」→「{to}」，烧录程序登记也跟着改了", x), 5000));
    }
    if (!state.dirty.size) await loadStateZMLM88({ silent: true });   // 重画表格（合并格、行号可能变了）
    if (state.dirty.size) scheduleSaveZMLM88();
  } catch (err) {
    setChipZMLM88("保存失败", "err");
    // 外层和 err.message 分开翻：整串丢给翻译器时只有「保存失败：」这一截能命中，
    // 里面那句中/英文会残留在横幅上
    showBannerZMLM88(say("保存失败：") + say(err.message) + " " +
      say("修改仍保留在页面上，可点右上角「保存」重试。"), "err");
  } finally {
    state.saving = false;
  }
}

/* ------------------------------------------------------------ 轮询他人修改 */

async function poll() {
  if (document.hidden) return;
  try {
    const v = await api("/api/version");
    if (v.revision === state.rev) return;
    if (state.dirty.size) {
      showBannerZMLM88(
        "已有新版本（" + (v.updated_by || "其他人") + " 于 " + (v.updated_at || "") +
        "），你还有未保存的修改。<button id=\"bReload\">重载最新</button>",
        "warn"
      );
      const btn = $("#bReload");
      if (btn) {
        btn.onclick = () => {
          if (confirm(say("丢弃本地未保存的修改并从文件重载？"))) loadStateZMLM88();
        };
      }
    } else {
      await loadStateZMLM88({ silent: true });
      toast("已同步其他人的修改");
    }
  } catch (e) {
    /* 网络抖动忽略 */
  }
}

/* ------------------------------------------------------------ 行操作与备份 */

/* ------------------------------------------------------------ 注入到编程器 */

const STATUS_CN = {
  pending: "准备中…",
  running: "正在操作烧录软件…",
  ok: "已完成",
  failed: "失败",
  canceled: "已取消",
};

function cellValueZMLM88(r, c) {
  if (!c) return "";
  const ref = cellAt(r, c);
  if (!ref) return "";
  const d = state.cells[ref];
  return d && d.v !== null && d.v !== undefined ? String(d.v) : "";
}

function flashCols() {
  if (state.flash.cols) return state.flash.cols;
  const b = state.bounds || { min_row: 1, max_row: 1, min_col: 1, max_col: 1 };
  const map = { version: 0, mcu: 0, note: 0, channel: 0, project: 0, headerRow: 0 };
  const norm = s => String(s || "").replace(/\s+/g, "").trim(); // 表头里可能有空格（如「镜 像的注释」）
  // 认出一个表头就记下它所在的行：好几段表的表头行不一样，取最上面那一行当「表头行」
  const hit = (r, key, c) => {
    if (map[key]) return;
    map[key] = c;
    if (!map.headerRow || r < map.headerRow) map.headerRow = r;
  };
  for (let r = b.min_row; r <= b.max_row; r++) {
    for (let c = b.min_col; c <= b.max_col; c++) {
      const v = norm(cellValueZMLM88(r, c));
      if (!v) continue;
      if (/^(版本号|镜像号|镜像编号|程序号)$/.test(v)) hit(r, "version", c);
      else if (/^(芯片|mcu|芯片型号)$/i.test(v)) hit(r, "mcu", c);
      else if (/(版本说明|镜像的?注释|注释|说明)$/.test(v)) hit(r, "note", c);
      else if (/^(烧入渠道|烧录渠道|烧入通道|烧录通道|通道)$/.test(v)) hit(r, "channel", c);
      else if (/^(所属项目|所属项目名称|项目|项目名称|project)$/i.test(v)) hit(r, "project", c);
      else if (/^(时间|日期|更新时间)$/.test(v) && !map.headerRow) map.headerRow = r;
    }
  }
  if (!map.version) map.version = 3;
  if (!map.mcu) map.mcu = 4;
  if (!map.note) map.note = 5;
  state.flash.cols = map;
  return map;
}

/* ---------- 「注入 / 附件」什么时候出现：镜像号 + 芯片 + 镜像的注释三样都填了 ---------- */

function rowReadyZMLM88(r) {
  const cols = flashCols();
  const verTxt = String(cellValueZMLM88(r, cols.version) || "").replace(/\s+/g, "").trim();
  if (!/^\d{1,4}$/.test(verTxt)) return false;                 // 表头行、空白行、非数字
  if (state.covered.has(r + "," + cols.version)) return false;  // 镜像号那格被合并覆盖 → 不是数据行
  const chipTxt = String(cellValueZMLM88(r, cols.mcu) || "").replace(/\s+/g, "").trim();
  if (!chipTxt || /^(芯片|mcu|芯片型号)$/i.test(chipTxt)) return false;
  const noteTxt = String(cellValueZMLM88(r, cols.note) || "").replace(/\s+/g, "").trim();
  if (!noteTxt || /^(镜像的?注释|版本说明|注释|说明)$/.test(noteTxt)) return false;
  return true;
}

function flashRowInfo(row) {
  const cols = flashCols();
  const g = groupOfRowZMLM88(row);
  const colsOfGroup = (g && g.columns) || [];
  // 这一段有自己的一套列时，注释只从本段的「注释」列取（没有就是空），别拿全局猜出来的列串位
  const note = colsOfGroup.length
    ? (colsOfGroup.some(c => c.key === "note") ? groupColValue(row, "note") : "")
    : cellValueZMLM88(row, cols.note);
  return {
    group: g ? g.name : "",
    product: cols.version > 1 ? cellValueZMLM88(row, cols.version - 1) : "",
    version: cellValueZMLM88(row, cols.version),
    mcu: colsOfGroup.some(c => c.key === "mcu") ? groupColValue(row, "mcu") : cellValueZMLM88(row, cols.mcu),
    note,
    channel: cols.channel ? cellValueZMLM88(row, cols.channel).trim().toUpperCase() : "",
  };
}

function renderFlashStatusZMLM88(job) {
  const box = $("#flashStatus");
  if (!box) return;
  if (!job) {
    box.textContent = "还没有任务";
    return;
  }
  const lines = [
    "任务 " + job.id,
    "状态 " + (STATUS_CN[job.status] || job.status) +
      (job.started_at ? "　开始 " + job.started_at : "") +
      (job.finished_at ? "　结束 " + job.finished_at : "") +
      (job.elapsed ? "　耗时 " + job.elapsed + "s" : ""),
    "芯片 " + (job.mcu || "—") +
      (job.image_no === null || job.image_no === undefined ? "" : "　镜像号 " + job.image_no) +
      "　" + job.channel + " 通道" +
      "　注释 " + (job.note || "（空）"),
  ];
  if (job.message) lines.push("说明 " + job.message);
  box.textContent = lines.join("\n");
}

function stopFlashPoll() {
  if (state.flash.timer) clearTimeout(state.flash.timer);
  state.flash.timer = null;
}

/* ---------- 「hex下载」列：从本机 data\\firmware 目录取这一行的附件 ---------- */

/* 与后端 _hex_name_for 同样的清洗规则：非法字符换 _、合并空白、去掉首尾点空格、截 100 字 */
function noteToStem(note) {
  let s = String(note || "")
    .replace(/[\\/:*?"<>|]/g, "_")
    .replace(/[\x00-\x1f]/g, " ")
    .replace(/\s+/g, " ")
    .replace(/^[. ]+|[. ]+$/g, "");
  if (!s) return "";
  if (s.length > 100) s = s.slice(0, 100).replace(/[. ]+$/, "");
  return s;
}

/* 表里「编译烧录文件」常写成 xxx.hex，先去掉扩展名再对齐 data\\firmware 目录里的同名文件 */
function fileStem(text) {
  const s = noteToStem(text);
  return s.replace(/\.(hex|hex16|bin|mot|s19|srec|elf|img|xwcfg|cfg|zip|7z|rar|fwpkg|hbin|hnv|txt|pdf)$/i, "");
}

/* 与后端 _hex_parts 一致：附件名是「芯片_编译烧录文件_20261208-073045 + 原后缀」，
   这里只拼「芯片_文件_」这一截当前缀比对（时间戳不参与，同一行重传会换时间）。 */
function attachStemPrefixZMLM88(chip, note) {
  const filePart = noteToStem(note);
  const chipPart = noteToStem(chip).slice(0, 24).replace(/[. ]+$/, "");
  const stem = filePart.replace(/\.(hex|hex16|bin|mot|s19|srec|elf|img|xwcfg|cfg|zip|7z|rar|fwpkg|hbin|hnv)$/i, "");
  if (chipPart && stem) return chipPart + "_" + stem + "_";
  if (chipPart) return chipPart + "_";
  return "";
}

/* 这一行的芯片 / 时间（分组表里取本段那两列，老表退回任务信息） */
function rowChipZMLM88(r) {
  return groupColValue(r, "mcu") || String(flashRowInfo(r).mcu || "");
}
function rowTimeZMLM88(r) {
  return groupColValue(r, "time") || String(flashRowInfo(r).time || "");
}

async function refreshHexListZMLM88() {
  try {
    const d = await api("/api/flash/hex");
    state.flash.hexList = d.items || [];
  } catch (err) {
    state.flash.hexList = [];
  }
  paintHexButtons();
  return state.flash.hexList;
}

/* 芯片 / 「编译烧录文件」改了以后，后端把附件跟着改名了：
   本机记的「这一行传过哪个文件」也换成新名字，再提示一句，免得看着像附件丢了 */
async function afterHexRenameZMLM88(list) {
  list.forEach(it => {
    try {
      const k = "zmlm88.hex.row." + it.row;
      if (localStorage.getItem(k) === it.from) localStorage.setItem(k, it.to);
    } catch (e) { /* 忽略 */ }
    if (state.flash.rowHex && state.flash.rowHex[it.row] === "hex/" + it.from) {
      state.flash.rowHex[it.row] = "hex/" + it.to;
    }
  });
  await refreshHexListZMLM88();
  flashBarShow("附件已跟着改名",
    list.map(it => "第 " + it.row + " 行　" + it.from + " → " + it.to).join("\n") +
    "\n\n「注入到编程器」和「附件下载」都按新名字找，不用重新上传。", "ok");
}

function hexForRowZMLM88(row) {
  const list = state.flash.hexList || [];
  const stemOf = it => String(it.name || "").replace(/\.[^.]+$/, "");
  // 1) 新名字：芯片_编译烧录文件_时间.ext，按前缀认（时间戳不比，重传过几次也能认到最新的）
  const prefix = attachStemPrefixZMLM88(rowChipZMLM88(row), rowFileHintZMLM88(row));
  if (prefix) {
    const p = prefix.toLowerCase();
    const hits = list.filter(it => stemOf(it).toLowerCase().startsWith(p));
    if (hits.length) {
      hits.sort((a, b) => String(b.mtime || "").localeCompare(String(a.mtime || "")));
      return hits[0];
    }
  }
  // 2) 老名字：只按「编译烧录文件 / 镜像的注释」那格起的名字
  const stem = fileStem(rowFileHintZMLM88(row));
  if (!stem) return null;
  const old = list.find(it => stemOf(it) === stem);
  if (old) return old;
  // 3) 芯片格被清空 / 名字中途改过：只认「_文件_时间戳」这一截
  const esc = stem.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const re = new RegExp("_" + esc + "_\\d{8}-\\d{6}$", "i");
  const hits3 = list.filter(it => re.test(stemOf(it)));
  if (!hits3.length) return null;
  hits3.sort((a, b) => String(b.mtime || "").localeCompare(String(a.mtime || "")));
  return hits3[0];
}

function paintHexButtons() {
  $$('button.dlbtn[data-hex-row]').forEach(btn => {
    const hit = hexForRowZMLM88(Number(btn.dataset.hexRow));
    btn.classList.toggle("done", !!hit);
    btn.title = hit
      ? "下载 " + hit.name + "（" + Math.max(1, Math.round(hit.size / 1024)) + " KB，" + hit.mtime + "）"
      : "这一行在 data\\firmware 目录里还没有文件（先点「附件」列的 ＋ 上传）";
  });
}

async function downloadHexForRow(row) {
  const hint = rowFileHintZMLM88(row);
  const prefix = attachStemPrefixZMLM88(rowChipZMLM88(row), hint);
  if (!hint && !prefix) { toast("第 " + row + " 行还没填「编译烧录文件 / 镜像的注释」，不知道该下哪个文件"); return; }
  try {
    // 取全量清单再在本地比对：后端老版本不支持过滤，也绝不会错下别人的文件
    const d = await api("/api/flash/hex");
    const items = d.items || [];
    state.flash.hexList = items;
    const hit = hexForRowZMLM88(row);
    if (!hit) { toast("data\\firmware 目录里没有这一行的附件（第 " + row + " 行还没上传过）"); paintHexButtons(); return; }
    const a = document.createElement("a");
    a.href = "/api/flash/file?path=" + encodeURIComponent(hit.path);
    a.download = hit.name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    toast("正在下载 " + hit.name + "（" + Math.max(1, Math.round(hit.size / 1024)) + " KB）");
  } catch (err) {
    toast("下载失败：" + err.message);
  }
}

/* 这一行上传过的附件：先按「芯片 + 烧录文件」的名字对 data\\firmware 目录，对不上再刷新一次清单，
   最后才用「刚点 ＋ 传上来的那个」——芯片 / 文件名改过之后目录里的名字会跟着变，所以要肯重查 */
async function findRowHexZMLM88(row) {
  let hit = hexForRowZMLM88(row);
  if (!hit) {
    await refreshHexListZMLM88();
    hit = hexForRowZMLM88(row);
  }
  if (hit) return hit.path;
  let rec = "";
  try { rec = localStorage.getItem("zmlm88.hex.row." + row) || ""; } catch (e) { rec = ""; }
  if (rec) {
    const hit2 = (state.flash.hexList || []).find(it => it.name === rec);
    if (hit2) return hit2.path;
  }
  return "";
}

/* 上传完把文件名回填到这一行的「烧录文件」（这一段没这列就写「注释」），返回写到的格子名 */
function fillFileCell(row, name) {
  const g = groupOfRowZMLM88(row);
  const cols = (g && g.columns) || [];
  const col = cols.find(c => c.key === "file") || cols.find(c => c.key === "note");
  if (!col) return "";
  const ref = String(col.letter) + row;
  const cur = cellValueZMLM88(row, col.c);
  if (String(cur || "").trim()) return "";      // 已经写了名字就不动它
  setValueZMLM88(ref, name);                          // 会顺手把「时间」刷成当前时刻（到秒）
  return ref;
}

/* ---------- 「附件」列：上传文件，直接落进本机的 data\\firmware 目录 ---------- */

function uploadHexForRow(row) {
  if (!row) return;
  state.flash.hexRow = row;
  const picker = $("#hexFile");          // 注意：这是 index.html 里 <input id="hexFile"> 的真实 id
  if (!picker) { toast("页面里没有上传控件，请硬刷新 Ctrl+Shift+R"); return; }
  picker.value = "";
  picker.click();
}

async function sendHexToStation(file) {
  const row = state.flash.hexRow;
  if (!row || !file) return;
  const hint = rowFileHintZMLM88(row);              // 「编译烧录文件 / 镜像的注释」里写的名字
  const chip = rowChipZMLM88(row);                  // 附件名 = 芯片 + 这张表填的文件名 + 时间
  const when = rowTimeZMLM88(row);
  flashBarShow("正在上传附件…",
    "第 " + row + " 行　" + file.name + "（" + Math.max(1, Math.round(file.size / 1024)) + " KB）", "");
  try {
    const q = "/api/flash/hex?name=" + encodeURIComponent(file.name) +
      (hint ? "&note=" + encodeURIComponent(hint) : "") +
      (chip ? "&chip=" + encodeURIComponent(chip) : "") +
      (when ? "&time=" + encodeURIComponent(when) : "");
    const r = await fetch(q, { method: "POST", body: file });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || ("HTTP " + r.status));

    const landed = String(d.path || "");          // 形如 hex/温控器-20261201.hex
    const landedName = d.name || landed.split("/").pop();
    try { localStorage.setItem("zmlm88.hex.row." + row, landedName); } catch (e) { /* 忽略 */ }
    state.flash.rowHex = state.flash.rowHex || {};
    state.flash.rowHex[row] = landed;
    const btn = document.querySelector('button.attachbtn[data-hex-row="' + row + '"]');
    if (btn) { btn.textContent = "✓"; btn.classList.add("done"); btn.title = "上次上传：" + landedName; }
    const fb = $("#flashFile");
    if (fb && $("#flashModal") && !$("#flashModal").hidden) fb.textContent = landedName;

    // 这一行的「烧录文件」还空着就把上传时的原始文件名写进去（不是改名后的长名字，
    // 否则下次按「芯片_文件_时间」找附件会越拼越长）。填完会自动存盘，并触发「时间」刷新。
    const wroteCell = !rowFileHintZMLM88(row) ? fillFileCell(row, file.name) : "";
    refreshHexListZMLM88();                             // 「附件下载」列亮起来
    flashBarShow("附件已放到 data\\firmware 目录",
      "第 " + row + " 行　" + landedName +
      (wroteCell ? "\n已把文件名写进「烧录文件」那一格（" + wroteCell + "）" : "") +
      "\n点「注入到编程器」时会把它载入烧录文件。", "ok");
  } catch (err) {
    flashBarShow("上传失败", String((err && err.message) || err || ""), "err");
  }
}

function flashBarShow(title, msg, kind) {
  const bar = $("#flashBar");
  if (!bar) return;
  bar.hidden = false;
  bar.className = "flash-bar" + (kind ? " " + kind : "");
  $("#flashBarTitle").textContent = title || "烧录软件";
  $("#flashBarMsg").textContent = msg || "";
  syncBarButtons();
}

/* 「强制结束」只在这条任务还活着（pending/running）时出现 */
function syncBarButtons() {
  const btn = $("#flashBarKill");
  if (!btn) return;
  const job = state.flash.job;
  const alive = !!job && ["pending", "running"].includes(job.status);
  btn.hidden = !alive;
  if (alive) btn.title = "把卡住的 " + job.id + "（" + job.status + "）标成失败，好接下一单";
}

async function killFlashJob() {
  const job = state.flash.job;
  if (!job || !job.id) { toast("没有正在进行的任务"); return; }
  if (!confirm(sayf("把任务 {id}（{status}）强制结束？\n\n" +
                    "结束之后就能接新任务；如果烧录软件那边其实还在动，要自己看住。",
                    { id: job.id, status: job.status }))) return;
  try {
    const d = await api("/api/flash/jobs/" + encodeURIComponent(job.id) + "/cancel", "POST", {});
    state.flash.job = d.job || Object.assign({}, job, { status: "canceled" });
    stopFlashPoll();
    flashBarShow("任务已强制结束",
      job.id + "\n现在可以重新点一次「注入到编程器」或重传附件。", "ok");
  } catch (err) {
    flashBarShow("强制结束失败", String(err.message || err), "err");
  }
}

function flashBarHide() {
  const bar = $("#flashBar");
  if (bar) bar.hidden = true;
}

async function wakeFlasherZMLM88() {
  if (state.edit) commitEditZMLM88();
  // 上一条还没跑完就别再提交：一是不让工具窗口开两份，二是后端也会回 409
  const cur = state.flash.job;
  if (cur && (cur.status === "pending" || cur.status === "running")) {
    toast("上一条任务（" + cur.id + "）还在开工具，等它结束（几秒）再点");
    return;
  }
  if (state.dirty.size) await saveNowZMLM88();
  // 认「注入」那一列点亮的圆点；没点圆点就退回行号选中的那一行
  const picked = document.querySelector('#groups input.pickradio:checked');
  const row = picked ? Number(picked.value) : (state.selRow || 0);
  if (!row) { toast("请先点「注入」那一列的圆点，选中要注入的那一行"); return; }

  const info = flashRowInfo(row);
  const grp = groupOfRowZMLM88(row);

  // 先看这个品类的烧录程序配没配：没配就把配置页弹出来并停下，行里空不空都先不追究
  //（品类名来自这一段的分组，跟芯片填没填无关；后端也会拦，这里先一步说清）
  const vendorName = (grp && grp.name) || info.group || "";
  if (!(await ensureToolZMLM88(vendorName))) return;

  if (!info.mcu) {
    // 整行都空着（新加品类时最常见）跟「填了别的、只漏了芯片」不是一回事，话分开说。
    // 只看本段自己的列，别用全局猜出来的列 —— 那会把品类名之类的格子也算进来。
    const ownCols = (groupOfRowZMLM88(row) || {}).columns || [];
    const anyVal = ownCols.some(c => {
      const d = state.cells[c.letter + row];
      return d && d.v !== null && d.v !== undefined && String(d.v).trim() !== "";
    });
    toast(anyVal
      ? sayf("第 {row} 行没读到芯片型号，检查「芯片」那一列", { row })
      : sayf("第 {row} 行还是空的：先填「芯片」，再点「附件」列的 ＋ 传烧录文件", { row }));
    return;
  }

  // 这一段表里有没有「镜像号」这列：有就必须是数字（编程器要按号定位槽位）；
  // 没有（乐鑫段只有 芯片/烧录文件/时间）就不带镜像号，工具那边也不需要。
  const hasImageCol = !!(grp && (grp.columns || []).some(c => c.key === "image_no"));
  let imageNo = null;
  if (hasImageCol) {
    imageNo = Number(String(info.version || "").trim());
    if (!Number.isFinite(imageNo) || imageNo < 0 || imageNo > 9999) {
      toast("第 " + row + " 行的镜像号不是数字（现在是「" + (info.version || "空") + "」），没法定位槽位");
      return;
    }
  }

  state.flash.row = row;
  const rowHex = await findRowHexZMLM88(row);
  state.flash.rowHex = state.flash.rowHex || {};
  if (rowHex) state.flash.rowHex[row] = rowHex;
  const isEsp = /乐鑫/i.test(info.group || "") || /^ESP/i.test(String(info.mcu || ""));
  const isHs = /海思/i.test(info.group || "");
  const toolSt = await toolStatusOfZMLM88(vendorName);
  const isJlink = !!(toolSt && toolSt.driver === "jlink");
  if ((isEsp || isHs || isJlink) && !rowHex) {
    flashBarShow("这一行还没有烧录文件",
      "第 " + row + " 行　芯片 " + info.mcu + "\n" +
      "先点「附件」列的 ＋ 把烧录文件传上来（会按「芯片 + 烧录文件 + 时间」改名），再点「注入到编程器」。",
      "err");
    return;
  }
  const ctx = { row, info, grp, vendorName, isEsp, isHs, isJlink, imageNo, rowHex };
  // J-Link 是命令行，点下去就是真烧，跟另外三条「只填参数等人点开始」的通道不是一回事：
  // 先把参数页当确认页弹出来（写着这一行、这个固件、会执行什么），人点「保存并注入」才真写。
  // 注意 ctx 要整个带过去：确认页点保存后要拿同一份上下文接着发起任务（只传 row/chip 会缺 info）。
  if (isJlink) {
    await openJlink(vendorName,
      Object.assign({}, ctx, { chip: info.mcu, file: (rowHex || "").replace(/^hex\//, "") }));
    return;
  }
  await startInjectZMLM88(ctx);
}

/* 真正发起注入：J-Link 走 mode=inject（后端直接擦写），其余三条只填参数（mode=prepare）。 */
async function startInjectZMLM88(ctx) {
  if (!ctx || !ctx.info) {                 // 上下文丢了就别硬往下走，报清楚比抛 TypeError 好
    toast(say("注入上下文丢了，请重新点一次「注入到编程器」"), 6000);
    return;
  }
  const { row, info, isEsp, isHs, isJlink, imageNo, rowHex } = ctx;
  flashBarShow("正在唤出烧录软件…",
    "第 " + row + " 行　芯片 " + info.mcu + "　" + (imageNo === null ? "" : "镜像号 " + imageNo + "　") +
    (info.channel || "A") + " 通道\n" +
    (info.note ? "注释 " + info.note + "\n" : "") +     // 注释空着就不摆这一行
    (rowHex ? (isEsp ? "烧录文件 " : (isHs ? "烧录文件 " : "烧录文件 ")) + rowHex.replace(/^hex\//, "") + "（会一起带进去）\n"
            : "烧录文件 未上传附件\n") +
    (isEsp ? "（会打开乐鑫烧录工具：按这一行的芯片选好，把烧录文件填进第一个下载行并勾上，不点 START）"
           : isHs ? "（会打开华为海思 BurnTool：按这一行的芯片选好，把烧录文件加进文件列表，不点 Start burn）"
                  : isJlink ? "（J-Link 命令行：会真的擦写、复位并运行，不是只填参数）"
                            : "（这一步只打开软件填配置，不写编程器）"), "");
  try {
    const payload = {
      mode: isJlink ? "inject" : "prepare",
      editor: editorName(),
      lang: (typeof window.zmlm88GetLang === "function" && window.zmlm88GetLang() === "en") ? "en" : "zh",
      row,
      ref: state.sel || "",
      product: info.product,
      version: info.version,
      mcu: info.mcu,
      group: info.group,
      note: info.note,
      channel: /^[AB]$/.test(info.channel) ? info.channel : "A",
    };
    if (imageNo !== null) payload.image_no = imageNo;
    if (rowHex) payload.file = rowHex;
    const r = await api("/api/flash/jobs", "POST", payload);
    state.flash.job = r.job;
    pollWakeJobZMLM88(r.job.id, Date.now() + 240000);
  } catch (err) {
    const msg = String((err && err.message) || err || "");
    const hit = msg.match(/(J\d{8}-\d{6}-[0-9a-f]{4})/i);
    if (hit) {
      state.flash.job = { id: hit[1], status: /running/.test(msg) ? "running" : "pending" };
    }
    flashBarShow("唤出失败",
      msg + (hit ? "\n\n这条任务还挂着。点下面的「强制结束」清掉它，再点一次「注入到编程器」。" : ""),
      "err");
  }
}

function renderWakeJobZMLM88(job) {
  if (!job) return;
  const isEsp = /乐鑫/i.test(job.group || "") || /^ESP/i.test(String(job.mcu || ""));
  const isHs = /海思/i.test(job.group || "");
  const file = job.file ? String(job.file).replace(/^hex\//, "") : "";
  const ok = job.status === "ok";
  const head = "任务 " + job.id + "　" + (STATUS_CN[job.status] || job.status);

  const lines = isEsp
    ? [
        "第 " + job.row + " 行　芯片 " + (job.mcu || "（空）"),
        ok
          ? (file ? "烧录文件 " + file + "：已填进第一个下载行，地址 0x0，已勾上"
                  : "这一行还没有烧录文件（先在「附件」列传一个）")
          : (file ? "烧录文件 " + file : ""),
        ok ? "到工具里点 START 开始烧。工具标题固定写 ESP8266，属正常" : "",
        ok ? "" : (job.message || ""),
      ]
    : isHs
      ? [
          "第 " + job.row + " 行　芯片 " + (job.mcu || "（空着，沿用工具上次的）"),
          ok
            ? (file ? "烧录文件 " + file + "：已加进文件列表，勾选也打上了" : "这一行还没有烧录文件（先在「附件」列传一个）")
            : (file ? "烧录文件 " + file : ""),
          ok ? "到工具里点 Start burn 开始烧（无线芯片那版是 Connect / Multiple burn）" : "",
          ok ? "" : (job.message || ""),
        ]
      : [
        "第 " + job.row + " 行　芯片 " + (job.mcu || "—") +
          (job.image_no === null || job.image_no === undefined ? "" : "　镜像号 " + job.image_no) +
          "　" + job.channel + " 通道",
        job.note ? "注释 " + job.note : "",       // 注释空着就不摆这一行
        file ? "烧录文件 " + file : "",
        ok ? "" : (job.message || ""),
      ];

  const body = lines.filter(Boolean).join("\n");
  const kind = ok ? "ok" : (job.status === "failed" || job.status === "canceled" ? "err" : "");
  const title = ok
    ? (isEsp ? "已就绪：乐鑫工具已打开，文件也填好了"
             : isHs ? "已就绪：海思工具已打开，文件也加进列表了"
                    : "已就绪：软件已打开，配置也填好了")
    : head;
  flashBarShow(title, body, kind);
}

async function pollWakeJobZMLM88(jobId, deadline) {
  stopFlashPoll();
  try {
    const d = await api("/api/flash/jobs?job_id=" + encodeURIComponent(jobId));
    const job = (d.items || [])[0];
    if (job) {
      state.flash.job = job;
      renderWakeJobZMLM88(job);
      if (job.status === "ok") {
        const esp = /乐鑫/i.test(job.group || "") || /^ESP/i.test(String(job.mcu || ""));
        const hs = /海思/i.test(job.group || "");
        toast(esp ? "乐鑫工具已打开，" + job.mcu + " 的烧录文件也填进第一行了"
                  : hs ? "海思工具已打开，文件也加进列表了（" + job.mcu + "）"
                       : "已在烧录软件里打开并填好：" + job.mcu + " / 镜像号 " + job.image_no);
        return;
      }
      if (job.status === "failed") { toast("唤出失败，看右下角的说明"); return; }
      if (job.status === "canceled") return;
    }
    if (Date.now() > deadline) {
      flashBarShow("还在等烧录软件", "任务没在 4 分钟内结束，去烧录软件窗口看一眼是不是卡在弹窗上了。", "err");
      return;
    }
    state.flash.timer = setTimeout(() => pollWakeJobZMLM88(jobId, deadline), 2000);
  } catch (err) {
    state.flash.timer = setTimeout(() => pollWakeJobZMLM88(jobId, deadline), 5000);
  }
}

/* 任务详情：只读窗口（网页不再提交注入，注入在烧录软件里点） */
function openFlash() {
  const job = state.flash.job;
  const row = state.selRow || state.flash.row || (job && job.row) || 0;
  if (row) {
    state.flash.row = row;
    const info = flashRowInfo(row);
    $("#flashProduct").textContent = info.product || "—";
    $("#flashVersion").textContent = job && job.row === row ? job.image_no : (info.version || "—");
    $("#flashMcu").textContent = info.mcu || "—";
    $("#flashNote").textContent = info.note || "—";
    const hexFileZMLM88 = (job && job.row === row && job.file)
      || (state.flash.rowHex && state.flash.rowHex[row])
      || "";
    const fb = $("#flashFile");
    if (fb) fb.textContent = hexFileZMLM88
      ? String(hexFileZMLM88).replace(/^hex\//, "")
      : "未上传（点这一行的 ＋ 上传）";
  }
  renderFlashStatusZMLM88(job);
  $("#flashModal").hidden = false;
}

async function openHistory() {
  $("#modal").hidden = false;
  const box = $("#historyList");
  box.textContent = "加载中…";
  try {
    const d = await api("/api/backups");
    if (!d.items || !d.items.length) {
      box.innerHTML = '<div class="history-item"><div class="meta">暂无备份。每次保存前系统会自动生成一份。</div></div>';
      return;
    }
    box.innerHTML = d.items.map(it =>
      '<div class="history-item"><div>' +
      "<div>" + escapeHtmlZMLM88(it.name) + "</div>" +
      '<div class="meta">' + it.time + " · " + Math.round(it.size / 1024) + " KB</div></div>" +
      '<button data-restore="' + escapeHtmlZMLM88(it.name) + '">恢复到此版本</button></div>'
    ).join("");
  } catch (err) {
    box.textContent = "读取失败：" + err.message;
  }
}

/* ------------------------------------------------------------ 烧录程序登记 */

/* 表里的品类对应哪个本地 exe。库在前端看来只是一张清单：data\tools.db 里存路径 + sha256，
   注入时后端按「本表登记 → 环境变量 → sdk\ 默认路径」去找工具。
   注意：登记的是「会被启动的本地程序」，只在本机用，别把 9494 端到口开到外网。 */
const DRIVER_CN = { esp: "乐鑫 esp", hs: "海思 hs", stm32: "STM32",
                    jlink: "J-Link（命令行）", generic: "通用 generic" };

/* 每个品类的烧录程序就绪状态（后端 /api/tools/status 给），本页缓存一份：
   选行、点注入都要用，没必要每次都问一遍。上传/取消登记后置空重取。 */
let toolsStatusZMLM88 = null;

async function loadToolsStatusZMLM88(force) {
  if (toolsStatusZMLM88 && !force) return toolsStatusZMLM88;
  const map = {};
  try {
    const d = await api("/api/tools/status");
    (d.vendors || []).forEach(v => { map[String(v.vendor || "").toLowerCase()] = v; });
  } catch (err) {
    // 读不到状态就别拦人：注入照旧发，后端那边还会再判一次
  }
  toolsStatusZMLM88 = map;
  return map;
}

async function toolStatusOfZMLM88(vendor) {
  const key = String(vendor || "").trim().toLowerCase();
  if (!key) return { vendor: "", ready: true, registered: false, exists: false, driver: "" };
  let map = await loadToolsStatusZMLM88();
  if (!map[key]) map = await loadToolsStatusZMLM88(true);   // 新加的品类可能还没进缓存
  return map[key] || { vendor: vendor, ready: true, registered: false, exists: false, driver: "" };
}

/* 这个品类没有可用的烧录程序就把配置页弹出来，别让人对着一条 toast 猜该去哪儿。
   每次点都弹（选行、点注入、再点还是弹）；只有配置页本来就开着、停在同一品类上时不重复渲染。
   返回 false 表示没配好。 */
async function ensureToolZMLM88(vendor) {
  const name = String(vendor || "").trim();
  if (!name) return true;
  const st = await toolStatusOfZMLM88(name);
  if (st && st.ready) return true;
  // J-Link：exe 传了但 -Device 还没填，缺的不是文件而是参数，直接把参数页弹出来
  if (st && st.driver === "jlink" && st.exists && !st.configured) {
    const jm = $("#jlinkModal");
    if (jm && !jm.hidden && jlinkVendorZMLM88 === name) return false;
    toast(sayf("「{vendor}」用的是 J-Link 命令行，还差芯片型号（-Device）：填好再点「注入到编程器」。",
               { vendor: name }), 7000);
    await openJlink(name);
    return false;
  }
  const modal = $("#toolsModal");
  const sel = $("#toolVendorSel");
  if (modal && !modal.hidden && sel && sel.value === name) return false;   // 已经开着同一条，别闪
  const why = st && st.registered
    ? sayf("「{vendor}」登记的烧录程序不在了：{path}\n在下面重新传一次，登记好了再点「注入到编程器」。",
           { vendor: name, path: (st && st.path) || "" })
    : sayf("「{vendor}」还没有配置烧录程序：下面是给它登记本地 exe 的地方。\n选它的 exe 传上来（或指到已经在磁盘上的那个），登记完再点「注入到编程器」。",
           { vendor: name });
  toast(why, 7000);
  await openTools(name, why);
  return false;
}

async function openTools(vendor, hint) {
  $("#toolsModal").hidden = false;
  const sel = $("#toolVendorSel");
  if (sel) {
    const names = (state.groups || []).map(g => g.name);
    if (vendor && names.indexOf(vendor) < 0) names.unshift(vendor);
    sel.innerHTML = names.length
      ? names.map(n => '<option value="' + escapeHtmlZMLM88(n) + '">' + escapeHtmlZMLM88(n) + "</option>").join("")
      : '<option value="">（表里还没有品类）</option>';
    if (vendor) sel.value = vendor;
  }
  // 品类定了就把类型预设成它该走的通道（登记过的是登记的那个），前端只是省一次手选
  const dsel = $("#toolDriverSel");
  if (dsel) {
    const st = vendor ? await toolStatusOfZMLM88(vendor) : null;
    dsel.value = (st && DRIVER_CN[st.driver]) ? st.driver : "";
  }
  const box = $("#toolsHint");
  if (box) {
    const text = String(hint || "").trim();
    box.textContent = text;
    box.hidden = !text;
  }
  await renderToolsZMLM88();
}

async function renderToolsZMLM88() {
  const box = $("#toolsList");
  if (!box) return;
  box.textContent = say("加载中…");
  try {
    const d = await api("/api/tools");
    const items = d.tools || [];
    if (!items.length) {
      box.innerHTML = '<div class="history-item"><div class="meta">' +
        escapeHtmlZMLM88(say("还没登记过烧录程序。下面选个品类，把它的 exe 传上来就行。")) + "</div></div>";
      return;
    }
    box.innerHTML = items.map(t => {
      const size = t.size_now ? "　" + Math.round(t.size_now / 1024) + " KB" : "";
      const sha = t.sha256 ? "　sha256 " + escapeHtmlZMLM88(t.sha256.slice(0, 16)) + "…" : "";
      // J-Link 是命令行通道，光有 exe 不够，还得有 -Device 这些参数 —— 给它一个「配置」按钮
      const isJl = t.driver === "jlink";
      const dev = isJl ? "　-Device " + escapeHtmlZMLM88(((t.opts || {}).device) || say("未填"))
                          + "　-If " + escapeHtmlZMLM88(((t.opts || {}).interface) || "SWD")
                          + "　-Speed " + escapeHtmlZMLM88(((t.opts || {}).speed) || "auto") : "";
      const key = escapeHtmlZMLM88(t.vendor) + "|" + escapeHtmlZMLM88(t.driver);
      return '<div class="history-item"><div>' +
        "<div><b>" + escapeHtmlZMLM88(t.vendor) + "</b>　" +
        escapeHtmlZMLM88(say(DRIVER_CN[t.driver] || t.driver)) + "</div>" +
        '<div class="path" data-no-i18n>' + escapeHtmlZMLM88(t.exe_path) + "</div>" +
        '<div class="meta">' + escapeHtmlZMLM88(say(t.exists ? "文件在" : "文件不在了")) + size + sha +
        dev + "　" + escapeHtmlZMLM88(t.updated_at || "") + "</div></div>" +
        (isJl ? '<button class="mini" data-tool-cfg="' + key + '">' +
                escapeHtmlZMLM88(say("配置")) + "</button>" : "") +
        '<button class="mini danger" data-tool-del="' + key + '">' +
        escapeHtmlZMLM88(say("取消登记")) + "</button></div>";
    }).join("");
  } catch (err) {
    box.textContent = say("读取失败：") + err.message;
  }
}

async function uploadToolZMLM88(file) {
  const vendor = ($("#toolVendorSel") || {}).value || "";
  const driver = ($("#toolDriverSel") || {}).value || "";
  if (!vendor) { toast(say("先选一个品类；表里还没有品类就在表尾「新增品类」")); return; }
  if (!confirm(sayf("把「{name}」登记成「{vendor}」的烧录程序？\n\n登记后注入这个品类时会启动它，只填固件路径，点不点开始还是你自己决定。",
                    { name: file.name, vendor }))) return;
  const q = "/api/tools?vendor=" + encodeURIComponent(vendor) +
    (driver ? "&driver=" + encodeURIComponent(driver) : "") +
    "&name=" + encodeURIComponent(file.name) +
    "&editor=" + encodeURIComponent(editorName());
  try {
    const res = await fetch(q, { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file });
    const text = await res.text();
    let data = {};
    try { data = JSON.parse(text); } catch (e) { data = { detail: text.slice(0, 200) }; }
    if (!res.ok) throw new Error(data.detail || ("HTTP " + res.status));
    const drv = String(((data.tool || {}).driver) || "");
    toast(sayf("已登记「{vendor}」的烧录程序", { vendor }));
    toolsStatusZMLM88 = null;                    // 状态变了，缓存作废
    const hint = $("#toolsHint");
    if (hint) { hint.textContent = ""; hint.hidden = true; }
    await renderToolsZMLM88();
    // 传的是 JLink.exe：光有 exe 烧不了，接着把 -Device 这些参数问清楚
    if (drv === "jlink") {
      toast(say("这是 J-Link 命令行通道：接着填芯片型号（-Device）等参数，填好才能注入"), 6000);
      await openJlink(vendor);
    }
  } catch (err) {
    toast(say("上传失败：") + (err.message || err), 6000);
  }
}

/* ------------------------------------------------------------ J-Link 参数

   JLink.exe 是命令行的，注入时由后端拼成一次调用：
       JLink.exe -Device <型号> -If <SWD> -Speed <auto> -AutoConnect 1 -ExitOnError 1 \
                 -CommanderScript <临时脚本>
   -USB / -NoGui 不传：手上这份 J-Link Commander（V6.32g）把它们当未知参数，直接
   "Unknown command line option" 退出，压根走不到连接那一步。
   临时脚本内容固定是  r / h / loadfile "<固件>" / r / g / q，由后端按固件路径现写、跑完就删，
   人不用准备 .jlink 文件。这个弹窗改的就是上面那几个参数，存在 data\tools.db 的 opts 里。 */

let jlinkVendorZMLM88 = "";
/* 从「注入到编程器」进来时不为空：{row, file, ...}。
   这时配置页就是注入前的确认页，Save 变成「保存并注入」，点下去才真的写芯片。 */
let jlinkConfirmZMLM88 = null;

function jlinkOptsFromForm() {
  const val = id => ((($(id) || {}).value) || "").trim();
  const chk = id => !!($(id) || {}).checked;
  return {
    device: val("#jlinkDevice"),
    interface: val("#jlinkIf") || "SWD",
    speed: val("#jlinkSpeed") || "auto",
    autoconnect: chk("#jlinkAutoConnect") ? 1 : 0,
    exitonerror: chk("#jlinkExitOnError") ? 1 : 0,
  };
}

/* 预览：跟前端无关，纯文本拼一遍，让人看清到底会执行什么 */
function renderJlinkPreview() {
  const o = jlinkOptsFromForm();
  const flags = [o.autoconnect ? "-AutoConnect 1" : "",
                 o.exitonerror ? "-ExitOnError 1" : ""].filter(Boolean).join(" ");
  const cmd = "JLink.exe -Device " + (o.device || "?") + " -If " + o.interface +
    " -Speed " + o.speed + (flags ? " " + flags : "") + ' -CommanderScript "<临时脚本>"';
  const box = $("#jlinkPreview");
  if (box) box.textContent = cmd;
}

async function openJlink(vendor, confirmCtx) {
  const name = String(vendor || "").trim();
  jlinkVendorZMLM88 = name;
  jlinkConfirmZMLM88 = confirmCtx || null;
  let data = null;
  try {
    data = await api("/api/tools/options?vendor=" + encodeURIComponent(name));
  } catch (err) {
    toast(say("读不到 J-Link 参数：") + (err.message || err));
    return;
  }
  const o = (data && data.opts) || {};
  const dev = $("#jlinkDevice");
  if (dev) dev.value = o.device || "";
  const ifSel = $("#jlinkIf");
  if (ifSel) {
    const list = (data && data.interfaces) || ["SWD", "JTAG", "FINE", "ICSP", "SPI"];
    ifSel.innerHTML = list.map(i => '<option value="' + i + '">' + i + "</option>").join("");
    ifSel.value = o.interface || "SWD";
  }
  const speed = $("#jlinkSpeed");
  if (speed) speed.value = o.speed || "auto";
  const set = (id, v) => { const el = $(id); if (el) el.checked = !!v; };
  set("#jlinkAutoConnect", o.autoconnect);
  set("#jlinkExitOnError", o.exitonerror);
  const note = $("#jlinkNote");
  if (note) {
    note.textContent = jlinkConfirmZMLM88
      ? sayf("这一下会真的写进芯片：第 {row} 行，芯片 {chip}，固件 {file}。\n参数确认无误就点「保存并注入」；点「取消」什么都不做。",
             { row: jlinkConfirmZMLM88.row || "", chip: jlinkConfirmZMLM88.chip || "（空）",
               file: jlinkConfirmZMLM88.file || "未上传附件" })
      : sayf("给「{vendor}」的 J-Link 注入填参数。芯片型号必填（-Device），不填就不算就绪，注入会先弹回这里。",
             { vendor: name });
  }
  const title = $("#jlinkTitle");
  if (title) title.textContent = jlinkConfirmZMLM88 ? say("J-Link 注入确认") : say("J-Link 配置");
  // 设备库预检：J-Link 认不出型号就选不到 flash 算法，命令行一定烧不进去。
  const devWarn = $("#jlinkDevWarn");
  if (devWarn) {
    const known = data && data.device_supported;
    devWarn.hidden = known !== false;
    devWarn.textContent = known === false
      ? sayf("J-Link 的设备库里没有「{dev}」——命令行烧不了这一片：认不出型号就选不到 flash 算法，"
             + "loadfile 到 flash 必然失败。Keil 里能烧，是因为它用芯片厂 pack 的 FLM 算法，J-Link 只当探针。",
             { dev: o.device || "?" })
      : "";
  }
  const saveBtn = $("#jlinkSave");
  if (saveBtn) saveBtn.textContent = jlinkConfirmZMLM88 ? say("保存并注入") : say("保存");
  const fileLine = $("#jlinkFirmware");
  if (fileLine) {
    fileLine.hidden = !jlinkConfirmZMLM88;
    fileLine.textContent = jlinkConfirmZMLM88
      ? sayf("固件 {file}", { file: jlinkConfirmZMLM88.file || say("未上传附件") })
      : "";
  }
  renderJlinkPreview();
  $("#jlinkModal").hidden = false;
  if (dev) { try { dev.focus(); dev.select(); } catch (e) {} }
  // 型号按设备库的原拼写纠正一次（PY32F030x4 → PY32F030X4）：预览、存库、真下发三者一致
  const devNow = o.device || "";
  if (devNow) {
    loadJlinkChipsZMLM88(devNow).then(listZMLM88 => {
      const hit = (listZMLM88 || []).find(v => String(v).toLowerCase() === devNow.toLowerCase());
      const inp = $("#jlinkDevice");
      if (hit && inp && String(inp.value || "").trim().toLowerCase() === devNow.toLowerCase()) {
        inp.value = hit;
        renderJlinkPreview();
      }
    });
  }
}

async function saveJlink() {
  const o = jlinkOptsFromForm();
  const ctx = jlinkConfirmZMLM88;
  if (!o.device) {
    toast(say("先填芯片型号（-Device），比如 PY32F030x4 —— 不知道型号 J-Link 选不了 flash 算法"), 6000);
    const dev = $("#jlinkDevice");
    if (dev) dev.focus();
    return;
  }
  try {
    await api("/api/tools/options", "POST", { vendor: jlinkVendorZMLM88, opts: o, editor: editorName() });
    jlinkConfirmZMLM88 = null;
    $("#jlinkModal").hidden = true;
    toolsStatusZMLM88 = null;                       // 参数变了，就绪状态跟着变
    toast(sayf("已保存「{vendor}」的 J-Link 参数：-Device {dev}", { vendor: jlinkVendorZMLM88, dev: o.device }));
    await renderToolsZMLM88();
    if (ctx) await startInjectZMLM88(ctx);          // 从注入进来的，保存完就接着真烧
  } catch (err) {
    toast(say("保存失败：") + (err.message || err), 6000);
  }
}



/* ------------------------------------------------------------ 事件绑定 */

/* 串口工具：中文界面开 sdk\scomm\scomm.exe，英文界面开 sdk\hterm088-windows\hterm.exe
   （路径由后端按项目根拼；scomm 不在时后端退回 hterm）
   单击：没开着就开一个，已经开着就把那扇窗叫到前面；双击：再开一个（窗口往右下错开，
   两个能分别关掉）。 */
let serialBusyZMLM88 = false;
let serialTimerZMLM88 = 0;
async function openSerialTool(forceNew) {
  if (serialBusyZMLM88) return;              // 上一请求还没回，别重复点出两个进程
  serialBusyZMLM88 = true;
  const lang = (typeof window.zmlm88GetLang === "function" && window.zmlm88GetLang() === "zh") ? "zh" : "en";
  try {
    const q = "/api/tool/serial?lang=" + lang + (forceNew ? "&new=1" : "");
    const r = await api(q, "POST");
    if (r && r.fallback) {
      toast(say("没找到 scomm.exe，先用 hterm 顶上"));
      return;
    }
    if (r && r.blocked) return;              // 500ms 内连点，只认第一次
    toast(say(r.already ? "串口工具已经开着，切到那个窗口就行" : "已打开串口工具"));
  } catch (err) {
    toast(say("打开串口工具失败") + "：" + ((err && err.message) || err), 6000);
  } finally {
    serialBusyZMLM88 = false;
  }
}

/* 单击等 240ms 看有没有第二下；有第二下就当双击，直接再开一个窗口 */
function onSerialClickZMLM88() {
  if (serialTimerZMLM88) {
    clearTimeout(serialTimerZMLM88);
    serialTimerZMLM88 = 0;
    openSerialTool(true);
    return;
  }
  serialTimerZMLM88 = setTimeout(() => {
    serialTimerZMLM88 = 0;
    openSerialTool(false);
  }, 240);
}

/* 右键「串口工具」：把这种串口工具的窗口全关掉（scomm 有时点 X 只弹框，这是硬关） */
async function onSerialContextZMLM88(ev) {
  ev.preventDefault();
  if (!confirm(say("关掉所有串口工具窗口？"))) return;
  const lang = (typeof window.zmlm88GetLang === "function" && window.zmlm88GetLang() === "zh") ? "zh" : "en";
  try {
    const r = await api("/api/tool/serial/close?lang=" + lang, "POST");
    toast(r && r.closed ? say("已关闭串口工具") + "（" + r.closed + "）" : say("串口工具本来就没开着"));
  } catch (err) {
    toast(say("打开串口工具失败") + "：" + ((err && err.message) || err), 6000);
  }
}

function bind() {
  $("#btnSave").addEventListener("click", () => {
    if (state.edit) commitEditZMLM88();
    saveNowZMLM88();
  });

  $("#btnReload").addEventListener("click", () => {
    if (state.dirty.size && !confirm(say("有未保存的修改，重载会丢弃它们，继续？"))) return;
    loadStateZMLM88().then(() => toast("已重新载入")).catch(err => toast("重载失败：" + err.message));
  });


  $("#btnAddGroup").addEventListener("click", addGroup);
  const btnBatch = $("#btnBatchDel");
  if (btnBatch) btnBatch.addEventListener("click", () => { state.batch ? exitBatch() : enterBatch(); });
  const batchAllBtn = $("#batchAll");
  if (batchAllBtn) batchAllBtn.addEventListener("click", () => batchAll(true));
  const batchNone = $("#batchNone");
  if (batchNone) batchNone.addEventListener("click", () => batchAll(false));
  const batchDo = $("#batchDo");
  if (batchDo) batchDo.addEventListener("click", doBatchDelete);
  const batchQuit = $("#batchQuit");
  if (batchQuit) batchQuit.addEventListener("click", exitBatch);

  const zoomSel = $("#zoomSel");
  if (zoomSel) {
    zoomSel.value = zoomValue();
    zoomSel.addEventListener("change", () => {
      localStorage.setItem("zmlm88.zoom", zoomSel.value);
      applyZoomZMLM88();
    });
  }

  const btnFlash = $("#btnFlash");
  if (btnFlash) btnFlash.addEventListener("click", wakeFlasherZMLM88);
  else console.warn("[zmlm88] 页面里没有 #btnFlash，index.html 可能还是旧缓存；请硬刷新 Ctrl+Shift+R");

  const btnSerial = $("#btnSerial");
  if (btnSerial) btnSerial.addEventListener("click", onSerialClickZMLM88);
  if (btnSerial) btnSerial.addEventListener("contextmenu", onSerialContextZMLM88);

  const barClose = $("#flashBarClose");
  if (barClose) barClose.addEventListener("click", () => { stopFlashPoll(); flashBarHide(); });
  const barRetry = $("#flashBarRetry");
  if (barRetry) barRetry.addEventListener("click", wakeFlasherZMLM88);
  const barDetail = $("#flashBarDetail");
  if (barDetail) barDetail.addEventListener("click", openFlash);
  const barKill = $("#flashBarKill");
  if (barKill) barKill.addEventListener("click", killFlashJob);

  // 「附件」列选完文件就上传，直接落进本机的 data\\firmware 目录
  const hexFileInput = $("#hexFile");
  if (hexFileInput) {
    hexFileInput.addEventListener("change", ev => {
      const f = ev.target.files && ev.target.files[0];
      if (f) sendHexToStation(f);
    });
  }

  const flashClose = $("#flashClose");
  if (flashClose) {
    flashClose.addEventListener("click", () => { stopFlashPoll(); $("#flashModal").hidden = true; });
    $("#flashModal").addEventListener("click", ev => {
      if (ev.target === $("#flashModal")) { stopFlashPoll(); $("#flashModal").hidden = true; }
    });
  }

  $("#btnHistory").addEventListener("click", openHistory);

  // 烧录程序登记（data\tools.db）：列表、上传、取消登记
  const btnTools = $("#btnTools");
  if (btnTools) btnTools.addEventListener("click", () => openTools());
  const toolsClose = $("#toolsClose");
  if (toolsClose) {
    toolsClose.addEventListener("click", () => { $("#toolsModal").hidden = true; });
    $("#toolsModal").addEventListener("click", ev => {
      if (ev.target === $("#toolsModal")) $("#toolsModal").hidden = true;
    });
  }
  const toolExeInput = $("#toolExe");
  if (toolExeInput) {
    toolExeInput.addEventListener("change", ev => {
      const f = ev.target.files && ev.target.files[0];
      ev.target.value = "";                     // 清空，同一个文件能再传一次
      if (f) uploadToolZMLM88(f);
    });
  }
  const toolUploadBtn = $("#toolUpload");
  if (toolUploadBtn) toolUploadBtn.addEventListener("click", () => $("#toolExe").click());

  /* J-Link 参数弹窗：三个关按钮 + 任何一个输入变动都重算那行命令预览 */
  // 关掉弹窗就把「注入确认」这件事作废，别让后面的保存误当成确认
  const closeJlinkZMLM88 = () => { jlinkConfirmZMLM88 = null; $("#jlinkModal").hidden = true; };
  const jlSave = $("#jlinkSave");
  if (jlSave) jlSave.addEventListener("click", saveJlink);
  const jlCancel = $("#jlinkCancel");
  if (jlCancel) jlCancel.addEventListener("click", closeJlinkZMLM88);
  const jlClose = $("#jlinkClose");
  if (jlClose) jlClose.addEventListener("click", closeJlinkZMLM88);
  const jlModal = $("#jlinkModal");
  if (jlModal) {
    jlModal.addEventListener("click", ev => { if (ev.target === jlModal) closeJlinkZMLM88(); });
    jlModal.addEventListener("input", renderJlinkPreview);
    jlModal.addEventListener("change", renderJlinkPreview);
    jlModal.addEventListener("keydown", ev => {
      if (ev.key === "Enter" && ev.target && ev.target.tagName === "INPUT") { ev.preventDefault(); saveJlink(); }
      if (ev.key === "Escape") closeJlinkZMLM88();
    });
  }
  const toolsList = $("#toolsList");
  if (toolsList) {
    toolsList.addEventListener("click", async ev => {
      // jlink 那条记录上的「配置」：打开 J-Link 参数页（-Device / -If / -Speed …）
      const cfgBtn = ev.target.closest("button[data-tool-cfg]");
      if (cfgBtn) {
        const parts = String(cfgBtn.dataset.toolCfg || "").split("|");
        openJlink(parts[0] || "");
        return;
      }
      const btn = ev.target.closest("button[data-tool-del]");
      if (!btn) return;
      const parts = String(btn.dataset.toolDel || "").split("|");
      const vendor = parts[0] || "";
      const driver = parts[1] || "";
      if (!confirm(sayf("取消「{vendor}」的烧录程序登记？\n\n只删登记，exe 文件不动。", { vendor }))) return;
      try {
        await api("/api/tools?vendor=" + encodeURIComponent(vendor) +
                  "&driver=" + encodeURIComponent(driver) +
                  "&editor=" + encodeURIComponent(editorName()), "DELETE");
        toast("已取消登记");
        toolsStatusZMLM88 = null;                // 状态变了，缓存作废
        await renderToolsZMLM88();
      } catch (err) {
        toast(say("取消失败：") + (err.message || err), 6000);
      }
    });
  }

  $("#btnDownload").addEventListener("click", () => {
    window.location.href = "/api/download";
  });

  $("#modalClose").addEventListener("click", () => { $("#modal").hidden = true; });
  $("#modal").addEventListener("click", ev => {
    if (ev.target === $("#modal")) $("#modal").hidden = true;
  });

  $("#historyList").addEventListener("click", async ev => {
    const btn = ev.target.closest("button[data-restore]");
    if (!btn) return;
    const name = btn.dataset.restore;
    if (!confirm(sayf("用备份「{name}」覆盖当前文件？当前内容会先自动备份。", { name }))) return;
    try {
      await api("/api/restore", "POST", { name, editor: editorName() });
      $("#modal").hidden = true;
      await loadStateZMLM88({ silent: true });
      toast("已恢复到 " + name);
    } catch (err) {
      toast("恢复失败：" + err.message);
    }
  });

  $("#who").addEventListener("click", () => {
    closeMore();
    const cur = state.editor || "";
    const v = prompt(say("输入你的名字，保存时会记录修改人"), cur);
    if (v == null) return;
    state.editor = v.trim().slice(0, 20);
    localStorage.setItem("zmlm88.editor", state.editor);
    $("#who").textContent = "编辑者：" + editorName();
  });

  /* 「更多」下拉：把重载 / 备份 / 下载 / 批量删除 / 编辑者收进一个菜单，顶栏不再一排按钮 */
  const btnMore = $("#btnMore");
  const moreList = $("#moreList");
  function closeMore() {
    if (!moreList || moreList.hidden) return;
    moreList.hidden = true;
    if (btnMore) btnMore.setAttribute("aria-expanded", "false");
  }
  function openMore() {
    if (!moreList) return;
    moreList.hidden = false;
    if (btnMore) btnMore.setAttribute("aria-expanded", "true");
  }
  if (btnMore && moreList) {
    btnMore.addEventListener("click", ev => {
      ev.stopPropagation();
      moreList.hidden ? openMore() : closeMore();
    });
    moreList.addEventListener("click", ev => {
      // 点菜单里的任何一项都收起菜单（动作本身照常触发）
      if (ev.target.closest("button")) setTimeout(closeMore, 0);
    });
    document.addEventListener("click", ev => {
      if (!ev.target.closest("#moreMenu")) closeMore();
    });
    document.addEventListener("keydown", ev => {
      if (ev.key === "Escape") closeMore();
    });
  }

  document.addEventListener("click", ev => {
    if (suppressClick) { suppressClick = false; return; }
    // 分组视图：整块「＋ 添加记录」
    const gadd = ev.target.closest("button.gadd");
    if (gadd) {
      ev.preventDefault();
      addGroupRow(gadd.dataset.group);
      return;
    }
    // 分组视图：折叠 / 展开这一品类段（只在前端记，不动 xlsx）
    const ghide = ev.target.closest("button.ghide");
    if (ghide) {
      ev.preventDefault();
      toggleGroup(ghide.dataset.group);
      return;
    }
    // 分组视图：删掉整个品类
    const gdel = ev.target.closest("button.gdel");
    if (gdel) {
      ev.preventDefault();
      deleteWholeGroup(gdel.dataset.group);
      return;
    }
    // 批量删除：勾选框（点方块、点整格、点行号都能勾）
    const bbox = ev.target.closest("input.batchbox");
    if (bbox) {
      toggleBatchRow(Number(bbox.value), bbox.checked);
      return;
    }
    const bcell = ev.target.closest("td.batchcell");
    if (bcell && state.batch) {
      const cb = bcell.querySelector("input.batchbox");
      if (cb) {
        cb.checked = !cb.checked;
        toggleBatchRow(Number(cb.value), cb.checked);
      }
      return;
    }
    // 批量删除模式下，点这一行的任何一格都算勾选（更好点中；芯片下拉框除外）
    if (state.batch && !ev.target.closest("button") && !ev.target.closest(".mcukey")) {
      const rowTr = ev.target.closest("tr[data-r]");
      if (rowTr) {
        const r = Number(rowTr.dataset.r);
        toggleBatchRow(r, !state.batchSel.has(r));
        return;
      }
    }
    // 点品类名 = 选中这一段（再点取消）
    const glabel = ev.target.closest("td.glabel, th.glabel");
    if (glabel) {
      const tr = glabel.closest("tr");
      if (tr && tr.dataset.g) { ev.preventDefault(); selectGroup(tr.dataset.g); return; }
    }
    // 「注入」圆点：选中这一行
    const radio = ev.target.closest("input.pickradio");
    if (radio) {
      const r = Number(radio.value);
      selectRow(r);
      radio.checked = true;
      // 选中即检查：这个品类没配烧录程序就把配置页弹出来（同一品类本页只弹一次）
      const g = groupOfRowZMLM88(r);
      if (g && g.name) ensureToolZMLM88(g.name);
      return;
    }
    // 分组视图：删掉一条记录
    const rowdel = ev.target.closest("button.rowdel");
    if (rowdel) {
      ev.preventDefault();
      deleteGroupRow(Number(rowdel.dataset.row));
      return;
    }
    // 「hex下载」列：从本机 data\\firmware 目录下这一行的附件
    const dlBtn = ev.target.closest("button.dlbtn");
    if (dlBtn) {
      ev.preventDefault();
      downloadHexForRow(Number(dlBtn.dataset.hexRow));
      return;
    }
    // 「附件」列：点按钮 = 上传一个文件到本机 data\\firmware 目录
    const hexBtn = ev.target.closest("button.attachbtn");
    if (hexBtn) {
      ev.preventDefault();
      uploadHexForRow(Number(hexBtn.dataset.hexRow));
      return;
    }
    // 点最左边的行号 = 选中整行（「注入到编程器」认这一行）；批量删除模式里等于勾选/取消
    const th = ev.target.closest("th.rn");
    if (th) {
      const tr = th.closest("tr");
      if (tr && tr.dataset.r) {
        if (state.batch) {
          const r = Number(tr.dataset.r);
          toggleBatchRow(r, !state.batchSel.has(r));
        } else {
          selectRow(Number(tr.dataset.r));
          const g = groupOfRowZMLM88(Number(tr.dataset.r));
          if (g && g.name) ensureToolZMLM88(g.name);
        }
      }
      return;
    }
    const td = ev.target.closest("td");
    if (!td) return;
    const ref = td.dataset.ref;
    if (state.edit && state.edit.ref === ref) return;
    selectCellZMLM88(ref);
  });

  // 整段拖动排序：按下哪里算抓手、拖到哪、松手落在哪
  document.addEventListener("pointerdown", onPointerDown, true);
  document.addEventListener("pointermove", onPointerMove, { passive: false });
  document.addEventListener("pointerup", onPointerUp, true);
  document.addEventListener("pointercancel", onPointerUp, true);

  document.addEventListener("dblclick", ev => {
    if (state.batch) return;                        // 批量删除模式下别进编辑
    if (ev.target.closest(".mcukey")) return; // 芯片格子点一下就是选型号，不用再弹编辑框
    const td = ev.target.closest("td");
    if (!td) return;
    startEdit(td.dataset.ref);          // 靠 data-ref 定位
  });

  // 乐鑫段「芯片」格子：点一下弹候选列表，选完/敲完按回车就写进去（顺带更新「时间」）
  document.addEventListener("click", ev => {
    const key = ev.target.closest(".mcukey");
    if (key) { ev.preventDefault(); openMcuPop(key); return; }
    const pop = document.getElementById("mcuPop");
    if (!pop || pop.hidden) return;
    const item = ev.target.closest(".popitem");
    if (item) { ev.preventDefault(); commitMcu(pop.dataset.ref, item.dataset.chip); return; }
    if (pop.contains(ev.target)) return;              // 弹层自己里面的点击不算点外面
    commitMcu(pop.dataset.ref, pop.querySelector(".popin").value);
  }, true);

  /* ---------- 「所属项目」列：输入即存 + 表头漏斗筛选 ---------- */
  const gbox = $("#groups");
  if (gbox) {
    gbox.addEventListener("keydown", ev => {
      const inp = ev.target.closest && ev.target.closest("input.projinput");
      if (!inp) return;
      if (ev.key === "Enter") {
        ev.preventDefault();
        projCommit(inp);
        inp.blur();                                   // 失焦会再走一次，值没变就什么都不做
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        const d = state.cells[inp.dataset.ref];        // Esc 还原成存盘里的值，不写盘
        inp.value = d && d.v != null ? String(d.v) : "";
        inp.blur();
      }
    });
    gbox.addEventListener("change", ev => {            // 从下拉候选里选一条会走这里，立刻存
      const inp = ev.target.closest && ev.target.closest("input.projinput");
      if (inp) projCommit(inp);
    });
    gbox.addEventListener("blur", ev => {
      const inp = ev.target && ev.target.closest ? ev.target.closest("input.projinput") : null;
      if (inp) projCommit(inp);
    }, true);
  }

  document.addEventListener("click", ev => {
    const btn = ev.target.closest && ev.target.closest("button.fbtn");
    if (btn) { ev.preventDefault(); openProjPop(btn.dataset.fcol); return; }
    const pop = document.getElementById("projPop");
    if (!pop) return;
    if (pop.contains(ev.target)) {
      const all = ev.target.closest("input.fpallbox");
      if (all) { setAllProjItems(all.checked); return; }
      const one = ev.target.closest("input[data-key]");
      if (one) { toggleProjItem(one.dataset.key, one.checked); return; }
      if (ev.target.closest("button.fclear")) { setProjFilterOn(false); return; }
      if (ev.target.closest("button.fclose")) { closeProjPop(); return; }
      return;
    }
    closeProjPop();                                    // 点弹层外面就收起
  }, true);

  document.addEventListener("keydown", ev => {
    if (ev.key !== "Escape") return;
    const t = ev.target;
    if (t && t.closest && t.closest("input.projinput")) return;   // 输入框自己的 Esc 归它
    if (document.getElementById("projPop")) closeProjPop();
  }, true);

  document.addEventListener("keydown", ev => {
    const pop = document.getElementById("mcuPop");
    if (!pop || pop.hidden) return;
    if (ev.key === "Escape") { ev.preventDefault(); closeMcuPop(); return; }
    if (ev.key === "Enter") {
      ev.preventDefault();
      commitMcu(pop.dataset.ref, pop.querySelector(".popin").value);
    }
  });

  let fitTimer = null;
  window.addEventListener("resize", () => {
    clearTimeout(fitTimer);
    fitTimer = setTimeout(fitColWidths, 120);
  });

  document.addEventListener("paste", ev => {
    if (state.edit) return;
    // 焦点在输入框里（J-Link 配置、上传命名、弹窗里任何 input）时，粘贴归那个输入框，
    // 表格不能再抢过去 —— 以前粘贴芯片型号会被写进下面选中的单元格，看起来就是「贴不进去」。
    const t = ev.target;
    if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
    if (ev.target && ev.target.closest && ev.target.closest("dialog[open], .modal:not([hidden])")) return;
    if (!state.sel) return;
    const text = (ev.clipboardData || window.clipboardData).getData("text/plain");
    if (!text) return;
    ev.preventDefault();
    if (/\t|\n/.test(text.replace(/\r/g, ""))) distribute(state.sel, text);
    else setValueZMLM88(state.sel, text === "" ? null : text);
  });

  document.addEventListener("keydown", ev => {
    const mod = ev.ctrlKey || ev.metaKey;
    const key = ev.key.toLowerCase();

    if (mod && key === "s") {
      ev.preventDefault();
      if (state.edit) commitEditZMLM88();
      saveNowZMLM88();
      return;
    }
    if (mod && key === "z" && !ev.shiftKey) {
      ev.preventDefault();
      if (!state.edit) undo();
      return;
    }
    if (mod && (key === "y" || (key === "z" && ev.shiftKey))) {
      ev.preventDefault();
      if (!state.edit) redo();
      return;
    }
    if (mod && key === "c") {
      const tg = ev.target && ev.target.tagName;
      // 焦点在输入框 / 单元格编辑器里时，复制归它自己
      if (tg === "INPUT" || tg === "TEXTAREA" || tg === "SELECT" ||
          (ev.target && ev.target.isContentEditable)) return;
      if (copySelZMLM88()) { ev.preventDefault(); return; }
    }
    if (state.edit) return;
    if (ev.key === "Escape" && !$("#flashModal").hidden) {
      stopFlashPoll();
      $("#flashModal").hidden = true;
      return;
    }
    const tag = ev.target && ev.target.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    if (!state.sel) return;

    if (ev.key === "ArrowUp") { ev.preventDefault(); moveSelZMLM88(-1, 0); }
    else if (ev.key === "ArrowDown") { ev.preventDefault(); moveSelZMLM88(1, 0); }
    else if (ev.key === "ArrowLeft") { ev.preventDefault(); moveSelZMLM88(0, -1); }
    else if (ev.key === "ArrowRight") { ev.preventDefault(); moveSelZMLM88(0, 1); }
    else if (ev.key === "Tab") { ev.preventDefault(); moveSelZMLM88(0, ev.shiftKey ? -1 : 1); }
    else if (ev.key === "Enter") { ev.preventDefault(); moveSelZMLM88(1, 0); }
    else if (ev.key === "F2") { ev.preventDefault(); startEdit(state.sel); }
    else if (ev.key === "Delete" || ev.key === "Backspace") { ev.preventDefault(); setValueZMLM88(state.sel, null); }
    else if (ev.key.length === 1 && !mod && !ev.altKey) {
      ev.preventDefault();
      startEdit(state.sel, ev.key);
    }
  });
}

/* ------------------------------------------------------------ 启动 */

/* 作者标记：控制台一行签名 + 在 <html> 上挂 data-zmlm88 属性。
   后端 /api/version 会回构建指纹，对不上就说明前端文件被换过。
   它不影响任何功能，只是把「这份是谁做的」钉在页面里，抄走也带得走。 */
const ZMLM88_SIGN = "zmlm88 <zmlm88@126.com> · ModuleChipFirmwareVersionFlashingAssistant";

function zmlm88Sign(build) {
  const tag = build ? `zmlm88:${build}` : "zmlm88:dev";
  document.documentElement.dataset.zmlm88 = tag;
  try {
    console.log("%c" + ZMLM88_SIGN, "color:#1b6ef3;font-weight:600");
    console.log("%c" + tag + " · License: see LICENSE (commercial use requires permission)",
                "color:#888");
  } catch (_) { /* 控制台被关也不影响页面 */ }
  return tag;
}

/* 语言跟着界面走：xlsx 里的表头与表尾联系方式也切成当前语言（记录数据一格不动）。
   跟页面同一套写法：英文界面就写 Chip / Firmware file / Remarks / Time 与英文联系方式。
   文件被 Excel 占着（423）时只提示一句，页面照常用。 */
async function syncSheetLangZMLM88() {
  const lang = (typeof window.zmlm88GetLang === "function" && window.zmlm88GetLang() === "zh") ? "zh" : "en";
  try {
    const r = await fetch("/api/sheet-lang", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lang }),
    });
    if (!r.ok) throw new Error(r.status === 423 ? "locked" : ("HTTP " + r.status));
    const d = await r.json();
    if (d && d.changed) await loadStateZMLM88();
  } catch (err) {
    const why = err.message === "locked"
      ? (lang === "zh" ? "Excel 正开着它，关掉后刷新一次就好" : "it is open in Excel — close it and refresh once")
      : err.message;
    toast(lang === "zh" ? "表格文件没切成中文：" + why : "The xlsx did not switch to English: " + why);
  }
}

async function init() {
  $("#who").textContent = "编辑者：" + editorName();
  bind();
  applyZoomZMLM88();
  api("/api/version")
    .then((v) => zmlm88Sign(v && v.build))
    .catch(() => zmlm88Sign());
  try {
    await loadStateZMLM88();
    await syncSheetLangZMLM88();            // 表头 / 表尾跟着界面语言改写
  } catch (err) {
    setChipZMLM88("加载失败", "err");
    showBannerZMLM88(say("无法读取表格：") + say(err.message), "err");
  }
  refreshHexListZMLM88();                 // 「hex下载」列要知道 data\\firmware 目录里有哪些文件
  loadHsChipsZMLM88();                    // 海思段「芯片」格的下拉候选（BurnTool 自己的芯片表）
  setInterval(poll, 5000);
}

window.addEventListener("DOMContentLoaded", init);
