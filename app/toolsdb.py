# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/toolsdb.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
# 作者：zmlm88 <zmlm88@126.com>
# ---------------------------------------------------------------------------
"""本地烧录程序登记表（SQLite）—— **只存 exe 的路径**，不碰表格里的数据。

表格（xlsx）仍然是记录的唯一主源，这里只回答一个问题：

    「这个品类的注入，该用哪个本地 exe？」

为什么需要它：往表里加一个新品类（比如 XuanYuan）时，代码里没有写死它的烧录工具，
注入就卡在「没有对应的烧录通道」。有了这张表，网页上把 exe 传一次、登记一次，
以后这个品类就能找到工具，不必改代码或手改 .env。

库文件：data\\tools.db（ZMLM88_TOOLS_DB 可改路径）
上传的 exe 落在：data\\tools\\<品类>\\<文件名>（ZMLM88_TOOLS_DIR 可改目录）

表结构
    flasher_tool      一品类一驱动一行，重新上传就覆盖 exe_path
    flasher_tool_log  谁在什么时候把路径换成了什么（内网追溯用，可选）

exe 的解析顺序（app.espflash / app.hisilicon / app.flasher 都按这个来）：
    SQLite 登记  →  环境变量 ZMLM88_*_TOOL_EXE  →  代码里的内置默认路径

    from app import toolsdb
    toolsdb.resolve_path("XuanYuan")          # 这个品类的 exe，登记过且文件在
    toolsdb.resolve_path(driver="esp")        # 乐鑫那一路登记的 exe
    toolsdb.save_exe("XuanYuan", "loader.exe", raw)   # 网页上传时调用

安全提醒：这张表登记的是「会被启动的本地程序」。默认只监听 127.0.0.1，
不对外网开放；上传后在网页上显示 sha256，方便核对是不是同一份文件。
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
from pathlib import Path

from .env import ROOT

# 通道类型：esp/hs/stm32 是厂商自己的 GUI 自动化；jlink 是命令行（JLink.exe + 临时 CommanderScript）；
# 其余一律 generic（只认「带固件路径启动」）
DRIVERS = ("esp", "hs", "stm32", "jlink", "generic")

# J-Link 的烧录参数：网页上「配置」按钮改的就是这几个，存进 flasher_tool.opts（JSON）
#   device  对应 -Device，必填（如 PY32F030x4）
#   usb / interface / speed / autoconnect / nogui / exitonerror 对应同名开关
JLINK_DEFAULTS = {
    "device": "",
    "usb": "0",
    "interface": "SWD",
    "speed": "auto",
    "autoconnect": 1,
    "nogui": 1,
    "exitonerror": 1,
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS flasher_tool (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  vendor       TEXT    NOT NULL,
  driver       TEXT    NOT NULL,
  exe_path     TEXT    NOT NULL,
  display_name TEXT    NOT NULL DEFAULT '',
  source       TEXT    NOT NULL DEFAULT 'uploaded',
  sha256       TEXT    NOT NULL DEFAULT '',
  size_bytes   INTEGER NOT NULL DEFAULT 0,
  enabled      INTEGER NOT NULL DEFAULT 1,
  updated_at   TEXT    NOT NULL,
  opts         TEXT    NOT NULL DEFAULT '{}',
  UNIQUE(vendor, driver)
);
CREATE TABLE IF NOT EXISTS flasher_tool_log (
  id       INTEGER PRIMARY KEY AUTOINCREMENT,
  vendor   TEXT NOT NULL,
  driver   TEXT NOT NULL,
  old_path TEXT NOT NULL DEFAULT '',
  new_path TEXT NOT NULL,
  sha256   TEXT NOT NULL DEFAULT '',
  at       TEXT NOT NULL,
  editor   TEXT NOT NULL DEFAULT ''
);
"""


# ------------------------------------------------------------------ 路径与连接

def db_path() -> Path:
    """库文件位置：默认 data\\tools.db，跟表格、备份放一起，整包搬走也还能用。"""
    raw = os.getenv("ZMLM88_TOOLS_DB") or "data/tools.db"
    p = Path(raw).expanduser()
    return p if p.is_absolute() else (ROOT / p)


def exe_dir() -> Path:
    """网页上传的 exe 存这里（按品类分子目录）。"""
    raw = os.getenv("ZMLM88_TOOLS_DIR") or "data/tools"
    p = Path(raw).expanduser()
    return p if p.is_absolute() else (ROOT / p)


def _conn() -> sqlite3.Connection:
    p = db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=8)
    conn.row_factory = sqlite3.Row
    return conn


def init() -> None:
    """建库建表。导入本模块不会自动建，交给调用方（app.main 启动时）显式调一次。"""
    with _conn() as conn:
        conn.executescript(_SCHEMA)
        # 老库没有 opts 列（1.6.x 建的）时补上，别让升级后第一次写配置就报 no such column
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(flasher_tool)")]
            if "opts" not in cols:
                conn.execute("ALTER TABLE flasher_tool ADD COLUMN opts TEXT NOT NULL DEFAULT '{}'")
        except Exception:
            pass
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        except Exception:
            pass


# ------------------------------------------------------------------ 小工具

def _now() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def safe_name(s: str, fallback: str = "tool") -> str:
    """品类名/文件名里的 Windows 非法字符换成下划线，空则给个默认。"""
    v = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(s or "")).strip(" .")
    return v[:64] or fallback


def guess_driver(vendor: str = "", chip: str = "", filename: str = "") -> str:
    """按文件名/品类名/芯片名猜通道：只用来给个默认值，网页上可以改。

    **文件名优先**：传上来的是 JLink.exe，那这个品类就该走命令行 J-Link 通道，
    跟品类叫不叫 XuanYuan 没关系（J-Link 是通用 SWD 调试器，什么芯片都能烧）。
    其余按品类/芯片判，口径跟 espflash.is_esp / hisilicon.is_hs / stm32prog.is_stm32 一致，
    但不 import 那几个模块（它们反过来要 import 本模块）。
    """
    if re.search(r"j[-_ ]?link(arm)?(\.exe)?$|jlink", str(filename or ""), re.I):
        return "jlink"
    v = f"{vendor or ''} {chip or ''}"
    if re.search(r"j[-_ ]?link", v, re.I):
        return "jlink"
    if re.search(r"乐鑫|espressif|(^|[^a-z])esp", v, re.I):
        return "esp"
    if re.search(r"海思|hisilicon|(^|[^a-z])ws\d|(^|[^a-z])hi\d", v, re.I):
        return "hs"
    if re.search(r"stm32|stm8|(^|[^a-z])st([^a-z]|$)", v, re.I):
        return "stm32"
    return "generic"


def abs_path(exe_path: str) -> Path:
    """登记时存的可能是相对路径，一律按项目根解析。"""
    p = Path(str(exe_path)).expanduser()
    return p if p.is_absolute() else (ROOT / p)


def _row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    p = abs_path(d.get("exe_path") or "")
    d["abs_path"] = str(p)
    d["opts"] = parse_opts(d.get("driver") or "", d.pop("opts", ""))
    try:
        d["exists"] = p.is_file()
        d["size_now"] = p.stat().st_size if p.is_file() else 0
    except Exception:
        d["exists"] = False
        d["size_now"] = 0
    d["enabled"] = bool(d.get("enabled"))
    return d


def parse_opts(driver: str, raw) -> dict:
    """把库里的 opts（JSON 文本）跟默认值合并；坏 JSON 就当没配，别把整条记录弄丢。"""
    base = dict(JLINK_DEFAULTS) if str(driver or "").lower() == "jlink" else {}
    if isinstance(raw, dict):
        base.update(raw)
        return base
    try:
        got = json.loads(raw or "{}")
        if isinstance(got, dict):
            base.update(got)
    except Exception:
        pass
    return base


# ------------------------------------------------------------------ 查询

def list_tools(only_enabled: bool = False) -> list[dict]:
    sql = "SELECT * FROM flasher_tool"
    if only_enabled:
        sql += " WHERE enabled=1"
    sql += " ORDER BY vendor COLLATE NOCASE, driver"
    try:
        with _conn() as conn:
            return [_row_to_dict(r) for r in conn.execute(sql).fetchall()]
    except Exception:
        return []


def get(vendor: str = "", driver: str = "") -> dict | None:
    """查一条登记。两个都给就精确命中；只给 driver 就取该通道任意一条。"""
    vendor = str(vendor or "").strip()
    driver = str(driver or "").strip().lower()
    if not vendor and not driver:
        return None
    where, args = [], []
    if vendor:
        where.append("vendor=? COLLATE NOCASE")
        args.append(vendor)
    if driver:
        where.append("driver=?")
        args.append(driver)
    sql = "SELECT * FROM flasher_tool WHERE enabled=1 AND " + " AND ".join(where)
    sql += " ORDER BY (sha256<>'') DESC, updated_at DESC LIMIT 1"
    try:
        with _conn() as conn:
            row = conn.execute(sql, args).fetchone()
            return _row_to_dict(row) if row else None
    except Exception:
        return None


def resolve_path(vendor: str = "", driver: str = "") -> Path | None:
    """登记过、而且文件确实在，才返回路径；否则 None（调用方继续往环境变量/默认值走）。"""
    hit = get(vendor, driver)
    if not hit or not hit.get("exists"):
        return None
    return Path(hit["abs_path"])


def register_path(vendor: str, exe_path: str, driver: str = "", source: str = "manual",
                  editor: str = "") -> dict:
    """登记一个已经在磁盘上的 exe（不复制文件），比如指到 sdk\\ 下那份。"""
    vendor = str(vendor or "").strip()
    if not vendor:
        raise ValueError("缺少品类名")
    path_s = str(exe_path or "").strip()
    if not path_s:
        raise ValueError("缺少 exe 路径")
    driver = (driver or guess_driver(vendor, filename=path_s)).strip().lower()
    if driver not in DRIVERS:
        raise ValueError(f"不认识的通道类型：{driver}（只能是 {'/'.join(DRIVERS)}）")
    p = abs_path(path_s)
    if not p.is_file():
        raise ValueError(f"这个路径下没有文件：{p}")
    return _write(vendor, driver, p, source=source, editor=editor)


def save_exe(vendor: str, filename: str, raw: bytes, driver: str = "", editor: str = "") -> dict:
    """网页上传：把 exe 字节落到 data\\tools\\<品类>\\ 下，再登记它的路径。"""
    vendor = str(vendor or "").strip()
    if not vendor:
        raise ValueError("缺少品类名")
    name = safe_name(Path(str(filename or "")).name or "tool.exe", "tool.exe")
    if Path(name).suffix.lower() not in (".exe", ".bat", ".cmd", ".com"):
        raise ValueError(f"只能传可执行文件（.exe/.bat/.cmd/.com），这个是：{Path(name).suffix or '（无后缀）'}")
    if not raw:
        raise ValueError("文件是空的")
    driver = (driver or guess_driver(vendor, filename=name)).strip().lower()
    if driver not in DRIVERS:
        raise ValueError(f"不认识的通道类型：{driver}（只能是 {'/'.join(DRIVERS)}）")
    target = exe_dir() / safe_name(vendor) / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    return _write(vendor, driver, target, source="uploaded", editor=editor)


def _write(vendor: str, driver: str, target: Path, source: str, editor: str) -> dict:
    """落库：同品类同通道只留一行，老的路径记进 flasher_tool_log。"""
    init()
    try:
        rel = target.resolve().relative_to(ROOT.resolve()).as_posix()
    except Exception:
        rel = str(target.resolve())
    sha = ""
    size = 0
    try:
        size = target.stat().st_size
        h = hashlib.sha256()
        with target.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        sha = h.hexdigest()
    except Exception:
        pass
    now = _now()
    with _conn() as conn:
        old = conn.execute("SELECT exe_path FROM flasher_tool WHERE vendor=? COLLATE NOCASE AND driver=?",
                           (vendor, driver)).fetchone()
        old_path = (old["exe_path"] if old else "") or ""
        conn.execute(
            "INSERT INTO flasher_tool (vendor, driver, exe_path, display_name, source, sha256,"
            " size_bytes, enabled, updated_at) VALUES (?,?,?,?,?,?,?,1,?)"
            " ON CONFLICT(vendor, driver) DO UPDATE SET exe_path=excluded.exe_path,"
            " display_name=excluded.display_name, source=excluded.source, sha256=excluded.sha256,"
            " size_bytes=excluded.size_bytes, enabled=1, updated_at=excluded.updated_at",
            (vendor, driver, rel, target.name, source, sha, size, now))
        conn.execute(
            "INSERT INTO flasher_tool_log (vendor, driver, old_path, new_path, sha256, at, editor)"
            " VALUES (?,?,?,?,?,?,?)",
            (vendor, driver, old_path, rel, sha, now, str(editor or "")))
    return get(vendor, driver) or {}


def set_opts(vendor: str, opts: dict, driver: str = "", editor: str = "") -> dict:
    """存这个品类的运行参数（目前只有 J-Link 用：-Device / -If / -Speed …）。

    只存参数，不动 exe 路径；登记的通道不是 jlink 就拒绝 —— 参数是通道私有的，别混着写。
    """
    vendor = str(vendor or "").strip()
    if not vendor:
        raise ValueError("缺少品类名")
    hit = get(vendor, driver)
    if not hit:
        raise ValueError("这个品类还没登记烧录程序，先传 exe 再配参数")
    drv = str(hit.get("driver") or "")
    if drv != "jlink":
        raise ValueError(f"只有 J-Link 通道需要这些参数，当前通道是 {drv}")
    clean = dict(JLINK_DEFAULTS)
    for k in clean:
        if k in (opts or {}):
            clean[k] = opts[k]
    clean["device"] = str(clean.get("device") or "").strip()
    clean["usb"] = str(clean.get("usb") or "0").strip() or "0"
    clean["interface"] = str(clean.get("interface") or "SWD").strip() or "SWD"
    clean["speed"] = str(clean.get("speed") or "auto").strip() or "auto"
    for k in ("autoconnect", "nogui", "exitonerror"):
        clean[k] = 1 if clean.get(k) in (1, "1", True, "true", "on") else 0
    now = _now()
    with _conn() as conn:
        conn.execute("UPDATE flasher_tool SET opts=?, updated_at=? WHERE vendor=? COLLATE NOCASE AND driver=?",
                     (json.dumps(clean, ensure_ascii=False), now, vendor, str(hit.get("driver"))))
        conn.execute("INSERT INTO flasher_tool_log (vendor, driver, old_path, new_path, sha256, at, editor)"
                     " VALUES (?,?,?,?,?,?,?)",
                     (vendor, str(hit.get("driver")), str(hit.get("exe_path") or ""),
                      "opts:" + json.dumps(clean, ensure_ascii=False), "", now, str(editor or "")))
    return get(vendor, str(hit.get("driver"))) or {}


def remove(vendor: str, driver: str = "", purge_files: bool = False) -> bool:
    """取消登记。

    默认不删 exe 文件（避免误伤 sdk\\ 下的原装工具、也别动 Program Files 里的安装）。
    整个品类从表里删掉时传 purge_files=True：只清 data\\tools\\<品类>\\ 这个上传目录，
    登记指向别处的（比如 C:\\Program Files\\...）一律不动。
    """
    vendor = str(vendor or "").strip()
    driver = str(driver or "").strip().lower()
    if not vendor:
        return False
    sql = "DELETE FROM flasher_tool WHERE vendor=? COLLATE NOCASE"
    args: list = [vendor]
    if driver:
        sql += " AND driver=?"
        args.append(driver)
    hit = False
    try:
        with _conn() as conn:
            cur = conn.execute(sql, args)
            hit = cur.rowcount > 0
    except Exception:
        return False
    if purge_files and not driver:
        try:
            import shutil
            folder = exe_dir() / safe_name(vendor)
            folder.resolve().relative_to(exe_dir().resolve())      # 只在 data\tools\ 里面才删
            if folder.is_dir():
                shutil.rmtree(folder, ignore_errors=True)
        except Exception:
            pass
    return hit


def rename(old: str, new: str, editor: str = "") -> dict:
    """品类改名：登记表跟着改，上传的 exe 目录也搬过去。

    表里改个品类名是个普通单元格编辑，但登记表是按品类名存的 —— 不跟着改，配置就变成了孤儿
    （新名字查不到，老名字还占着一行）。这里把路径一起搬，指向 Program Files 那种外部路径的
    只改名字，不动文件。
    """
    old = str(old or "").strip()
    new = str(new or "").strip()
    if not old or not new or old.lower() == new.lower():
        return {}
    init()
    with _conn() as conn:
        row = conn.execute("SELECT * FROM flasher_tool WHERE vendor=? COLLATE NOCASE", (old,)).fetchone()
        if not row:
            return {}
        if conn.execute("SELECT id FROM flasher_tool WHERE vendor=? COLLATE NOCASE", (new,)).fetchone():
            return {}          # 新名字已经登记过，别覆盖别人的配置
        exe_path = str(row["exe_path"] or "")
        old_folder = (exe_dir() / safe_name(old)).resolve()
        try:
            p = abs_path(exe_path)
            inside = p.resolve().is_relative_to(old_folder)
        except Exception:
            inside = False
        new_path = exe_path
        if inside:
            new_folder = exe_dir() / safe_name(new)
            try:
                if new_folder.exists():
                    new_folder = exe_dir() / (safe_name(new) + "_" + _now().replace(":", "").replace(" ", "-"))
                old_folder.rename(new_folder)
                target = new_folder / p.name
                try:
                    new_path = target.resolve().relative_to(ROOT.resolve()).as_posix()
                except Exception:
                    new_path = str(target)
            except Exception:
                new_path = exe_path
        now = _now()
        conn.execute("UPDATE flasher_tool SET vendor=?, exe_path=?, updated_at=? WHERE id=?",
                     (new, new_path, now, row["id"]))
        conn.execute("UPDATE flasher_tool_log SET vendor=? WHERE vendor=? COLLATE NOCASE", (new, old))
        conn.execute("INSERT INTO flasher_tool_log (vendor, driver, old_path, new_path, sha256, at, editor)"
                     " VALUES (?,?,?,?,?,?,?)",
                     (new, str(row["driver"]), exe_path, new_path, str(row["sha256"] or ""), now,
                      str(editor or "") + " (rename)"))
    return get(new) or {}
