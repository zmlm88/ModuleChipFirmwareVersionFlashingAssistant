/* ---------------------------------------------------------------------------
 * ModuleChipFirmwareVersionFlashingAssistant · app/static/adslot.js
 * Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
 * Licensed under the ZMLM88 Software License (see LICENSE):
 *   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
 * --------------------------------------------------------------------------- */
/* 广告位：一份远端配置（txt），三个地方显示。
 *
 *   #adSlot    顶栏那条 30px 小条（teaser，一直是老样子）
 *   #adBand    表格下方整条通栏（118px 高，主要位置）
 *   #adCorner  右下角可关的小卡（钉在视口上，不随页面滚）
 *
 * 内容不在这里写死——远端 txt 的格式见项目文档；服务端每 N 秒
 * 拉一次，页面按同样节奏刷新。txt 里可以给每条广告标 `slot`（投哪儿）和 `lang`（给谁看），
 * 所以中文界面能出中文广告、英文界面能出英文广告（以后换成 Google AdSense 也是这条路）。
 *
 * 几条规矩：
 *   1. 没内容 / 关掉了 / 拉失败还没有缓存 → 整块隐藏，不留空白占位
 *   2. 窗口太窄（顶栏被按钮挤到只剩几十像素）→ 顶栏那条隐藏，绝不挤工具栏
 *   3. 文字放不下就改走马灯（顶栏）/ 自动换行截断（通栏、小卡），不用省略号把话吃掉
 *   4. 广告文字带 data-no-i18n：那是运营写的中文，不该被界面翻译器动
 */
(function () {
  "use strict";

  const MIN_W = 210;                 // 顶栏广告位比这还窄就别硬塞了
  const SPEED = 42;                  // 走马灯速度：每秒滚 42 像素，比电视字幕略慢
  const GAP = 14;                    // 接缝留白（两份都要留，-50% 才对得齐；圆点由 CSS 补）
  const OFF_KEY = "zmlm88.adCornerOff";   // 右下角小卡被关掉的是"哪一条"，换一条还会再出来
  const BAND_OFF_KEY = "zmlm88.adBandOff"; // 老版本记过通栏的关闭状态，已经不用了，见下面 cleanup

  let ads = { top: null, bottom: null, corner: null };
  let adsense = { enabled: false, client: "", slot: "" };
  let timer = 0;
  let lastFetch = 0;
  let lastGap = 0;                 /* 服务端给的续问间隔，0 = 它只在启动时拉过一次 */
  let resizeTimer = 0;
  let ro = null;

  /* 通栏的 × 只在本次页面里生效。z24 及更早的版本把"关过哪一条"写进了
     localStorage，不清掉的话那台机器会一直看不到通栏——启动时一次性擦掉。 */
  try { localStorage.removeItem(BAND_OFF_KEY); } catch (_) {}

  function lang() {
    try {
      return (window.zmlm88GetLang && window.zmlm88GetLang()) || "zh";
    } catch (_) {
      return "zh";
    }
  }

  function say(s) {
    try {
      return window.zmlm88T ? window.zmlm88T(s) : s;
    } catch (_) {
      return s;
    }
  }

  /* 这台浏览器的稳定 id：txt 里写 percent = 80 / 20 时靠它分流，
     同一个浏览器每次刷新看到的是同一条（不会一会 A 一会 B）。 */
  const CID_KEY = "zmlm88.adCid";

  function cid() {
    let v = "";
    try {
      v = localStorage.getItem(CID_KEY) || "";
    } catch (_) {}
    if (!v) {
      v = Math.random().toString(36).slice(2) + Date.now().toString(36);
      try { localStorage.setItem(CID_KEY, v); } catch (_) {}
    }
    return v;
  }

  /* 运营写文案时爱把同一句话复制好几遍粘成一串（"…一键注入WS53 / WS63…"），
     滚起来就是一团。整段恰好是同一小句的重复，就只留一句。 */
  function dedupeRep(s) {
    const t = String(s == null ? "" : s).replace(/\s+$/, "");
    if (t.length < 8) return t;
    for (let p = 2; p <= Math.floor(t.length / 2); p++) {
      if (t.length % p) continue;
      const unit = t.slice(0, p);
      let same = true;
      for (let i = p; i < t.length; i += p) {
        if (t.slice(i, i + p) !== unit) { same = false; break; }
      }
      if (same) return unit.trim();
    }
    return t;
  }

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }

  function link(it, cls) {
    const a = el("a", cls);
    a.href = it.url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.title = [it.title, it.text].filter(Boolean).join(" · ") || it.url;
    a.setAttribute("data-no-i18n", "");
    if (it.bg) a.style.background = it.bg;
    if (it.color) a.style.color = it.color;
    /* 点广告先弹详情框：文案可能很长（比如一段给大模型的升级说明），
       直接跳走人还没看完就没了。Ctrl/⌘/Shift 点仍然按原样开新窗口。 */
    a.addEventListener("click", function (ev) {
      if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.button) return;
      ev.preventDefault();
      openAd(it);
    });
    return a;
  }

  /* ---------------- 广告详情对话框 ---------------- */
  let modal = null;
  let modalPrevFocus = null;

  function buildModal() {
    const ov = el("div", "admodal");
    ov.hidden = true;
    ov.setAttribute("role", "dialog");
    ov.setAttribute("aria-modal", "true");

    const box = el("div", "admodal-box");
    const x = el("button", "admodal-x", "×");
    x.type = "button";
    x.title = say("关闭");
    x.setAttribute("aria-label", say("关闭"));

    const eyebrow = el("span", "admodal-eyebrow", say("赞助内容"));
    const title = el("h2", "admodal-title");
    const head = el("div", "admodal-head");
    head.appendChild(eyebrow);
    head.appendChild(title);

    const pic = el("img", "admodal-img");
    pic.hidden = true;
    pic.alt = "";
    pic.referrerPolicy = "no-referrer";
    const body = el("div", "admodal-body");
    const text = el("div", "admodal-text");
    body.appendChild(pic);
    body.appendChild(text);

    const foot = el("div", "admodal-foot");
    const copy = el("button", "admodal-copy", say("复制内容"));
    copy.type = "button";
    const close = el("button", "admodal-ghost", say("关闭"));
    close.type = "button";
    const go = el("a", "admodal-go", say("访问链接") + " ↗");
    go.target = "_blank";
    go.rel = "noopener noreferrer";
    foot.appendChild(copy);
    foot.appendChild(close);
    foot.appendChild(go);

    box.appendChild(x);
    box.appendChild(head);
    box.appendChild(body);
    box.appendChild(foot);
    ov.appendChild(box);

    function shut() {
      ov.hidden = true;
      document.documentElement.classList.remove("admodal-on");
      if (modalPrevFocus && modalPrevFocus.focus) { try { modalPrevFocus.focus(); } catch (_) {} }
    }
    x.addEventListener("click", shut);
    close.addEventListener("click", shut);
    ov.addEventListener("click", function (ev) { if (ev.target === ov) shut(); });   // 点遮罩关
    go.addEventListener("click", shut);
    copy.addEventListener("click", function () {
      const payload = [title.textContent, text.textContent].filter(Boolean).join("\n\n");
      const done = function () {
        copy.textContent = say("已复制");
        setTimeout(function () { copy.textContent = say("复制内容"); }, 1400);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(payload).then(done, function () {});
      } else {
        const ta = el("textarea", "admodal-sink");
        ta.value = payload;
        document.body.appendChild(ta);
        ta.select();
        try { document.execCommand("copy"); done(); } catch (_) {}
        ta.remove();
      }
    });
    document.addEventListener("keydown", function (ev) {
      if (!ov.hidden && ev.key === "Escape") { ev.preventDefault(); shut(); }
    });

    document.body.appendChild(ov);
    return {
      ov: ov, box: box, title: title, text: text, pic: pic, copy: copy, close: close, go: go, shut: shut,
    };
  }

  function openAd(it) {
    if (!modal) modal = buildModal();
    modalPrevFocus = document.activeElement;
    modal.title.textContent = it.title || it.url;
    /* 长内容优先用 detail（一整段要粘给大模型的说明就写这儿），没有就用 text。
       多行或偏长的内容换成等宽块显示，一眼能看出"这是一段可以复制走的话"。 */
    const body = String(it.detail || it.text || "");
    modal.text.textContent = body;
    modal.text.hidden = !body;
    modal.text.classList.toggle("mono", body.length > 220 || body.indexOf("\n") >= 0);
    if (it.img) {
      modal.pic.hidden = false;
      modal.pic.src = it.img;
      modal.pic.onerror = function () { modal.pic.hidden = true; };
    } else {
      modal.pic.hidden = true;
      modal.pic.removeAttribute("src");
    }
    modal.go.href = it.url;
    modal.copy.textContent = say("复制内容");
    modal.ov.hidden = false;
    document.documentElement.classList.add("admodal-on");
    try { modal.close.focus(); } catch (_) {}
  }

  /* ---------------- 顶栏那条小胶囊（跟以前一样） ---------------- */
  function card(it) {
    const a = link(it, "adcard");
    if (it.img) {
      const thumb = el("span", "adthumb");
      const img = el("img", "adimg");
      img.src = it.img;
      img.alt = it.title || "";
      img.loading = "lazy";
      img.referrerPolicy = "no-referrer";             // gitee 图床带 Referer 会 403，必须去掉
      img.onerror = function () { thumb.remove(); };   // 图挂了整块拿掉，文字自动铺满
      thumb.appendChild(img);
      a.appendChild(thumb);
    }
    const view = el("span", "adview");
    const box = el("span", "adline");
    if (it.title) box.appendChild(el("b", "adt", it.title));
    if (it.text) box.appendChild(el("i", "add", it.text));
    const hasText = !!(it.title || it.text);
    if (!hasText && !it.img) box.appendChild(el("b", "adt", it.url));
    if (hasText || !it.img) {                 // 只有图、没有字：不硬撑一条空马灯
      view.appendChild(box);
      a.appendChild(view);
    } else {
      a.classList.add("imgonly");
    }
    return a;
  }

  /* 一行放不下就滚起来：把内容复制一份接在后面，整体左移半程，正好首位相接不跳帧。 */
  function marquee(a, view, line) {
    line.style.paddingRight = GAP + "px";
    const flow = el("span", "adflow");
    const dup = line.cloneNode(true);
    dup.setAttribute("aria-hidden", "true");     // 复制的这份只给眼睛看，别让读屏念两遍
    view.textContent = "";
    flow.appendChild(line);
    flow.appendChild(dup);
    view.appendChild(flow);
    a.classList.add("marquee");
    const span = line.scrollWidth + GAP;         // 一份内容的宽度（含接缝）
    if (span > 0) flow.style.animationDuration = Math.max(6, Math.round(span / SPEED)) + "s";
  }

  function paintTop() {
    const slot = document.getElementById("adSlot");
    if (!slot) return;
    slot.textContent = "";
    slot.hidden = false;                 // 先摆出来量宽度（没有子元素时它不占地方）
    if (!ads.top || slot.clientWidth < MIN_W) {
      slot.hidden = true;
      return;
    }
    const a = card(ads.top);
    slot.appendChild(a);
    const view = a.querySelector(".adview");
    const line = a.querySelector(".adline");
    if (!view || !line) return;
    watch(slot);
    /* 刚 append 完那张表还在排版（表格一加载，顶栏就给按钮让宽度），当场量一定是错的：
       等到下一帧再量一次，放不下才滚。 */
    const check = function () {
      if (!line.isConnected) return;
      if (line.scrollWidth > view.clientWidth + 1) {
        a.classList.remove("fit");        // 要滚了，固定成整条宽的取景框
        marquee(a, view, line);
      } else {
        a.classList.add("fit");           // 一行放得下，就让胶囊包住内容，别留一长条空白
      }
    };
    if (window.requestAnimationFrame) requestAnimationFrame(check);
    else check();
  }

  /* ---------------- 表格下方那条通栏 ---------------- */
  function paintBand() {
    const box = document.getElementById("adBand");
    if (!box) return;
    box.textContent = "";
    if (adsense.enabled && adsense.client && adsense.slot && box.dataset.googleDead !== "1") {
      box.hidden = false;
      box.classList.add("google");
      const tag = el("span", "adband-tag", say("广告"));
      box.appendChild(tag);
      const ins = el("ins", "adsbygoogle");
      box.appendChild(ins);
      ins.setAttribute("data-ad-client", adsense.client);
      ins.setAttribute("data-ad-slot", adsense.slot);
      ins.setAttribute("data-ad-format", "auto");
      ins.setAttribute("data-full-width-responsive", "true");
      ins.style.display = "block";
      ins.style.width = "100%";
      loadAdsense(adsense.client);
      try { (window.adsbygoogle = window.adsbygoogle || []).push({}); } catch (_) {}
      /* Google 没填（没过审、域名没加、被拦、断网）就退回自家广告——
         空着一条白框比没有广告更难看。Google 会自己塞个 iframe 进来，
         所以只能认 data-ad-status：filled 才算真投出去了。 */
      let tries = 0;
      const check = function () {
        if (box.dataset.googleDead === "1") return;
        const st = ins.getAttribute("data-ad-status");
        if (st === "filled") return;
        if (st === "unfilled" || ++tries >= 3) {
          box.dataset.googleDead = "1";
          paintBand();
          return;
        }
        setTimeout(check, 1500);
      };
      setTimeout(check, 1500);
      return;
    }
    box.classList.remove("google");
    const it = ads.bottom;
    if (!it || box.dataset.off === cornerSig(it)) {     // 用户关过这一条，就别再摆出来
      box.hidden = true;
      return;
    }
    box.hidden = false;
    box.classList.remove("google");
    const a = link(it, "adband-card");
    a.appendChild(el("span", "adband-tag", say("广告")));
    if (it.img) {
      const wrap = el("span", "adband-pic");
      if (it.pic) wrap.style.width = it.pic + "%";      // txt 里写 pic = 80，图就占通栏 80% 宽
      const img = el("img", "adband-img");
      img.src = it.img;
      img.alt = it.title || "";
      img.loading = "lazy";
      img.referrerPolicy = "no-referrer";             // gitee 图床带 Referer 会 403
      if (it.fit === "contain") img.style.objectFit = "contain";   // 想让整张图不被裁就写 fit = contain
      img.onerror = function () { wrap.remove(); };
      wrap.appendChild(img);
      a.appendChild(wrap);
    }
    const main = el("span", "adband-main");
    if (it.title) main.appendChild(el("b", "adband-title", it.title));
    if (it.text) main.appendChild(el("span", "adband-text", it.text));
    if (!it.title && !it.text) main.appendChild(el("b", "adband-title", it.url));
    a.appendChild(main);
    a.appendChild(el("span", "adband-go", say("查看详情") + " →"));
    box.appendChild(a);

    const x = el("button", "adband-x", "×");          // 通栏也能关，但只在本次页面里关掉
    x.type = "button";
    x.title = say("关闭广告");
    x.setAttribute("aria-label", say("关闭广告"));
    x.addEventListener("click", function (ev) {
      ev.preventDefault();
      ev.stopPropagation();
      box.dataset.off = cornerSig(it);   // 不写 localStorage：刷新页面广告该回来，别让主广告位莫名其妙消失
      box.hidden = true;
    });
    box.appendChild(x);
  }

  /* ---------------- 右下角那张可关的小卡 ---------------- */
  function cornerSig(it) {
    return [it.url, it.title, it.text].join("|");
  }

  function paintCorner() {
    const box = document.getElementById("adCorner");
    if (!box) return;
    box.textContent = "";
    const it = ads.corner;
    if (!it || box.dataset.off === cornerSig(it)) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    const a = link(it, "adcorner-card");
    a.appendChild(el("span", "adcorner-tag", say("广告")));
    if (it.img) {
      const img = el("img", "adcorner-img");
      img.src = it.img;
      img.alt = it.title || "";
      img.loading = "lazy";
      img.referrerPolicy = "no-referrer";             // gitee 图床带 Referer 会 403
      img.onerror = function () { img.remove(); };
      a.appendChild(img);
    }
    if (it.title) a.appendChild(el("b", "adcorner-title", it.title));
    if (it.text) a.appendChild(el("span", "adcorner-text", it.text));
    if (!it.title && !it.text && !it.img) a.appendChild(el("b", "adcorner-title", it.url));
    a.appendChild(el("span", "adcorner-go", say("查看详情") + " →"));
    box.appendChild(a);

    const x = el("button", "adcorner-x", "×");
    x.type = "button";
    x.title = say("关闭广告");
    x.setAttribute("aria-label", say("关闭广告"));
    x.addEventListener("click", function () {
      box.dataset.off = cornerSig(it);
      try { localStorage.setItem(OFF_KEY, box.dataset.off); } catch (_) {}
      box.hidden = true;
    });
    box.appendChild(x);
  }

  /* Google AdSense 的脚本只插一次；没填 client 的时候根本不会走到这儿 */
  function loadAdsense(client) {
    if (document.querySelector("script[data-zmlm88-adsense]")) return;
    const s = document.createElement("script");
    s.async = true;
    s.src = "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=" + encodeURIComponent(client);
    s.crossOrigin = "anonymous";
    s.setAttribute("data-zmlm88-adsense", "1");
    document.head.appendChild(s);
  }

  /* 顶栏广告位自己的宽度变化（表格加载完、窗口缩放、整表缩放）也都重排一次 */
  function watch(slot) {
    if (ro || !window.ResizeObserver) return;
    ro = new ResizeObserver(function () {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(paintTop, 150);
    });
    ro.observe(slot);
  }

  /* 页脚版本号：平时就是 v1.1；远端 txt 里写了更高的 version，就变成能点的更新提示。 */
  function paintVer(data) {
    const box = document.getElementById("appVer");
    if (!box || box.tagName !== "A") return;
    const local = String((data && data.local_version) || "").trim();
    const latest = String((data && data.latest) || "").trim();
    if (local) box.textContent = "v" + local;
    if (data && data.update && latest) {
      box.href = data.latest_url || ((data.item && data.item.url) || "#");
      box.textContent = "v" + local + " → v" + latest;
      box.title = say("发现新版本") + " v" + latest + "，" + say("点这里下载");
      box.classList.add("hasupdate");
    } else {
      box.removeAttribute("href");
      box.classList.remove("hasupdate");
      box.title = local ? say("当前版本") + " v" + local : "";
    }
  }

  function tidy(it) {
    if (!it) return null;
    const copy = Object.assign({}, it);
    copy.title = dedupeRep(copy.title);
    copy.text = dedupeRep(copy.text);
    copy.detail = String(copy.detail || "");       // 长内容原样留着：换行、分段都是有用的信息
    return copy.url ? copy : null;
  }

  function render(data) {
    const by = (data && data.ads) || {};
    /* 通栏和小卡不摆同一条（两份大卡片糊在一起像重了）；顶栏那行只是细走马灯，
       不参与去重——它本来就是"同一个消息再提醒一次"，去掉反而像功能丢了。 */
    const bandIt = tidy(by.bottom || null);
    const topIt = tidy(by.top || null);
    let cornIt = tidy(by.corner || null);
    if (cornIt && bandIt && cornerSig(cornIt) === cornerSig(bandIt)) cornIt = null;
    ads = { top: topIt, bottom: bandIt, corner: cornIt };
    adsense = (data && data.adsense) || { enabled: false, client: "", slot: "" };
    const corner = document.getElementById("adCorner");
    if (corner && !corner.dataset.off) {
      try { corner.dataset.off = localStorage.getItem(OFF_KEY) || ""; } catch (_) {}
    }
    const slot = document.getElementById("adSlot");
    if (slot) slot.title = (data && data.error) || "";
    paintVer(data);
    /* 三个位置各自独立：哪一处画失败都不许把另外两处带沟里（以前一处抛异常，
       后面的通栏/小卡就整块不出现，看起来像广告"没了"） */
    [[paintTop, "top"], [paintBand, "bottom"], [paintCorner, "corner"]].forEach(function (p) {
      try { p[0](); } catch (e) { if (window.console) console.warn("ad slot " + p[1] + " failed", e); }
    });
  }

  /* 0 = 服务端只在启动时拉过一次，本地不必再定时问；>0 才按它给的秒数续问 */
  function nextDelay(data) {
    const sec = Number(data && data.refresh);
    if (!isFinite(sec) || sec <= 0) return 0;
    return Math.max(30, sec) * 1000;
  }

  async function load() {
    try {
      const r = await fetch("/api/ad?lang=" + encodeURIComponent(lang()) + "&cid=" + encodeURIComponent(cid()),
                            { cache: "no-store" });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const data = await r.json();
      lastFetch = Date.now();
      lastGap = nextDelay(data);
      render(data);
      clearTimeout(timer);
      if (lastGap > 0) timer = setTimeout(load, lastGap);
    } catch (_) {
      clearTimeout(timer);
      lastGap = 0;                                  /* 失败就 1 分钟后再试一次，不再死等 3 分钟 */
      timer = setTimeout(load, 60000);
    }
  }

  document.addEventListener("DOMContentLoaded", load);
  // 从别的标签页切回来、且已经过了 3 分钟，就立刻对一次（不用干等定时器）
  document.addEventListener("visibilitychange", function () {
    if (document.hidden || lastGap <= 0) return;    /* 只在服务端还要续问时才补一次 */
    if (Date.now() - lastFetch > lastGap - 10000) load();
  });
  // 窗口改大小只是重排，不用重新请求
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(paintTop, 150);
  });
  window.zmlm88ReloadAd = load;
})();