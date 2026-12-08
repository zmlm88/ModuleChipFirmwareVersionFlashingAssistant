# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/adslot.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
# ---------------------------------------------------------------------------
"""顶部广告位：定时从远端 txt 拉一条广告，给前端当可点的链接显示。

设计要点
- **后端拉、前端只读**：浏览器直接 fetch gitee 会被 CORS 挡住，拉文件放到服务端，
  前端只请求本机的 `/api/ad`。
- **默认每 180 秒（3 分钟）拉一次**，由后台线程跑，跟有没有人开着页面无关；
  拉失败就保留上一次的好数据（并记下错误），不会把广告位变空。
- 解析出的最后一份原文缓存在 `data\\.ad-cache.txt`，重启后哪怕断网也还能显示。

文件格式
    每行 `字段=值`，`#` 开头是注释，空行分隔多条；只写一行 URL 也算一条广告。
    字段：url（必填）、title、text、img、bg、color、weight、start、end、version

        # 一条最简单的
        https://example.com/promo

        # 一条带标题的
        title = 新版烧录工具上线
        text  = WS53 / WS63 支持 .fwpkg 一键注入
        url   = https://example.com/promo?id=1

`version` 是「远端最新版本号」，写成 `version = 1.2` 就行：本地版本比它低时，
网页右上角会挂一个「v1.1 → v1.2」的小链接，点开就是这条广告的 url（一般放 Release 页）。
"""

from __future__ import annotations

import datetime as dt
import os
import re
import threading
import time
import urllib.request
import zlib
from pathlib import Path

from .env import ROOT

CACHE = ROOT / "data" / ".ad-cache.txt"

DEFAULT_URL = "https://gitee.com/zmlm888888888888888/mzhudoc/raw/master/ModuleChipFirmwareVersionFlashingAssistant.txt"

# 广告图床：仓库里的 imagemcv 目录。txt 里写 img = imagemcv/xx.png 就会补成这里的原始地址
IMG_BASE = "https://gitee.com/zmlm888888888888888/mzhudoc/raw/master/"

FIELDS = ("url", "title", "text", "img", "bg", "color", "weight", "start", "end", "version",
          "slot", "lang", "percent", "pct", "share", "ratio",
          "provider", "client", "unit", "adslot",
          "detail", "long", "body",
          "pic", "imgw", "picwidth", "fit")          # 通栏里图片占多宽（百分比），ratio 是分流别名，别混
MAX_ITEMS = 20

# 三个广告位：top 是顶栏那条 30px 的小条；bottom 是表格下方整条通栏；corner 是右下角可关的小卡
SLOTS = ("top", "bottom", "corner")

_lock = threading.Lock()
_items: list[dict] = []
_meta = {"updated_at": "", "error": "", "source": "", "fetched_at": 0.0}
_started = False


# ---------------------------------------------------------------- 配置

def _settings() -> dict:
    url = (str(_env("ZMLM88_AD_URL", DEFAULT_URL)).strip() or DEFAULT_URL)
    enabled = str(_env("ZMLM88_AD_ENABLE", "1")).strip().lower() not in ("0", "false", "off", "no")
    try:
        gap = int(str(_env("ZMLM88_AD_REFRESH", "0")).strip() or 0)
    except ValueError:
        gap = 0
    # 0（默认）= 只在服务启动那一刻拉一次，之后不再轮询；写 >0 才按秒定时重拉
    gap = 0 if gap <= 0 else max(30, min(gap, 24 * 3600))
    return {"url": url, "enabled": enabled, "refresh": gap}


def _env(key: str, default: str) -> str:
    val = os.environ.get(key)
    return default if val is None or val == "" else val


def version_key(v: str) -> tuple:
    """把 "1.2" / "v1.10" / "1.2.3" 变成能比大小的元组，认不出就当 0。"""
    nums = re.findall(r"\d+", str(v or ""))
    return tuple(int(n) for n in nums) or (0,)


def raw_url(url: str) -> str:
    """把 gitee / github / gitcode 的网页地址换成原始文件地址（贴错格式也能用）。"""
    u = url.strip()
    u = re.sub(r"^https?://gitee\.com/([^/]+)/([^/]+)/blob/", r"https://gitee.com/\1/\2/raw/", u)
    u = re.sub(r"^https?://github\.com/([^/]+)/([^/]+)/blob/", r"https://raw.githubusercontent.com/\1/\2/", u)
    # gitcode：只有 raw.gitcode.com 那台机器直接吐字节，blob / raw 链接回的都是 HTML 网页
    u = re.sub(r"^https?://gitcode\.com/([^/]+)/([^/]+)/(?:blob|raw)/", r"https://raw.gitcode.com/\1/\2/raw/", u)
    u = re.sub(r"^https?://raw\.gitcode\.com/([^/]+)/([^/]+)/(?!raw/)", r"https://raw.gitcode.com/\1/\2/raw/", u)
    return u


def img_url(img: str) -> str:
    """广告图：txt 里只写 `imagemcv/xx.png` 这种相对路径时，补成图床仓库的原始地址。
    写成 `example.com/xx.png`（漏了 https://）的也认，别当成仓库里的相对路径拼坏。"""
    u = img.strip().strip('"').strip("'").replace("\\", "/").lstrip("/")
    if not u:
        return ""
    if re.match(r"^https?://", u):
        return raw_url(u)
    if re.match(r"^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(/|$)", u):
        return raw_url("https://" + u)
    return IMG_BASE.rstrip("/") + "/" + u


# ---------------------------------------------------------------- 解析

def _pick(item: dict, *names: str) -> str:
    for n in names:
        v = item.get(n)
        if v:
            return v
    return ""


def _pic_pct_zmlm88(item: dict) -> int:
    """通栏里那块图占多宽：`pic = 80` 就是图的宽度占通栏的 80%（文字只剩 20%）。
    写 `80%` 也认；范围 15–85，写歪了当没写（0 = 用样式里的默认值）。"""
    raw = str(_pick(item, "pic", "imgw", "picwidth", "fit") or "").strip().rstrip("%").strip()
    if not raw:
        return 0
    try:
        v = int(float(raw))
    except ValueError:
        return 0
    return v if 15 <= v <= 85 else 0


def slot_list(item: dict) -> list[str]:
    """这条广告投在哪儿：top（顶栏小条）/ bottom（表格下方通栏）/ corner（右下角小卡）。

    不写 `slot` 就三处都投；写 `slot = bottom,corner` 就只投这两处；写 `all` 等于全投。
    """
    raw = str(item.get("slot") or "").strip().lower()
    if not raw:
        return list(SLOTS)
    want: list[str] = []
    for p in re.split(r"[,;/|\s]+", raw):
        p = p.strip()
        if p in ("all", "*", "any"):
            return list(SLOTS)
        if p in SLOTS and p not in want:
            want.append(p)
    return want or list(SLOTS)


def lang_list(item: dict) -> list[str]:
    """这条广告只给哪种界面看：`lang = zh` / `en` / `zh,en`；不写就是中英都投。"""
    raw = str(item.get("lang") or "").strip().lower()
    if not raw:
        return []
    want: list[str] = []
    for p in re.split(r"[,;/|\s]+", raw):
        p = p.strip()
        if p in ("all", "*", "any"):
            return []
        if p in ("cn", "china", "chinese", "zh-cn"):
            p = "zh"
        if p in ("us", "uk", "english"):
            p = "en"
        if p in ("zh", "en") and p not in want:
            want.append(p)
    return want


def _parse_time(s: str) -> dt.datetime | None:
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y/%m/%d %H:%M", "%Y/%m/%d"):
        try:
            return dt.datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def parseZMLM88(text: str) -> list[dict]:
    """把 txt 解析成广告列表。坏数据直接跳过，不让它把广告位搞挂。"""
    raw_items: list[dict] = []
    cur: dict = {}
    last_field = "text"                  # 续行接到哪个字段：默认 text，写了 detail 就接着 detail 往下堆

    def flush() -> None:
        nonlocal cur, last_field
        if cur:
            raw_items.append(cur)
            cur = {}
            last_field = "text"

    for raw in (text or "").splitlines():
        line = raw.strip().lstrip("\ufeff")
        if not line or line.startswith("#") or line.startswith("//"):
            flush()
            continue
        if re.match(r"^https?://\S+$", line) and not cur:      # 最省事的一种：整行就是个链接
            raw_items.append({"url": line})
            continue
        m = re.match(r"^([A-Za-z_]+)\s*[=:：]\s*(.*)$", line)
        if m and m.group(1).lower() in FIELDS:
            last_field = m.group(1).lower()
            cur[last_field] = m.group(2).strip().strip('"').strip("'").strip()
        elif cur:
            # 既不是字段也不是链接：接到上一条文字的后头。用换行接上，多行长文案（比如一段
            # 要粘给大模型的升级说明）要保住段落结构；通栏/小卡本来就把换行当空格，不受影响
            key = last_field if last_field in ("text", "detail", "long", "body") else "text"
            cur[key] = (cur.get(key, "") + "\n" + line).strip()

    flush()

    now = dt.datetime.now()
    out: list[dict] = []
    for it in raw_items:
        url = _pick(it, "url", "link", "href")
        img = it.get("img", "")
        if url and not re.match(r"^https?://", url) and re.match(r"^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(/|$)", url):
            url = "https://" + url                                 # 漏写协议的整条链接，补上；其它一律不认
        if url and not re.match(r"^https?://", url):
            url = ""                                            # 只放行 http(s)，别让 javascript: 混进来
        if img:
            img = img_url(img)                                  # 相对路径补图床地址；gitcode/gitee 的网页链接换成原始文件地址
        # provider = adsense 那条是"通栏交给 Google"的开关，不是卡片，不要求 url
        is_google = str(it.get("provider") or "").strip().lower() == "adsense"
        if not url and not is_google:
            continue                                            # 广告位就是个链接，没链接的不显示
        startZMLM88, end = _parse_time(it.get("start", "")), _parse_time(it.get("end", ""))
        if startZMLM88 and now < startZMLM88:
            continue
        if end and now > end:
            continue
        try:
            weight = max(0, int(it.get("weight") or 1))
        except ValueError:
            weight = 1
        if weight == 0:
            continue
        out.append({
            "url": url,
            "title": _pick(it, "title", "name"),
            "text": it.get("text", ""),
            # 通栏/小卡那两行放不下的长内容写这里：点开对话框才展开（比如一整段要粘给大模型的升级说明）
            "detail": _pick(it, "detail", "long", "body"),
            "img": img,
            "pic": _pic_pct_zmlm88(it),
            "fit": (it.get("fit") or "").strip().lower(),        # cover（默认，裁边填满）/ contain（整张图不裁）                     # 通栏里图占多宽（%），没写就给 0 让前端用默认值
            "bg": it.get("bg", ""),
            "color": it.get("color", ""),
            "weight": weight,
            "version": it.get("version", "").strip(),
            "slots": slot_list(it),
            "langs": lang_list(it),
            "percent": _percent_zmlm88(it),
            "provider": (it.get("provider") or "internal").strip().lower(),
            "client": (it.get("client") or "").strip(),
            "unit": (it.get("unit") or it.get("adslot") or "").strip(),
        })
        if len(out) >= MAX_ITEMS:
            break
    return out


# ---------------------------------------------------------------- 拉取

def _fetch_text(url: str, timeout: int = 10) -> str:
    if re.match(r"^https?://", url):
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36",
            "Cache-Control": "no-cache",
        })
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
    else:                                                       # 本地文件（局域网共享/离线兜底）
        p = Path(url)
        if not p.is_absolute():
            p = ROOT / url
        data = p.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def refreshZMLM88(timeout: int = 10) -> bool:
    """拉一次并更新缓存。返回是否拿到可用内容。timeout 给启动那次用短一点的。"""
    cfg = _settings()
    if not cfg["enabled"]:
        with _lock:
            _items.clear()
            _meta.update(updated_at="", error="广告位已关闭（ZMLM88_AD_ENABLE=0）", source=cfg["url"])
        return False
    src = raw_url(cfg["url"])
    try:
        text = _fetch_text(src, timeout)
        items = parseZMLM88(text)
        try:
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(text, "utf-8")
        except OSError:
            pass
        with _lock:
            _items[:] = items
            _meta.update(updated_at=dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                         error="" if items else "文件里没有可用的广告（每段至少要一行 url）",
                         source=src, fetched_at=time.time())
        return bool(items)
    except Exception as exc:                                    # 网络/文件错误都不该影响页面
        msg = "%s: %s" % (type(exc).__name__, exc)
        kept = False
        with _lock:
            if not _items and CACHE.is_file():                  # 从没成功过：试试上次的缓存
                try:
                    cached = parseZMLM88(CACHE.read_text("utf-8", errors="replace"))
                    _items[:] = cached
                    kept = bool(cached)
                except OSError:
                    pass
            _meta.update(error=msg, source=src)
            if kept:
                _meta["error"] = msg + "（显示上次缓存）"
        return bool(_items)


def _loop() -> None:
    """首拉已经由 startZMLM88() 同步做完，这里只负责按间隔续拉。"""
    while True:
        gap = _settings()["refresh"]
        if gap <= 0:                                   # 运行中把间隔改成 0 也不再空转
            return
        time.sleep(gap)
        try:
            refreshZMLM88()
        except Exception:
            pass


def startZMLM88() -> None:
    """启动就拉一次（同步，最多等 4 秒），之后要不要续拉看 ZMLM88_AD_REFRESH。

    默认 refresh = 0：只在这次启动（开机后打开本工具）拉一次，页面全程用同一份内容；
    写 >0 才起后台线程按秒续拉。重复调用没副作用。
    """
    global _started
    with _lock:
        if _started:
            return
        _started = True
    try:
        refreshZMLM88(timeout=4)                       # 首屏就要有内容，别等定时器（断网最多等 4 秒就走缓存）
    except Exception:
        pass
    if _settings()["refresh"] > 0:
        threading.Thread(target=_loop, name="adslot", daemon=True).start()


def _adsenseZMLM88(lang: str) -> dict:
    """Google AdSense 的开关。默认关着——没填 ca-pub-… 和广告单元号就没法投，
    填了也不是马上生效（Google 要审站），所以这里只负责把配置递给前端。

    `.env` 里可以按界面语言各配一套：
        ZMLM88_ADSENSE_EN_CLIENT=ca-pub-xxxxxxxx
        ZMLM88_ADSENSE_EN_SLOT=1234567890
    中文界面同理用 `_ZH_`；只写 `ZMLM88_ADSENSE_CLIENT / _SLOT` 就是中英共用。
    txt 里也能直接写（见 `_adsense_from_txtZMLM88`），而且 txt 优先。
    """
    tag = "EN" if str(lang).lower().startswith("en") else "ZH"
    client = (_env("ZMLM88_ADSENSE_%s_CLIENT" % tag, "") or _env("ZMLM88_ADSENSE_CLIENT", "")).strip()
    unit = (_env("ZMLM88_ADSENSE_%s_SLOT" % tag, "") or _env("ZMLM88_ADSENSE_SLOT", "")).strip()
    ok = bool(re.match(r"^ca-pub-\d+$", client) and unit)
    return {"client": client, "slot": unit, "enabled": ok, "from": "env" if ok else ""}


def _adsense_from_txtZMLM88(items: list, lang: str) -> dict:
    """txt 里写 `provider = adsense` + `client` + `unit` 的那条，就是通栏交给 Google。

    按界面语言分流：中文界面见中文那条、英文界面见英文那条（不写 `lang` 就两种界面都吃）。
    这样"国内看自家广告、国外看 Google"完全写在 gitee 那个 txt 里，不用改 .env。
    """
    want = str(lang or "").strip().lower()
    for it in items:
        if (it.get("provider") or "").lower() != "adsense":
            continue
        langs = it.get("langs") or []
        if langs and want not in langs:
            continue
        if "bottom" not in (it.get("slots") or SLOTS):
            continue
        client = str(it.get("client") or "").strip()
        unit = str(it.get("unit") or "").strip()
        if not (re.match(r"^ca-pub-\d+$", client) and unit):
            continue
        return {"client": client, "slot": unit, "enabled": True, "from": "txt",
                "url": it.get("url", ""), "title": it.get("title", "")}
    return {"client": "", "slot": "", "enabled": False, "from": ""}


def _pick_for(items: list, bucket: int):
    """按 weight 轮播挑一条。"""
    if not items:
        return None
    total = sum(max(1, i.get("weight") or 1) for i in items)
    pos = bucket % total
    acc = 0
    for it in items:
        acc += max(1, it.get("weight") or 1)
        if pos < acc:
            return it
    return items[0]


def _percent_zmlm88(item: dict):
    """这条广告占多少比例的客户端（0–100）。`percent = 80` 读作"八成客户端看到它"。

    写 80% 也认；不写返回 None（走 weight 轮播的老规矩）。
    """
    for k in ("percent", "pct", "share", "ratio"):
        raw = str(item.get(k) or "").strip()
        if not raw:
            continue
        raw = raw.replace("%", "").replace("％", "").strip()
        try:
            return max(0.0, min(float(raw), 100.0))
        except ValueError:
            continue
    return None


def _client_bucketZMLM88(cid: str):
    """把"这台浏览器"的 id 摊成 0–99 的分桶。同一个 id 永远落同一格，刷新、重启都不变。

    [ZMLM88 独有实现 #5] 客户端分流分桶：crc32(稳定 id) % 100，配合 percent 让
    「八成看 A、两成看 B」在服务端无状态地落地，且同一台机器换语言也不换广告。
    """
    cid = str(cid or "").strip()
    if not cid:
        return None
    return zlib.crc32(cid.encode("utf-8")) % 100


def _pick_by_percentZMLM88(pool: list, bucket):
    """按 percent 切客户端：80 + 20 就是 0–79 看第一条、80–99 看第二条，一人只看一条。

    没写 percent 的广告当兜底（比例加起来不到 100 时，多出来的那部分分给它）。
    """
    marked = [i for i in pool if i.get("percent") is not None]
    if not marked:
        return None
    plain = [i for i in pool if i.get("percent") is None]
    b = 0 if bucket is None else bucket
    acc = 0.0
    for it in marked:
        acc += it["percent"]
        if b < acc:
            return it
    return plain[0] if plain else marked[-1]


def currentZMLM88(lang: str = "", cid: str = "") -> dict:
    """给 /api/ad 用：返回三个广告位各自该显示的那一条。

    lang：界面语言（zh / en）。txt 里写了 `lang = en` 的广告只在英文界面出现。
    cid ：这台浏览器的稳定 id，用来做 percent 分流（80% 的客户端看 A、20% 看 B）。
          没传就退回按时间片轮播的老办法。
    """
    cfg = _settings()
    startZMLM88()
    with _lock:
        items = list(_items)
        meta = dict(_meta)
    want = str(lang or "").strip().lower()
    spin = int(time.time() // max(30, cfg["refresh"]))
    bucket100 = _client_bucketZMLM88(cid)

    usable = [i for i in items
              if not i.get("langs") or not want or want in i["langs"]]
    # provider = adsense 的那几条不是卡片，是"通栏交给 Google"的开关，别当成普通广告挑出来
    usable = [i for i in usable if (i.get("provider") or "").lower() != "adsense"]
    ads = {}
    for slot in SLOTS:
        pool = [i for i in usable if slot in (i.get("slots") or SLOTS)]
        pick = _pick_by_percentZMLM88(pool, bucket100)          # 有 percent 就按客户端分流
        if pick is None:
            if slot == "corner":            # 右下角小卡优先挑"带图"的，图片卡比纯文字像样
                withimg = [i for i in pool if i.get("img")]
                if withimg:
                    pool = withimg
            pick = _pick_for(pool, spin)
        ads[slot] = pick
    # 远端写在 txt 里的最新版本号（可有多条，取最大的那个）
    versions = [str(i.get("version") or "").strip() for i in items]
    versions = [v for v in versions if v]
    latest = max(versions, key=version_key) if versions else ""
    # 通栏要不要交给 Google：txt 里写了就用 txt 的（按界面语言分流），没写再看 .env
    adsense = _adsense_from_txtZMLM88(items, want)
    if not adsense.get("enabled"):
        adsense = _adsenseZMLM88(want)
    return {
        "enabled": cfg["enabled"],
        "refresh": cfg["refresh"],
        "lang": want,
        "bucket": bucket100,
        "count": len(items),
        "updated_at": meta.get("updated_at", ""),
        "error": meta.get("error", ""),
        "source": meta.get("source", ""),
        "item": ads.get("top") or next((a for a in ads.values() if a), None),   # 老前端只认 item
        "ads": ads,
        "adsense": adsense,
        "latest": latest,
        "latest_url": (next((i["url"] for i in items if str(i.get("version") or "").strip() == latest), "")
                       if latest else ""),
    }
