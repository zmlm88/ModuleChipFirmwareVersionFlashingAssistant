# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/main.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
# ---------------------------------------------------------------------------
"""ZMLM88 软件记录 · 单机版后端

一个 FastAPI 进程干完所有事：读写 xlsx（保留合并单元格与样式，保存前自动备份），
以及在同一个进程里调 app.flasher 把文件填进各厂商烧录工具 —— 不需要 nginx、
不需要单独的烧录 Agent、不需要连服务器。

运行：.venv\\Scripts\\python -m app.serve        （或直接双击 start.bat）
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from copy import copy
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from openpyxl import load_workbook
from openpyxl.cell.cell import Cell, MergedCell
from openpyxl.styles import Alignment, Border, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import coordinate_to_tuple

from . import adslot
from . import espflash
from . import flasher
from . import toolsdb
from .env import ROOT, build_id, fingerprint, signature

DATA_DIR = Path(os.getenv("ZMLM88_DATA_DIR", str(ROOT / "data")))
DEFAULT_XLSX_NAME = "zmlm88-software-records.xlsx"
XLSX = Path(os.getenv("ZMLM88_XLSX") or (DATA_DIR / DEFAULT_XLSX_NAME))
if not XLSX.exists():
    # 兜底：data 目录里只有一个 xlsx 就直接用它（兼容自定义/中文文件名）
    others = sorted(p for p in DATA_DIR.glob("*.xlsx") if not p.name.startswith("~$"))
    if len(others) == 1:
        XLSX = others[0]
SHEET = os.getenv("ZMLM88_SHEET", "")            # 留空 = 取第一个工作表
APP_VERSION = "1.7.9"                              # 发布版本，与 README 的 Version 一行保持一致
PASSWORD = os.getenv("ZMLM88_PASSWORD", "")      # 非空 = 启用 HTTP Basic 认证
USER_NAME = os.getenv("ZMLM88_USER", "zmlm88")
BACKUP_KEEP = int(os.getenv("ZMLM88_BACKUP_KEEP", "3"))

BACKUP_DIR = DATA_DIR / "backups"
LOG_DIR = ROOT / "logs"
STATE_FILE = DATA_DIR / ".state.json"

# 烧录（编程器注入）相关
JOBS_FILE = DATA_DIR / ".flash-jobs.json"
JOBS_KEEP = int(os.getenv("ZMLM88_JOBS_KEEP", "300"))

# 网页「附件」列上传的固件：本机就是烧录软件的 hex 目录，传完直接能载入
HEX_DIR = flasher.HEX_DIR                    # 默认 <项目根>/data/firmware，可由 .env 里的相对路径改

# 本机小工具：串口助手（网页「串口工具」按钮用，路径都相对项目根）
#   英文界面开 hterm（英文界面）；中文界面开 scomm（中文界面），scomm 不在就退回 hterm
SERIAL_REL = Path("sdk") / "hterm088-windows" / "hterm.exe"
SERIAL_REL_ZH = Path("sdk") / "scomm" / "scomm.exe"
# 中文界面用哪个串口工具：scomm（中文界面，右侧带 JT808 面板）/ hterm（英文界面，干净）
# scomm 自己限死了最小宽度 465，右边那块 JT808 面板再怎么缩也裁不掉，嫌它碍事就把这里改成 hterm
SERIAL_ZH_MODE = (os.getenv("ZMLM88_SERIAL_ZH", "scomm") or "scomm").strip().lower()
# 点按钮是两次请求并发进来时，别两边都判定「没开」各起一个进程
_SERIAL_LOCK = threading.Lock()
# 刚起过进程的时间戳：同一个动作被浏览器重放两次时，第二次直接当「已开着」，不再起
_SERIAL_LAST_LAUNCH = {"t": 0.0, "pid": 0}
_SERIAL_LAUNCH_GAP = 1.5          # 秒；短于这个间隔的重复启动一律当误触
HEX_SUFFIX = {
    ".hex", ".hex16", ".bin", ".mot", ".s19", ".srec", ".elf", ".img",
    # 华为海思 BurnTool 的文件过滤是 Burn Files(*.hbin *.hnv *.bin *.fwpkg)，这里跟着放开
    ".fwpkg", ".hbin", ".hnv",
    ".xwcfg", ".cfg", ".zip", ".7z", ".rar", ".txt", ".pdf",
}
JOB_STATUS = ("pending", "running", "ok", "failed", "canceled")  # 任务状态全集（前端也按这套显示）
# 单机模式没有 Agent，也就没有「多台烧录机抢任务」这回事，但同一条任务不能同时跑两次，
# 所以同一时间只允许一条任务在跑（见 api_flash_create）。

# 文件名里不能出现的字符（Windows 规则），附件按「芯片 + 编译烧录文件 + 时间」改名时用
_BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
# 「编译烧录文件」那格常把扩展名一起写了，起名时先摘掉，最后统一补回附件的真实后缀
_KNOWN_EXT = re.compile(r"\.(hex|hex16|bin|mot|s19|srec|elf|img|xwcfg|cfg|zip|7z|rar|fwpkg|hbin|hnv)$", re.I)


def _clean_part(text, limit: int) -> str:
    """文件名的一段：非法字符换 _、空白合并、去掉首尾的点和空格、截断。"""
    s = _BAD_NAME.sub("_", str(text or "")).replace("\r", " ").replace("\n", " ")
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:limit].rstrip(" .")


def _time_stamp(value) -> str:
    """「时间」那一格 → 文件名里能用的 20261208-073045。

    Windows 文件名不能带冒号，所以日期和时间用 - 连；只到分钟/只到日期的老数据也能凑出来。
    """
    if isinstance(value, dt.datetime):
        value = value.strftime("%Y-%m-%d %H:%M:%S")
    elif isinstance(value, dt.date):
        value = value.isoformat()
    d = re.sub(r"\D", "", str(value or ""))
    if len(d) >= 14:
        return f"{d[0:8]}-{d[8:14]}"
    if len(d) >= 12:                      # 只到分钟：补 00 秒
        return f"{d[0:8]}-{d[8:12]}00"
    if len(d) >= 8:
        return f"{d[0:8]}-000000"
    return ""


def _hex_parts(note, chip, when, orig_name: str) -> tuple[str, str]:
    """附件名拆成 (前缀, 扩展名)。

    新名字 = 芯片_编译烧录文件_20261208-073045 + 原后缀，例如
    `WS63_xf_at-2.1.14-alpha_20261208-073045.fwpkg`。
    芯片或时间没填就退回老规矩（只按「编译烧录文件 / 镜像的注释」那格的名字），
    这样以前传上来的附件还能按老名字对上。
    """
    ext = Path(orig_name).suffix
    file_part = _clean_part(note, 100)
    chip_part = _clean_part(chip, 24)
    stamp = _time_stamp(when)
    if chip_part and stamp:
        stem_part = _KNOWN_EXT.sub("", file_part) or file_part or _clean_part(Path(orig_name).stem, 60)
        return f"{chip_part}_{stem_part}_{stamp}", ext
    return (file_part or orig_name), ext


def _hex_prefixZMLM88(note, chip) -> str:
    """比对用的前缀「芯片_文件_」：时间戳每次重传都会变，所以不参与比对。"""
    file_part = _clean_part(note, 100)
    chip_part = _clean_part(chip, 24)
    stem = _KNOWN_EXT.sub("", file_part)
    if chip_part and stem:
        return f"{chip_part}_{stem}_"
    if chip_part:
        return f"{chip_part}_"
    return file_part


def _hex_name_forZMLM88(note, orig_name: str, chip="", when="") -> str:
    """按这一行的「芯片 + 编译烧录文件 + 时间」给附件起名。

    名字里已经带了原后缀（表里常写成 xxx.hex）就不再重复加。
    三样都空着就保留原文件名。
    """
    prefix, ext = _hex_parts(note, chip, when, orig_name)
    if not prefix or prefix == orig_name:
        return orig_name
    if ext and prefix.lower().endswith(ext.lower()):
        return prefix
    return prefix + ext


_HEX_STAMP = re.compile(r"^\d{8}-\d{6}")


def _hex_mtime_stamp(p: Path) -> str:
    try:
        return dt.datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y%m%d-%H%M%S")
    except Exception:
        return ""


def _hex_free(target: Path) -> Path:
    """目标名被占了就加 -2、-3，别覆盖别人传的文件。"""
    if not target.exists():
        return target
    i = 2
    while True:
        cand = target.with_name(f"{target.stem}-{i}{target.suffix}")
        if not cand.exists():
            return cand
        i += 1


def _hex_rename_rowZMLM88(row: int, old_chip, old_note, new_chip, new_note, when) -> list[dict]:
    """芯片或「编译烧录文件」改了，就把这一行已有的附件跟着改名（时间戳、扩展名都不动）。

    认领规则跟网页 _hexForRow 一致：
      1) 名字以「旧芯片_旧文件_」开头，后面跟的是时间戳 —— 那是这张表以前给它起的名字；
      2) 名字干脆就是「旧文件名」本身 —— 老规矩（只按注释起名）传上来的那种。
    只认这两种，不去动 firmware 目录里其他文件。
    """
    old_prefix = _hex_prefixZMLM88(old_note, old_chip)
    new_prefix = _hex_prefixZMLM88(new_note, new_chip)
    old_stem = _KNOWN_EXT.sub("", _clean_part(old_note, 100))
    if not new_prefix or not HEX_DIR.exists():
        return []
    if new_prefix == old_prefix:
        return []                     # 名字没变（比如只是重打了一遍同样的字），别去动文件
    stamp = _time_stamp(when)
    out: list[dict] = []
    for p in sorted(HEX_DIR.iterdir()):
        if not p.is_file():
            continue
        stem = p.stem
        low = stem.lower()
        rest = None
        if old_prefix and low.startswith(old_prefix.lower()):
            tail = stem[len(old_prefix):]
            if _HEX_STAMP.match(tail):
                rest = tail
        if rest is None and old_stem and low == old_stem.lower():
            rest = stamp or _hex_mtime_stamp(p)
        if rest is None:
            continue
        new_name = new_prefix + rest + p.suffix
        if new_name == p.name:
            continue
        target = _hex_free(HEX_DIR / new_name)
        try:
            p.rename(target)
        except Exception:
            continue
        out.append({"row": row, "from": p.name, "to": target.name})
    return out

LOCK = threading.RLock()
_AUDIT_LOCK = threading.Lock()          # 只护审计文件那一行一写的哈希链
NUM_INT = re.compile(r"-?\d+")
NUM_FLOAT = re.compile(r"-?\d+\.\d+")

app = FastAPI(title="zmlm88@126.com", docs_url=None, redoc_url=None)


# ---------------------------------------------------------------- 基础工具

def _state_meta() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text("utf-8"))
        except Exception:
            pass
    return {"revision": 0, "updated_at": None, "updated_by": None}


def _write_meta(meta: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(meta, ensure_ascii=False), "utf-8")


def _hex_dir_ready() -> None:
    """确保附件目录（= 烧录软件的 hex 目录）存在。建不了也不拦启动，上传时还会再试一次。"""
    try:
        HEX_DIR.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass


_hex_dir_ready()


def _bump_metaZMLM88(editor: str, saved_at: str) -> dict:
    meta = _state_meta()
    meta["revision"] = int(meta.get("revision", 0)) + 1
    meta["updated_at"] = saved_at
    meta["updated_by"] = editor
    _write_meta(meta)
    return meta


def _auditZMLM88(obj: dict) -> None:
    """审计流水：一行一条 JSON，行尾带哈希链 `sig`。

    sig = sha256(上一行的 sig + 本行内容)[:16]，第一条从构建指纹起链。
    这样任何一行被删、被改、被插队，后面的 sig 就全对不上 —— 表是怎么变成现在这样的，
    事后能一条不落地验回去。改链函数的都请连带改 private/probe 的校验摘要。

    [ZMLM88 独有实现 #1] 审计哈希链：从构建指纹起链、逐行串接，删/改/插任何一行都会断链。
    """
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        path = LOG_DIR / "edits.jsonl"
        with _AUDIT_LOCK:
            prev = ""
            if path.exists() and path.stat().st_size:
                with path.open("rb") as fh:                 # 只读最后一行，日志再长也不拖慢
                    fh.seek(max(0, path.stat().st_size - 4096))
                    tail = fh.read().decode("utf-8", "replace").strip().splitlines()
                if tail:
                    try:
                        prev = json.loads(tail[-1]).get("sig") or ""
                    except Exception:
                        prev = ""
            if not prev:
                prev = "zmlm88:" + build_id()
            body = dict(obj)
            body["sig"] = hashlib.sha256(
                (prev + json.dumps(obj, ensure_ascii=False, sort_keys=True)).encode()
            ).hexdigest()[:16]
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(body, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _open_wbZMLM88():
    if not XLSX.exists():
        raise HTTPException(500, f"数据文件不存在：{XLSX}")
    return load_workbook(XLSX)


def _pick_sheetZMLM88(wb):
    if SHEET and SHEET in wb.sheetnames:
        return wb[SHEET]
    return wb.worksheets[0]


def _backup_onceZMLM88() -> Path | None:
    if not XLSX.exists():
        return None
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = BACKUP_DIR / f"{XLSX.stem}_{stamp}.xlsx"
    n = 1
    while dst.exists():
        n += 1
        dst = BACKUP_DIR / f"{XLSX.stem}_{stamp}_{n}.xlsx"
    shutil.copy2(XLSX, dst)
    files = sorted(BACKUP_DIR.glob("*.xlsx"), key=lambda p: p.stat().st_mtime)
    for old in files[:-BACKUP_KEEP]:
        try:
            old.unlink()
        except Exception:
            pass
    return dst


ROW_PT = 27.0            # 网页上的 36px 行高，换算成 Excel 是 27 磅
ROW_PT_FOOT = 26.0       # 表底页脚那一行（单行字时的矮版）
ROW_PT_FOOT_2 = 41.0     # 页脚两行字时的高版：26 磅装不下两行，字会被压扁（原表就是 40.8）
ROW_PT_GAP = 15.0        # 段间空行：矮一点，段落之间才有「空一段」的感觉
THIN_LINE = Side(style="thin")   # 跟原表一致的细黑线（不给颜色，Excel 用自动色）
NO_BORDER = Border()


def _has_border(cell) -> bool:
    b = cell.border
    return b is not None and any(s is not None and s.style
                                 for s in (b.left, b.right, b.top, b.bottom))


def _clear_border(cell) -> None:
    """清掉一格的边框。合并区里每一格都要清，只清左上角的那格没用 ——
    openpyxl 保存时会用右下角格子的右边/下边把左上角重新补上。"""
    if cell is not None and _has_border(cell):
        cell.border = NO_BORDER


def _frame_range(ws, rng) -> None:
    """给一个合并区描一圈完整细框（只画外沿，不画内部横竖线）。"""
    for r in range(rng.min_row, rng.max_row + 1):
        for c in range(rng.min_col, rng.max_col + 1):
            cell = ws._cells.get((r, c)) or ws.cell(row=r, column=c)
            cell.border = Border(
                left=THIN_LINE if c == rng.min_col else Side(),
                right=THIN_LINE if c == rng.max_col else Side(),
                top=THIN_LINE if r == rng.min_row else Side(),
                bottom=THIN_LINE if r == rng.max_row else Side())


def _fill_border(cell) -> None:
    if cell is not None and not _has_border(cell):
        cell.border = Border(left=THIN_LINE, right=THIN_LINE, top=THIN_LINE, bottom=THIN_LINE)


def _blank_bands(ws, groups: list[dict]) -> list[tuple[int, int]]:
    """段与段之间、最后一段与页脚之间的空白带（行区间）。"""
    bands: list[tuple[int, int]] = []
    for i in range(len(groups) - 1):
        r1 = groups[i]["last_row"] + 1
        r2 = (groups[i + 1]["header_row"] or groups[i + 1]["first_row"]) - 1
        if r2 >= r1:
            bands.append((r1, r2))
    if groups:
        last = groups[-1]["last_row"]
        foot = [row["row"] for row in _footer_rowsZMLM88(ws, groups) if not row["empty"]]
        end = (min(foot) - 1) if foot else (ws.max_row or last)
        if end > last:
            bands.append((last + 1, end))
    return bands


def _foot_height(ws, r: int) -> float:
    """页脚行按文字行数给高度：两行字塞进 26 磅会被压扁，Excel 里看着跟网页不一样。
    中英双语的页脚会有四行，每多一行再加 15 磅，别让最后两行被裁掉。"""
    lines = 1
    for c in range(1, (ws.max_column or 1) + 1):
        cell = ws._cells.get((r, c))
        v = getattr(cell, "value", None) if cell is not None else None
        if isinstance(v, str) and v:
            lines = max(lines, v.count("\n") + 1)
    if lines <= 1:
        return ROW_PT_FOOT
    return ROW_PT_FOOT_2 + (lines - 2) * 15.0


def _normalize_lookZMLM88(ws) -> None:
    """保存前把版面收一遍，保证 Excel 里打开跟网页上看到的接近。

    ① 行号列 A 里插行时补出来的空格子清掉（不然 Excel 最左边会冒出一串小方块）；
    ② 表尾空行收成固定 3 行（挪段/删行之后可能堆到 6 行，网页上就是多出来三条空白）；
    ③ 段间空白带统一「干净样子」：不染底、不居中 —— 挪段时抄上来的黄底会在这留一条黄印；
    ④ 行高：数据行 27 磅，空白带 15 磅（跟网页上那几条细空行一个观感），页脚按行数给高度；
    ⑤ 时间列宽度不足 19.5 字符时加宽（窄了 Excel 只显示 ####）；
    ⑥ 边框：数据区、页脚、以及段间空白带这类合并区，都描一圈细黑线；合并区只描外沿
       —— 合并格里除左上角以外的格子也要一起描，不然 openpyxl 存盘时只用右下角格子的
       右边/下边去补左上角，看上去就是半截残框。
    只动版式，不动值和合并区，出错也不该挡住保存。
    """
    try:
        groups = _parse_groupsZMLM88(ws)
        if not groups:
            return
        _purge_empty_cells(ws, 2)

        last = groups[-1]["last_row"]                 # 先把表尾那摞空行收成 3 行
        end = ws.max_row or last
        blanks = 0
        r = last + 1
        while r <= end and _row_is_blank(ws, r):
            blanks += 1
            r += 1
        for _ in range(max(0, blanks - SPACER_ROWS)):
            _delete_row_shift_merges(ws, last + SPACER_ROWS + 1)
        if blanks > SPACER_ROWS:
            groups = _parse_groupsZMLM88(ws)

        _merge_blank_bands(ws)          # 段间空白带重新并回 B..最后一列（历史上被并成 C:E 的顺手修好）
        _merge_tail_band(ws)            # 最后一段和页脚之间那条空白带也并成一块
        for rng in list(ws.merged_cells.ranges):   # 单格「合并区」没有意义，清掉
            if rng.min_row == rng.max_row and rng.min_col == rng.max_col:
                _unmerge_tolerant(ws, rng.min_row, rng.min_col, rng.max_row, rng.max_col)
        groups = _parse_groupsZMLM88(ws)

        foot_rows = {row["row"] for row in _footer_rowsZMLM88(ws, groups) if not row["empty"]}
        block_rows: dict[int, dict] = {}
        for g in groups:
            if g["header_row"]:
                block_rows[g["header_row"]] = g
            for r in range(g["first_row"], g["last_row"] + 1):
                block_rows[r] = g

        first_row = min(block_rows) if block_rows else 1
        last_row = max([g["last_row"] for g in groups] + list(foot_rows) or [1])
        c1_all = min(g["label_col"] for g in groups)
        c2_all = max([col["c"] for g in groups for col in g["columns"]] + [c1_all])
        # 标题条（合并区）也在表格里，行高和边框一起管，否则最上面那条黄的没有框，看着像「边框不全」
        top_row = min([first_row] + [rng.min_row for rng in ws.merged_cells.ranges
                                     if rng.max_row <= last_row and rng.min_col >= c1_all] or [first_row])

        gap_rows: set[int] = set()                    # 段间 / 表尾空白带：矮一点，且不染底
        for (b1, b2) in _blank_bands(ws, groups):
            for r in range(b1, b2 + 1):
                gap_rows.add(r)
                for c in range(c1_all, c2_all + 1):
                    cell = ws._cells.get((r, c))
                    if cell is None or isinstance(cell, MergedCell):
                        continue
                    if cell.fill is not None and cell.fill.fill_type:
                        cell.fill = PatternFill(fill_type=None)
                    al = cell.alignment
                    if al is not None and (al.horizontal or al.vertical or al.wrap_text):
                        cell.alignment = Alignment(horizontal=None, vertical=None, wrap_text=False)

        for r in range(top_row, last_row + 1):
            if r in foot_rows:
                ws.row_dimensions[r].height = _foot_height(ws, r)
            elif r in gap_rows:
                ws.row_dimensions[r].height = ROW_PT_GAP
            else:
                ws.row_dimensions[r].height = ROW_PT

        for g in groups:
            for col in g["columns"]:
                if col["key"] != "time":
                    continue
                letter = get_column_letter(col["c"])
                dim = ws.column_dimensions.get(letter)
                if dim is None:
                    dim = ws.column_dimensions[letter]
                if not dim.width or dim.width < 19:
                    dim.width = 19.5

        # ⑧ 四个数据列统一「底端靠左」：芯片 / 编译烧录文件 / 备注 / 时间（表头一起）
        #    认列靠表头文字，中英文都认（Chip / Firmware file / Remarks / Time）；
        #    数字格（备注里的 111 这种）本来 Excel 会靠右，这里一并拉回左边；
        #    合并格里除左上角外的格子是只读的 MergedCell，跳过。
        for g in groups:
            for col in g["columns"]:
                if col["key"] not in ("mcu", "file", "note", "time"):
                    continue
                rows = ([g["header_row"]] if g.get("header_row") else []) + \
                       list(range(g["first_row"], g["last_row"] + 1))
                for r in rows:
                    cell = ws._cells.get((r, col["c"]))
                    if cell is None or isinstance(cell, MergedCell):
                        continue
                    cell.alignment = Alignment(horizontal="left", vertical="bottom")

        for cell in list(getattr(ws, "_cells", {}).values()):      # ⑦ 时间格显示到秒（旧表是 hh:mm，存盘时统一升级）
            if isinstance(cell, MergedCell) or not isinstance(cell.value, dt.datetime):
                continue
            fmt = _norm_txtZMLM88(cell.number_format).lower()
            if "s" not in fmt or ":" not in fmt:
                cell.number_format = "yyyy-mm-dd hh:mm:ss"
        merged = {(r, c)
                  for rng in ws.merged_cells.ranges
                  for r in range(rng.min_row, rng.max_row + 1)
                  for c in range(rng.min_col, rng.max_col + 1)}

        for cell in list(getattr(ws, "_cells", {}).values()):      # 先整张表清干净，含合并区里的格子
            _clear_border(cell)
        for rng in ws.merged_cells.ranges:                          # 合并区一律描一圈外沿（标题条、段间空白带、页脚都算）
            if rng.max_row <= last_row:
                _frame_range(ws, rng)
        for r in range(top_row, last_row + 1):                    # 其余格子补满四边（空格子也建出来，否则表格里缺线）
            for c in range(c1_all, c2_all + 1):
                if (r, c) in merged:
                    continue
                cell = ws._cells.get((r, c)) or ws.cell(row=r, column=c)
                _fill_border(cell)
    except Exception:
        pass


def _save_wbZMLM88(wb) -> None:
    """原子落盘：先写临时文件再替换，避免写一半导致文件损坏。

    落盘前顺手把作者属性写成 zmlm88 与本份构建指纹：表格被拷来拷去，docProps 里
    始终留着来源（Excel「文件 → 信息」能看到），也是原版追溯的一处凭据。
    """
    try:
        _normalize_lookZMLM88(_pick_sheetZMLM88(wb))
    except Exception:
        pass
    try:
        props = wb.properties
        props.creator = "zmlm88"
        props.lastModifiedBy = f"{fingerprint()}"
        props.title = "zmlm88 软件记录"
        props.subject = f"ModuleChipFirmwareVersionFlashingAssistant v{APP_VERSION}"
        props.description = (f"zmlm88 build {build_id()} · sig {signature()} · "
                             f"{XLSX.name}")
        props.keywords = "zmlm88;firmware-record;flashing-assistant"
        # [ZMLM88 独有实现 #2] 每次存盘把作者 + 构建指纹 + 签名写进 xlsx 文件属性，
        # 表被拷走、改名、换个工具另存，来源信息仍然跟着文件走。
    except Exception:
        pass
    tmp = XLSX.with_name(XLSX.stem + ".saving.xlsx")
    try:
        wb.save(tmp)
        wb.close()
        os.replace(tmp, XLSX)
    except PermissionError:
        try:                                          # 临时文件别留：data 里多出个 xlsx 会扰乱默认文件识别
            tmp.unlink()
        except Exception:
            pass
        raise HTTPException(423, "文件被占用（可能正被 Excel 打开），请关闭后重试")
    except Exception as exc:
        try:
            tmp.unlink()
        except Exception:
            pass
        raise HTTPException(500, f"保存失败：{exc}")


def _coerceZMLM88(new, old):
    """按原单元格类型决定写入数字还是文本，避免「61」被写成文本。"""
    if new is None:
        return None
    s = str(new)
    if s.strip() == "":
        return None
    if isinstance(old, bool):
        return s
    t = s.strip()
    if isinstance(old, (int, float)):
        if NUM_INT.fullmatch(t):
            return int(t)
        if NUM_FLOAT.fullmatch(t):
            return float(t)
        return s
    if old is None and NUM_INT.fullmatch(t) and not t.startswith("0") and len(t) <= 15:
        return int(t)
    if old is None and NUM_FLOAT.fullmatch(t):
        return float(t)
    return s


DATE_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$")


def _date_fmt(fmt) -> bool:
    """这个单元格是不是日期格式（yyyy-mm-dd / yyyy/m/d 之类）。"""
    f = _norm_txtZMLM88(fmt).lower()
    return "yy" in f and "m" in f and "d" in f


def _as_date(text: str):
    """'2026-12-05' → date；'2026-12-05 20:07' → datetime（精确到分钟）。"""
    m = DATE_RE.match(text.strip())
    if not m:
        return None
    try:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if m.group(4) is None:
            return dt.date(y, mo, d)
        return dt.datetime(y, mo, d, int(m.group(4)), int(m.group(5)), int(m.group(6) or 0))
    except ValueError:
        return None


def _want_time_fmtZMLM88(fmt) -> str | None:
    """「时间」列该用什么格式：一律精确到秒（原来只有日期、或只到分钟的都要补上 :ss）。

    已经是带秒的格式就返回 None（不动用户自己设的样式）。
    """
    f = _norm_txtZMLM88(fmt).lower()
    if "s" in f:
        return None
    return "yyyy-mm-dd hh:mm:ss"


def _mergesZMLM88(ws) -> list[tuple[int, int, int, int]]:
    return [(r.min_row, r.min_col, r.max_row, r.max_col) for r in ws.merged_cells.ranges]


def _anchorZMLM88(merges, r: int, c: int) -> tuple[int, int]:
    for (r1, c1, r2, c2) in merges:
        if r1 <= r <= r2 and c1 <= c <= c2:
            return r1, c1
    return r, c


def _serZMLM88(v):
    if v is None:
        return None
    if isinstance(v, dt.datetime):
        if (v.hour, v.minute, v.second) == (0, 0, 0):
            return v.date().isoformat()      # 只填了日期时别显示 00:00:00
        return v.strftime("%Y-%m-%d %H:%M:%S")    # 精确到秒（秒为 0 也显示 :00）
    if isinstance(v, dt.date):
        return v.isoformat()          # date 没有 sep 参数
    if isinstance(v, (int, float)):
        return v
    return str(v)


def _styleZMLM88(cell) -> dict:
    s: dict = {}
    fill = cell.fill
    if fill is not None and fill.fill_type == "solid":
        rgb = getattr(fill.fgColor, "rgb", None)
        if isinstance(rgb, str) and len(rgb) == 8 and rgb.upper() not in ("FFFFFFFF", "00000000"):
            s["bg"] = "#" + rgb[2:]
    font = cell.font
    if font is not None:
        if font.b:
            s["bold"] = True
        if font.i:
            s["italic"] = True
        rgb = getattr(font.color, "rgb", None) if font.color else None
        if isinstance(rgb, str) and len(rgb) == 8 and rgb.upper() not in ("FF000000", "00000000"):
            s["color"] = "#" + rgb[2:]
    al = cell.alignment
    if al is not None:
        if al.horizontal in ("center", "right", "left"):
            s["align"] = al.horizontal
        if al.vertical in ("center", "top", "bottom"):
            s["valign"] = al.vertical
    return s


# ---------------------------------------------------------------- 品类分组
#
# 表里的组织方式：最左一列竖排合并写品类名（STM32 / ESP32-乐鑫 / 华为海思 / 博流智能 …），
# 右边一行表头（芯片 / 编译烧录文件 / 时间 …），下面若干行记录，品类之间用整行合并的空行隔开。
#
# 这里不写死任何品类名：只要「最左列有一段竖向合并、且它上面一行有『芯片』表头」就算一个品类，
# 所以表里加一段（或者网页点「新增品类」）就能自动显示出来。

HEADER_KEYS = {
    "芯片": "mcu", "mcu": "mcu", "芯片型号": "mcu", "芯片/模组": "mcu", "模组": "mcu",
    "编译烧录文件": "file", "烧录文件": "file", "固件文件": "file", "程序文件": "file", "文件": "file",
    "镜像的注释": "note", "镜像注释": "note", "版本说明": "note", "注释": "note", "说明": "note",
    "备注": "note", "备注说明": "note",
    "镜像号": "image_no", "镜像编号": "image_no", "版本号": "image_no", "程序号": "image_no",
    "时间": "time", "日期": "time", "更新时间": "time", "编译时间": "time",
    "烧入渠道": "channel", "烧录渠道": "channel", "烧入通道": "channel", "烧录通道": "channel",
    "通道": "channel",
    # 所属项目：这一行的固件是给哪个项目做的（同一条记录表里混着好几个项目时用）
    "所属项目": "project", "所属项目名称": "project", "项目": "project", "项目名称": "project",
    # 英文表头：表在英文环境里编过一遍也照样认（norm 之后不分大小写、空格去掉）
    "chip": "mcu", "chips": "mcu", "device": "mcu", "part": "mcu",
    "firmwarefile": "file", "firmware": "file", "file": "file", "binfile": "file",
    "hexfile": "file", "imagefile": "file",
    "note": "note", "notes": "note", "comment": "note", "comments": "note", "remark": "note",
    "remarks": "note", "remarkstext": "note", "description": "note",
    "imageno": "image_no", "image": "image_no", "version": "image_no", "revision": "image_no",
    "time": "time", "date": "time", "datetime": "time", "updated": "time", "compiled": "time",
    "channel": "channel", "port": "channel", "burnchannel": "channel",
    "project": "project", "projects": "project", "belongsto": "project", "belongstoproject": "project",
}
MCU_HEADERS = ("芯片", "mcu", "chip", "chips", "芯片型号", "芯片/模组", "模组")


# 表里那几处固定文字的中英两版：界面语言一换，xlsx 也跟着换，文件跟页面才对得上。
# 只动表头与表尾联系方式，记录数据一格不碰。
SHEET_TEXT = {
    "zh": {
        "mcu": "芯片", "file": "固件文件", "note": "备注", "time": "时间",
        "image_no": "镜像号", "channel": "烧录渠道", "project": "所属项目",
        "footer": "相关功能请联系作者：zmlm88@126.com\n需要相关硬件请联系作者：zmlm88@126.com",
    },
    "en": {
        "mcu": "Chip", "file": "Firmware file", "note": "Remarks", "time": "Time",
        "image_no": "Image No.", "channel": "Channel", "project": "Project",
        "footer": "For related functions, please contact zmlm88@126.com.\n"
                  "If you need related hardware, please contact zmlm88@126.com.",
    },
}


def _lang_planZMLM88(ws, groups: list[dict], lang: str) -> list[tuple]:
    """算出哪几格要改成目标语言。先算后改：一处没变就不落盘、不备份。"""
    text = SHEET_TEXT.get(lang) or SHEET_TEXT["zh"]
    plan: list[tuple] = []

    def writable(cell) -> bool:
        for m in ws.merged_cells.ranges:            # 合并区只有左上角能写
            if cell.coordinate in m and cell.coordinate != m.start_cell.coordinate:
                return False
        return True

    for g in groups:
        for c in g["columns"]:
            want = text.get(c.get("key") or "")
            if not want:
                continue
            cell = ws.cell(row=g["header_row"], column=c["c"])
            if str(cell.value or "").strip() != want and writable(cell):
                plan.append((cell, want))
    for f in _footer_rowsZMLM88(ws, groups):
        if f["empty"]:
            continue
        for c in f["cells"]:
            if "zmlm88@126.com" not in str(c["v"]):
                continue
            cell = ws.cell(row=f["row"], column=c["c"])
            if str(cell.value or "").strip() != text["footer"] and writable(cell):
                plan.append((cell, text["footer"]))
    return plan


def _norm_txtZMLM88(v) -> str:
    return re.sub(r"\s+", "", str(v or "")).strip()


def _header_keyZMLM88(text) -> str:
    t = _norm_txtZMLM88(text)
    return HEADER_KEYS.get(t) or HEADER_KEYS.get(t.lower(), "")


def _is_mcu_header(text) -> bool:
    t = _norm_txtZMLM88(text)
    return t in MCU_HEADERS or t.lower() in MCU_HEADERS


def _peekZMLM88(ws, r: int, c: int):
    """只读单元格，不把空单元格「创建」出来 —— ws.cell() 会凭空造格，把 min_column 带偏。"""
    cell = ws._cells.get((r, c))
    return None if cell is None else cell.value


def _label_merge(ws, col: int, r_from: int, r_to: int) -> None:
    """把品类名那一列竖着合并起来（第一条记录 → 最新一条记录），表头行留在合并区上面。

    分组是靠这条竖排合并认「这一段有几条记录」的：表里要是丢了这条合并，
    新加的空白记录会被当成段间隔离行，一加就被收回，看着像「添加失败」。
    所以加记录的时候顺手把合并区补上/延长。
    """
    if r_to <= r_from:
        return
    name = None
    src_row = None
    for m in list(ws.merged_cells.ranges):
        if m.min_col <= col <= m.max_col and not (m.max_row < r_from or m.min_row > r_to):
            if m.min_row < r_from:                    # 名字原本压在表头行上，搬到第一条记录那一格
                name = _peekZMLM88(ws, m.min_row, m.min_col) or name
                src_row = m.min_row
            _unmerge_tolerant(ws, m.min_row, m.min_col, m.max_row, m.max_col)
    if name not in (None, ""):
        ws.cell(r_from, col).value = name
        if src_row is not None:
            ws.cell(src_row, col).value = None
    ws.merge_cells(start_row=r_from, start_column=col, end_row=r_to, end_column=col)


def _parse_groupsZMLM88(ws) -> list[dict]:
    """把表拆成一段段「品类 → 记录」，全部从表结构推出来，不依赖固定行号或固定品类名。

    认法：某一行里出现「芯片」表头（还至少带一个别的已知表头），它下面一行左侧第一段
    非空内容（通常是竖排合并的品类名）就是这一段的品类。所以表里加一段、或网页点「新增品类」，
    都会自动出现在分组视图里。
    """
    max_row = ws.max_row or 1
    max_col = ws.max_column or 1

    anchor = {}
    for m in ws.merged_cells.ranges:
        anchor[(m.min_row, m.min_col)] = (m.min_row, m.min_col, m.max_row, m.max_col)

    groups: list[dict] = []
    seen: set[int] = set()
    for h in range(1, max_row + 1):
        mcu_col = None
        other_key = False
        for c in range(1, max_col + 1):
            text = _norm_txtZMLM88(_peekZMLM88(ws, h, c))
            if _is_mcu_header(text):
                mcu_col = mcu_col or c
            elif _header_keyZMLM88(text):
                other_key = True
        if mcu_col is None or mcu_col < 2 or not other_key:
            continue                                  # 数据行里出现「芯片」字样不算表头

        first_row = h + 1
        if first_row > max_row or first_row in seen:
            continue

        label_col = last_row = label_row = None
        for c in range(mcu_col - 1, 0, -1):           # 表头左边那一列才是品类名
            for ar in (first_row, h):                 # 合并区从第一条记录起（正常），或从表头行起（老表）
                m = anchor.get((ar, c))
                if m and m[2] > ar:
                    label_col, label_row, last_row = c, ar, m[2]
                    break
            if label_col is not None:
                break
        if label_col is None:                         # 没有合并区就按单格名认（一段一条记录）
            for c in range(mcu_col - 1, 0, -1):
                if _norm_txtZMLM88(_peekZMLM88(ws, first_row, c)):
                    label_col, label_row, last_row = c, first_row, first_row
                    break
        if label_col is None:
            continue
        name = str(_peekZMLM88(ws, label_row, label_col) or "").strip()
        if not name:
            continue

        columns = []
        for c in range(mcu_col, max_col + 1):
            text = _peekZMLM88(ws, h, c)
            if not _norm_txtZMLM88(text):
                continue
            columns.append({"c": c, "letter": get_column_letter(c),
                            "header": str(text).strip(), "key": _header_keyZMLM88(text)})

        rows = []
        for r in range(first_row, last_row + 1):
            values = {col["letter"]: _serZMLM88(_peekZMLM88(ws, r, col["c"])) for col in columns}
            rows.append({"row": r, "values": values,
                         "empty": all(v in (None, "") for v in values.values())})

        seen.add(first_row)
        groups.append({
            "name": name,
            "label_ref": f"{get_column_letter(label_col)}{label_row}",
            "label_row": label_row,
            "label_col": label_col,
            "header_row": h,
            "first_row": first_row,
            "last_row": last_row,
            "columns": columns,
            "rows": rows,
            "has_image_no": any(col["key"] == "image_no" for col in columns),
        })
    return groups


def _footer_rowsZMLM88(ws, groups: list[dict]) -> list[dict]:
    """最后一品类块下面的行（作者、联系方式、芯片系列说明这类页脚）。

    页面上只渲染品类块，表底写的东西以前整行丢掉；这里把最后一块之后、
    到底之前的非空行一并交出去，前端按「行号 + 各列文字」原样摆出来。
    """
    if not groups:
        return []
    startZMLM88 = max(g["last_row"] for g in groups) + 1
    max_row = ws.max_row or 1
    max_col = ws.max_column or 1
    rows: list[dict] = []
    for r in range(startZMLM88, max_row + 1):
        cells = []
        for c in range(1, max_col + 1):
            v = _serZMLM88(_peekZMLM88(ws, r, c))
            if v not in (None, ""):
                cells.append({"c": c, "letter": get_column_letter(c), "v": v})
        rows.append({"row": r, "cells": cells, "empty": not cells})
    while rows and rows[-1]["empty"]:                 # 表最底下那些空行没意义
        rows.pop()
    return rows


# ---------------------------------------------------------------- 合并区跟着增删行走

def _unmerge_tolerant(ws, r1: int, c1: int, r2: int, c2: int) -> None:
    """解一个合并区，怎么做都不会抛错。

    openpyxl 的 unmerge_cells 会把除左上角以外的每一格从 _cells 里 del 掉，
    可这些占位格要是不在了（插行/删行/清空格之后会出现，尤其是历史数据里
    叠在一起的 A8:E10 + B8:E10 这种重叠合并区），它就抛 KeyError，整个请求 500。
    这里自己动手：先摘掉范围，再把范围内的占位格清干净，够后续 merge_cells 重建。
    """
    try:
        for m in list(ws.merged_cells.ranges):
            if (m.min_row, m.min_col, m.max_row, m.max_col) == (r1, c1, r2, c2):
                ws.merged_cells.remove(m)
                break
    except Exception:
        pass
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            if (r, c) == (r1, c1):
                continue                      # 左上角那格是真数据，留着
            cell = ws._cells.get((r, c))
            if isinstance(cell, MergedCell):
                ws._cells.pop((r, c), None)


def _drop_overlapping_merges(ws) -> int:
    """Excel 里合并区不允许重叠，可历史数据里真的会留下 A8:E10 和 B8:E10 并存。

    那种表 openpyxl 一解合并就 KeyError（两个范围共用同一批占位格）。
    这里按「面积大的先留，面积一样时留更靠右的（不把左侧行号列并进去）」清理一遍，
    返回丢掉了几个。
    """
    ranges = sorted(
        ((m.min_row, m.min_col, m.max_row, m.max_col) for m in ws.merged_cells.ranges),
        key=lambda r: (-((r[2] - r[0] + 1) * (r[3] - r[1] + 1)), -r[1]))
    kept: list[tuple[int, int, int, int]] = []
    dropped = 0
    for r in ranges:
        if any(not (r[2] < k[0] or k[2] < r[0] or r[3] < k[1] or k[3] < r[1]) for k in kept):
            _unmerge_tolerant(ws, *r)
            dropped += 1
        else:
            kept.append(r)
    return dropped


def _snapshot_mergesZMLM88(ws) -> list[tuple[int, int, int, int]]:
    ranges = []
    for m in ws.merged_cells.ranges:
        ranges.append((m.min_row, m.min_col, m.max_row, m.max_col))
    for (r1, c1, r2, c2) in ranges:
        _unmerge_tolerant(ws, r1, c1, r2, c2)
    return ranges


def _copy_row_style(ws, src_row: int, dst_row: int, clear: bool = True) -> None:
    """把 src 行的样式/行高铺到 dst 行；clear=False 时连单元格的值一起搬（表头用）。"""
    min_col, max_col = ws.min_column or 1, ws.max_column or 1
    for c in range(min_col, max_col + 1):
        src = ws.cell(src_row, c)
        dst = ws.cell(dst_row, c)
        if isinstance(src, MergedCell):
            continue
        try:
            dst._style = copy(src._style)
            dst.number_format = src.number_format
        except Exception:
            pass
        if not clear:
            dst.value = src.value
    h = ws.row_dimensions[src_row].height if ws.row_dimensions.get(src_row) is not None else None
    if h:
        ws.row_dimensions[dst_row].height = h


def _purge_empty_cells(ws, keep_from_col: int) -> None:
    """openpyxl 插行时会在左边空列里补出没用的空单元格，会把 min_column 带偏，这里扫掉。"""
    dead = [k for k, cell in list(getattr(ws, "_cells", {}).items())
            if k[1] < keep_from_col and cell.value is None]
    for k in dead:
        ws._cells.pop(k, None)


def _shift_row_dims(ws, idx: int, delta: int) -> None:
    """插/删行时把行高一起搬家。

    openpyxl 的 insert_rows / delete_rows 只挪单元格，不挪 row_dimensions，
    行高会留在原来的行号上，几次增删之后行高就串到别的行去了（Excel 里看着就是
    「有的行很高、有的行默认高度」）。所以这里自己搬一遍。
    """
    heights = {r: d.height for r, d in list(ws.row_dimensions.items()) if d.height}
    if not heights:
        return
    moved = {}
    for r, h in heights.items():
        if r < idx:
            moved[r] = h
        else:
            nr = r + delta
            if nr >= 1:
                moved[nr] = h
    for r in list(ws.row_dimensions.keys()):
        try:
            ws.row_dimensions[r].height = None
        except Exception:
            pass
    for r, h in moved.items():
        ws.row_dimensions[r].height = h


def _insert_row_shift_merges(ws, idx: int, extend: list[tuple[int, int, int, int]] | None = None) -> None:
    """在第 idx 行插一行：下面的合并区整体下移，跨过插入点的合并区长一行，
    extend 里点名的合并区即使结束行在插入点上方也强制长一行（品类标签就是这种）。"""
    first_col = ws.min_column or 1
    ranges = _snapshot_mergesZMLM88(ws)
    ws.insert_rows(idx, 1)
    _shift_row_dims(ws, idx, 1)

    new_ranges = []
    for (r1, c1, r2, c2) in ranges:
        if r1 >= idx:
            new_ranges.append((r1 + 1, c1, r2 + 1, c2))
        elif r2 >= idx:
            new_ranges.append((r1, c1, r2 + 1, c2))
        else:
            new_ranges.append((r1, c1, r2, c2))

    for (er1, ec1, er2, ec2) in (extend or []):
        new_ranges = [(r1, c1, r2 + 1 if (r1 == er1 and c1 == ec1 and r2 == er2) else r2, c2)
                      for (r1, c1, r2, c2) in new_ranges]

    _copy_row_style(ws, idx - 1, idx, clear=True)
    _purge_empty_cells(ws, first_col)

    for (r1, c1, r2, c2) in new_ranges:
        if r2 >= r1 and c2 >= c1:
            ws.merge_cells(start_row=r1, start_column=c1, end_row=r2, end_column=c2)


def _delete_row_shift_merges(ws, row: int) -> None:
    """删一行：整段在下方的上移，跨过被删行的收缩，只覆盖被删行的直接丢弃。

    坑：删掉的那行如果正好是某个合并区的头一格（品类名就长在合并区头上），
    delete_rows 会把这个值一起带走，合并区还在、名字没了，整段品类就认不出来了。
    所以先把这类锚点值捞出来，删完、重建合并区之后再按新位置写回去。
    """
    ranges = _snapshot_mergesZMLM88(ws)
    anchors = {}
    for (r1, c1, r2, c2) in ranges:
        if r1 >= row:
            cell = ws._cells.get((r1, c1))
            if cell is not None and cell.value not in (None, ""):
                anchors[(r1, c1)] = (cell.value, copy(cell._style), cell.number_format)
    ws.delete_rows(row, 1)
    _shift_row_dims(ws, row + 1, -1)

    new_ranges = []
    moved = []
    for (r1, c1, r2, c2) in ranges:
        if r2 < row:
            nr1, nr2 = r1, r2
        elif r1 > row:
            nr1, nr2 = r1 - 1, r2 - 1
        else:
            nr1 = r1 if r1 < row else row
            nr2 = (r2 - 1) if r2 > row else (row - 1)
        if nr2 >= nr1:
            new_ranges.append((nr1, c1, nr2, c2))
            if (r1, c1) in anchors:
                moved.append(((r1, c1), nr1, c1))

    for (r1, c1, r2, c2) in new_ranges:
        ws.merge_cells(start_row=r1, start_column=c1, end_row=r2, end_column=c2)

    for old, nr, nc in moved:                      # 把被删掉的合并区锚点值写回去
        value, style, fmt = anchors[old]
        cell = Cell(ws, row=nr, column=nc, value=value)
        cell._style = copy(style)
        cell.number_format = fmt
        ws._cells[(nr, nc)] = cell


def _row_is_blank(ws, r: int) -> bool:
    lo, hi = ws.min_column or 1, ws.max_column or 1
    for c in range(lo, hi + 1):
        cell = ws._cells.get((r, c))
        if cell is not None and str(cell.value or "").strip():
            return False
    return True


def _delete_group_block(ws, g: dict) -> None:
    """删掉一整段品类：品类名的合并块 + 表头行 + 下面所有记录行。

    坑跟删单行一样：品类名长在合并区的头一格上，直接 delete_rows 会把名字搬到上一行去。
    所以先把这块合并区拆掉、名字清掉，再从下往上逐行删；删完把多出来的空行收一下。
    """
    for m in list(ws.merged_cells.ranges):
        if m.min_col == g["label_col"] and m.min_row == g["label_row"] and m.max_row <= g["last_row"]:
            ws.unmerge_cells(str(m))
    cell = ws._cells.get((g["label_row"], g["label_col"]))
    if cell is not None:
        cell.value = None

    for r in range(g["last_row"], g["header_row"] - 1, -1):
        _delete_row_shift_merges(ws, r)

    # 段间空行按固定 3 行对齐，别留一堆也别贴在一起
    at = g["header_row"]
    blanks = 0
    while at + blanks <= ws.max_row and _row_is_blank(ws, at + blanks):
        blanks += 1
    for _ in range(max(0, blanks - SPACER_ROWS)):
        _delete_row_shift_merges(ws, at)
    _purge_empty_cells(ws, ws.min_column or 1)


def _group_at_row(groups: list[dict], row: int) -> dict | None:
    for g in groups:
        if g["first_row"] <= row <= g["last_row"]:
            return g
    return None


SPACER_ROWS = 3          # 段与段之间固定留 3 行空行（原 Excel 每段都是这么隔开的）


def _ensure_spacers(ws, spacer: int = SPACER_ROWS) -> tuple[int, int]:
    """把每两段之间的隔离空行补到（或收回到）固定 3 行。

    原表每段都是「表头 + 记录行 + 3 行空行」，3 行空行就是段与段之间的隔离带。
    删记录、删整段、上下挪段之后，这条隔离带容易被吃掉（变成 0 行、两段贴在一起）
    或翻倍（变成 6 行），所以每次动完结构都按 3 行对齐一遍。
    返回 (实际增删的行数, 新合并出来的空行带数)；行数正数=补了行，负数=收了行。
    """
    fixed = 0
    _drop_overlapping_merges(ws)                    # 历史遗留的重叠合并区先清掉，不然解合并会炸
    groups = _parse_groupsZMLM88(ws)
    for i in range(len(groups) - 2, -1, -1):      # 从下往上改，上面的行号才不会被带偏
        prev, nxt = groups[i], groups[i + 1]
        gap = (nxt["header_row"] or nxt["first_row"]) - prev["last_row"] - 1
        if gap < spacer:
            for _ in range(spacer - gap):
                _insert_row_shift_merges(ws, prev["last_row"] + 1)
                fixed += 1
        elif gap > spacer:
            for _ in range(gap - spacer):
                _delete_row_shift_merges(ws, prev["last_row"] + 1)
                fixed -= 1

    # 上面的补/收行已经把下面的段整体挪过了，重新认一遍再收表尾的空行。
    # 用旧 groups 会拿错 last_row：收不到 3 行，表尾反而越堆越多（挪一次多三行就是这么来的）。
    groups = _parse_groupsZMLM88(ws)
    if groups:                                     # 表尾也别堆一摞空行，同样留 3 行
        last = groups[-1]["last_row"]
        end = ws.max_row or last
        blanks = 0
        r = last + 1
        while r <= end and _row_is_blank(ws, r):
            blanks += 1
            r += 1
        for _ in range(max(0, blanks - spacer)):
            _delete_row_shift_merges(ws, last + spacer + 1)
            fixed -= 1

    merged = _merge_blank_bands(ws)                 # 补出来的空行也合并成一整条，跟原表一样
    return fixed, merged


def _merge_blank_bands(ws, spacer: int = SPACER_ROWS) -> int:
    """段间那几条空行在 Excel 里是一整块合并区（B:F 横跨），补行补出来的是散的，这里合并回去。

    注意最左边一列是行号列，不能并进去（并了行号就只有第一行有数字）；
    隔离带里历史遗留的合并区（老版本留下的 A:E 与 B:E 并存）先全部作废再重并。
    """
    groups = _parse_groupsZMLM88(ws)
    max_col = ws.max_column or 1
    # 起点取品类名那一列（B）：行号列 A 被清掉后 min_column 已经是 2，由它 +1 会跑到 C 列去，
    # 隔离带就只剩 C:E 一条，B 列那段空着、看着像「合并行没了」。
    labels = [g["label_col"] for g in groups if g["label_col"]]
    start_col = min(labels) if labels else (ws.min_column or 1)
    if start_col > max_col:
        start_col = max_col
    covered = [(m.min_row, m.max_row) for m in ws.merged_cells.ranges
               if m.min_col <= start_col and m.max_col >= max_col]
    done = 0
    for i in range(len(groups) - 1):
        r1 = groups[i]["last_row"] + 1
        r2 = (groups[i + 1]["header_row"] or groups[i + 1]["first_row"]) - 1
        if r2 < r1:
            continue
        if not all(_row_is_blank(ws, r) for r in range(r1, r2 + 1)):
            continue
        for m in list(ws.merged_cells.ranges):        # 这条隔离带里的合并区全部作废，重并一条
            if m.min_row >= r1 and m.max_row <= r2:
                _unmerge_tolerant(ws, m.min_row, m.min_col, m.max_row, m.max_col)
        if any(a <= r1 <= b for (a, b) in covered):
            covered = [(a, b) for (a, b) in covered if not (a <= r1 <= b)]
        ws.merge_cells(start_row=r1, start_column=start_col, end_row=r2, end_column=max_col)
        covered.append((r1, r2))
        done += 1
    return done


def _merge_tail_band(ws) -> int:
    """最后一段和表底页脚之间那条空行带，也并成一整块（跟段间隔离带一样）。"""
    groups = _parse_groupsZMLM88(ws)
    if not groups:
        return 0
    max_col = ws.max_column or 1
    labels = [g["label_col"] for g in groups if g["label_col"]]
    start_col = min(labels) if labels else (ws.min_column or 1)
    r1 = max(g["last_row"] for g in groups) + 1
    foot = _footer_start(ws, groups)
    r2 = (foot - 1) if foot else (ws.max_row or r1)
    if r2 < r1:
        return 0
    if not all(_row_is_blank(ws, r) for r in range(r1, r2 + 1)):
        return 0
    if any(m.min_row == r1 and m.max_row == r2 and m.min_col == start_col and m.max_col == max_col
           for m in ws.merged_cells.ranges):
        return 0
    for m in list(ws.merged_cells.ranges):
        if m.min_row >= r1 and m.max_row <= r2:
            _unmerge_tolerant(ws, m.min_row, m.min_col, m.max_row, m.max_col)
    ws.merge_cells(start_row=r1, start_column=start_col, end_row=r2, end_column=max_col)
    return 1


def _footer_start(ws, groups: list[dict]) -> int | None:
    """表底页脚（作者 / 联系方式）的第一行；没有页脚就返回 None。

    新品类必须插在页脚上面，否则页脚被顶到中间，既认不出来（分组只认最底下的），
    又会被段间空行那一带盖掉，看着就是「页脚没了」。
    """
    if not groups:
        return None
    startZMLM88 = max(g["last_row"] for g in groups) + 1
    max_col = ws.max_column or 1
    for r in range(startZMLM88, (ws.max_row or 1) + 1):
        for c in range(1, max_col + 1):
            if _norm_txtZMLM88(_peekZMLM88(ws, r, c)):
                return r
    return None


def _append_group(ws, groups: list[dict], name: str, rows: int) -> None:
    """照最后一段的样子，在表尾（页脚上面）再加一段品类：空行分隔 + 表头 + rows 行记录 + 竖排品类名。"""
    last = groups[-1]
    prev_end = groups[-2]["last_row"] if len(groups) >= 2 else (last["header_row"] or last["first_row"] - 1) - 1
    spacer = [r for r in range(prev_end + 1, (last["header_row"] or last["first_row"]))]
    header_row = last["header_row"]
    data_row = last["first_row"]
    label_col = last["label_col"] or 2               # 品类名得跟别的段落在同一列，不能拿 min_column 瞎猜
    max_col = ws.max_column or 1

    need = len(spacer) + (1 if header_row is not None else 0) + rows + max(1, len(spacer))
    foot = _footer_start(ws, groups)
    if foot is not None:                             # 有页脚：空出 need 行插在页脚上面，页脚整体下移
        for _ in range(need):
            _insert_row_shift_merges(ws, foot)
        startZMLM88 = foot
    else:
        startZMLM88 = (ws.max_row or 1) + 1

    for i, src in enumerate(spacer):
        _copy_row_style(ws, src, startZMLM88 + i, clear=True)
    if spacer:
        ws.merge_cells(start_row=startZMLM88, start_column=label_col,
                       end_row=startZMLM88 + len(spacer) - 1, end_column=max_col)

    cur = startZMLM88 + len(spacer)
    if header_row is not None:
        _copy_row_style(ws, header_row, cur, clear=False)   # 表头文字照搬
        cur += 1

    for i in range(rows):
        _copy_row_style(ws, data_row, cur + i, clear=True)
    ws.merge_cells(start_row=cur, start_column=label_col, end_row=cur + rows - 1, end_column=label_col)
    ws.cell(cur, label_col).value = name

    # 段尾跟表底页脚之间也留空行（有页脚时页脚才不会被顶到记录行上）
    tail = max(1, len(spacer))
    for i in range(tail):
        _copy_row_style(ws, (spacer[0] if spacer else data_row), cur + rows + i, clear=True)


# ---------------------------------------------------------------- 整段品类上下挪

def _group_block(groups: list[dict], i: int) -> tuple[int, int]:
    """一段品类占的行区间：表头行 ～ 下一段表头的前一行（段间空行算上一段的尾巴）。"""
    g = groups[i]
    startZMLM88 = g["header_row"] or (g["first_row"] - 1)
    end = (groups[i + 1]["header_row"] - 1) if i + 1 < len(groups) else g["last_row"]
    return startZMLM88, max(startZMLM88, end)


def _snap_block(ws, r1: int, r2: int, c1: int, c2: int) -> dict:
    """把一段行（值 + 样式 + 行高 + 段内合并区）整个抄进内存，合并区记成相对偏移。"""
    rows = []
    for r in range(r1, r2 + 1):
        cells = {}
        for c in range(c1, c2 + 1):
            cell = ws._cells.get((r, c))
            if cell is None or isinstance(cell, MergedCell):
                continue
            cells[c] = (cell.value, copy(cell._style), cell.number_format)
        dim = ws.row_dimensions.get(r)
        rows.append({"cells": cells, "height": (dim.height if dim is not None else None)})
    merges = []
    for m in ws.merged_cells.ranges:
        if m.min_row >= r1 and m.max_row <= r2:
            merges.append((m.min_row - r1, m.min_col, m.max_row - r1, m.max_col))
    return {"rows": rows, "merges": merges}


def _put_block(ws, top: int, block: dict, c1: int, c2: int) -> None:
    """把内存里的一段摆到 top 行开始的位置（摆完再补合并区，锚点格已经有值了）。"""
    for i, row in enumerate(block["rows"]):
        r = top + i
        for c, (v, style, nf) in row["cells"].items():
            cell = ws.cell(r, c)
            cell.value = v
            cell._style = copy(style)
            cell.number_format = nf
        if row["height"]:
            ws.row_dimensions[r].height = row["height"]
    for (dr1, dc1, dr2, dc2) in block["merges"]:
        if top + dr2 > top + dr1 or dc2 > dc1:
            ws.merge_cells(start_row=top + dr1, start_column=dc1,
                           end_row=top + dr2, end_column=dc2)


def _move_group(ws, groups: list[dict], idx: int, step: int) -> None:
    """把第 idx 段和它上/下一段整段对调：两段总行数不变，原地重写，不插行不删行。"""
    a, b = sorted((idx, idx + step))
    a_start, a_end = _group_block(groups, a)
    b_start, b_end = _group_block(groups, b)
    if b_start != a_end + 1:
        raise HTTPException(400, "这两段品类之间有空档，没法整段对调")

    c1, c2 = ws.min_column or 1, ws.max_column or 1
    blk_a = _snap_block(ws, a_start, a_end, c1, c2)
    blk_b = _snap_block(ws, b_start, b_end, c1, c2)

    keep = [(r1, m1, r2, m2) for (r1, m1, r2, m2) in _snapshot_mergesZMLM88(ws)
            if not (r1 >= a_start and r2 <= b_end)]      # 区间外的合并区拆完再补回去

    for r in range(a_start, b_end + 1):                  # 区间先清空值，样式随后由 _put_block 盖上
        for c in range(c1, c2 + 1):
            cell = ws._cells.get((r, c))
            if cell is not None and not isinstance(cell, MergedCell):
                cell.value = None

    _put_block(ws, a_start, blk_b, c1, c2)
    _put_block(ws, a_start + len(blk_b["rows"]), blk_a, c1, c2)

    for (r1, m1, r2, m2) in keep:
        ws.merge_cells(start_row=r1, start_column=m1, end_row=r2, end_column=m2)
    _purge_empty_cells(ws, c1)


def _build_stateZMLM88(wb) -> dict:
    ws = _pick_sheetZMLM88(wb)
    min_row, max_row = ws.min_row or 1, ws.max_row or 1
    min_col, max_col = ws.min_column or 1, ws.max_column or 1

    cells: dict[str, dict] = {}
    for r in range(min_row, max_row + 1):
        for c in range(min_col, max_col + 1):
            cell = ws.cell(row=r, column=c)
            if isinstance(cell, MergedCell):
                continue
            payload: dict = {"v": _serZMLM88(cell.value)}
            st = _styleZMLM88(cell)
            if st:
                payload["s"] = st
            cells[cell.coordinate] = payload

    col_widths = {}
    for c in range(min_col, max_col + 1):
        letter = get_column_letter(c)
        dim = ws.column_dimensions.get(letter)
        if dim is not None and dim.width:
            col_widths[letter] = round(dim.width * 7.6 + 6)

    row_heights = {}
    for r in range(min_row, max_row + 1):
        dim = ws.row_dimensions.get(r)
        if dim is not None and dim.height:
            row_heights[str(r)] = round(dim.height * 1.34)

    meta = _state_meta()
    stat = XLSX.stat() if XLSX.exists() else None
    groups = _parse_groupsZMLM88(ws)
    return {
        "file": XLSX.name,
        "sheet": ws.title,
        "sheets": wb.sheetnames,
        "bounds": {"min_row": min_row, "max_row": max_row,
                   "min_col": min_col, "max_col": max_col},
        "col_widths": col_widths,
        "row_heights": row_heights,
        "merges": [list(m) for m in _mergesZMLM88(ws)],
        "cells": cells,
        "groups": groups,
        "footer": _footer_rowsZMLM88(ws, groups),
        "revision": meta.get("revision", 0),
        "updated_at": meta.get("updated_at"),
        "updated_by": meta.get("updated_by"),
        "file_size": stat.st_size if stat else 0,
        "file_mtime": dt.datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S") if stat else None,
    }


# ---------------------------------------------------------------- 鉴权

@app.middleware("http")
async def basic_auth(request: Request, call_next):
    if PASSWORD and request.url.path not in ("/healthz",):
        header = request.headers.get("authorization", "")
        ok = False
        if header.startswith("Basic "):
            try:
                raw = base64.b64decode(header[6:]).decode("utf-8")
                user, _, pwd = raw.partition(":")
                ok = user == USER_NAME and pwd == PASSWORD
            except Exception:
                ok = False
        if not ok:
            return JSONResponse({"detail": "需要登录"},
                                status_code=401, headers={"WWW-Authenticate": 'Basic realm="ZMLM88"'})
    return await call_next(request)


# ---------------------------------------------------------------- 接口

@app.get("/healthz")
def healthzZMLM88():
    return {"ok": True, "file_exists": XLSX.exists()}


@app.get("/api/ad")
def api_adZMLM88(lang: str = "", cid: str = ""):
    """广告位：远端 txt 内容的当前一条（后端在服务启动时拉一次，见 app/adslot.py）。

    一次给三个位置（top 顶栏小条 / bottom 表格下方通栏 / corner 右下角小卡），
    前端挑自己要用的；lang 用来分出「中文广告 / 英文广告」（以后接 Google 就靠这个分流）。
    cid 是这台浏览器的稳定 id，txt 里写了 `percent = 80` 时按它算分流（80% 客户端看 A、20% 看 B）。
    txt 里写了 `version = 1.2` 这类字段时，顺带算出「本地版本 → 远端版本」的更新提示。
    """
    data = adslot.currentZMLM88(lang, cid)
    latest = str(data.get("latest") or "")
    newer = bool(latest) and adslot.version_key(latest) > adslot.version_key(APP_VERSION)
    data["local_version"] = APP_VERSION
    data["update"] = newer
    return JSONResponse(data)


@app.get("/api/state")
def api_stateZMLM88():
    with LOCK:
        wb = _open_wbZMLM88()
        try:
            return _build_stateZMLM88(wb)
        finally:
            wb.close()


@app.get("/api/version")
def api_versionZMLM88():
    meta = _state_meta()
    stat = XLSX.stat() if XLSX.exists() else None
    return {
        "revision": meta.get("revision", 0),
        "updated_at": meta.get("updated_at"),
        "updated_by": meta.get("updated_by"),
        "file_mtime": dt.datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S") if stat else None,
        "version": APP_VERSION,
        "build": build_id(),             # 本份源码的构建指纹（env.build_id）
        "sig": signature(),              # 作者签章
        "author": "zmlm88 <zmlm88@126.com>",   # 著作权人，见 LICENSE
    }


@app.post("/api/sheet-lang")
async def api_sheet_langZMLM88(request: Request):
    """把 xlsx 里的表头与表尾联系方式切成当前界面语言（记录数据一格不动）。

    页面选英文，表格文件也该是英文的；切回中文再改回来。没变化就不落盘、不备份。
    """
    body = await request.json()
    lang = "en" if str(body.get("lang") or "").lower().startswith("en") else "zh"
    with LOCK:
        wb = _open_wbZMLM88()
        try:
            ws = _pick_sheetZMLM88(wb)
            plan = _lang_planZMLM88(ws, _parse_groupsZMLM88(ws), lang)
            if not plan:
                return {"ok": True, "lang": lang, "changed": 0}
            _backup_onceZMLM88()
            for cell, want in plan:
                cell.value = want
                if "\n" in want:                      # 两行联系方式：要换行、要够高
                    al = cell.alignment
                    cell.alignment = Alignment(horizontal=al.horizontal or "left",
                                               vertical=al.vertical or "top", wrap_text=True)
            _save_wbZMLM88(wb)
            return {"ok": True, "lang": lang, "changed": len(plan)}
        finally:
            try:
                wb.close()
            except Exception:
                pass


@app.post("/api/save")
async def api_saveZMLM88(request: Request):
    body = await request.json()
    updates = body.get("updates") or []
    editor = str(body.get("editor") or "未署名")[:40]
    if not isinstance(updates, list) or not updates:
        raise HTTPException(400, "没有需要保存的修改")

    with LOCK:
        wb = _open_wbZMLM88()
        try:
            ws = _pick_sheetZMLM88(wb)
            merges = _mergesZMLM88(ws)
            # 品类名存在 B 列的首格上；改它等于给品类改名，登记表（data\tools.db）要跟着搬
            names_before = {g["label_ref"]: g["name"] for g in _parse_groupsZMLM88(ws)}
            # 每一行里「时间」列在第几列：往这些格子里写日期时按真日期存
            time_col_of_row = {}
            chip_col_of_row = {}
            hint_col_of_row = {}          # 「编译烧录文件」那列，没有就退到「注释」
            for g in _parse_groupsZMLM88(ws):
                cols = g["columns"]
                hint_col = next((c for c in cols if c["key"] == "file"), None) \
                    or next((c for c in cols if c["key"] == "note"), None)
                for col in cols:
                    if col["key"] == "time":
                        for rr in range(g["first_row"], g["last_row"] + 1):
                            time_col_of_row[rr] = col["c"]
                    elif col["key"] == "mcu":
                        for rr in range(g["first_row"], g["last_row"] + 1):
                            chip_col_of_row[rr] = col["c"]
                if hint_col:
                    for rr in range(g["first_row"], g["last_row"] + 1):
                        hint_col_of_row[rr] = hint_col["c"]
            applied = []
            changed = {}                  # 行号 → {"chip"/"file": (旧值, 新值)}
            for item in updates:
                ref = str(item.get("ref", "")).upper()
                try:
                    r, c = coordinate_to_tuple(ref)
                except Exception:
                    continue
                ar, ac = _anchorZMLM88(merges, r, c)
                cell = ws.cell(row=ar, column=ac)
                if isinstance(cell, MergedCell):
                    continue
                old = cell.value
                new = _coerceZMLM88(item.get("value"), old)
                # 往「时间」这类日期格里写 2026-12-05 20:07，仍然存成真日期，别变成文本
                if isinstance(new, str) and (
                        isinstance(old, (dt.date, dt.datetime)) or _date_fmt(cell.number_format)
                        or time_col_of_row.get(ar) == ac):
                    d = _as_date(new)
                    if d is not None:
                        new = d
                        if isinstance(d, dt.datetime):
                            nf = _want_time_fmtZMLM88(cell.number_format)
                            if nf:
                                cell.number_format = nf
                        elif _norm_txtZMLM88(cell.number_format).lower() in ("", "general"):
                            cell.number_format = "yyyy-mm-dd"
                cell.value = new
                applied.append(cell.coordinate)
                # 芯片 / 烧录文件改了 → 待会儿把这一行的附件跟着改名
                for key, colmap in (("chip", chip_col_of_row), ("file", hint_col_of_row)):
                    if colmap.get(ar) == ac:
                        changed.setdefault(ar, {}).setdefault(key, (_serZMLM88(old), _serZMLM88(new)))
            if not applied:
                raise HTTPException(400, "没有可写入的单元格")

            renamed = []
            for rr, hit in changed.items():
                if not hit.get("chip") and not hit.get("file"):
                    continue
                cur_chip = _serZMLM88(_peekZMLM88(ws, rr, chip_col_of_row[rr])) if rr in chip_col_of_row else ""
                cur_hint = _serZMLM88(_peekZMLM88(ws, rr, hint_col_of_row[rr])) if rr in hint_col_of_row else ""
                old_chip = hit["chip"][0] if "chip" in hit else cur_chip
                old_hint = hit["file"][0] if "file" in hit else cur_hint
                when = _peekZMLM88(ws, rr, time_col_of_row[rr]) if rr in time_col_of_row else None
                renamed += _hex_rename_rowZMLM88(rr, old_chip, old_hint, cur_chip, cur_hint, when)

            _backup_onceZMLM88()
            _save_wbZMLM88(wb)
            # 品类改名了就把登记表里的名字和 exe 目录一起搬，别让配置变成查不到的孤儿
            tools_renamed = []
            try:
                for g in _parse_groupsZMLM88(ws):
                    old = names_before.get(g["label_ref"])
                    if old and old != g["name"] and toolsdb.rename(old, g["name"], editor=editor):
                        tools_renamed.append({"from": old, "to": g["name"]})
            except Exception:
                tools_renamed = []
            saved_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            meta = _bump_metaZMLM88(editor, saved_at)
            _auditZMLM88({"time": saved_at, "editor": editor, "count": len(applied),
                    "cells": applied[:60], "renamed": renamed, "tools_renamed": tools_renamed,
                    "ip": request.client.host if request.client else None})
            return {"ok": True, "revision": meta["revision"], "saved_at": saved_at,
                    "count": len(applied), "renamed": renamed, "tools_renamed": tools_renamed}
        finally:
            try:
                wb.close()
            except Exception:
                pass


@app.post("/api/delete-row")
async def api_delete_rowZMLM88(request: Request):
    body = await request.json()
    row = int(body.get("row") or 0)
    editor = str(body.get("editor") or "未署名")[:40]

    with LOCK:
        wb = _open_wbZMLM88()
        try:
            ws = _pick_sheetZMLM88(wb)
            if ws.max_row - ws.min_row < 1:
                raise HTTPException(400, "至少要保留一行数据")
            if row < ws.min_row or row > ws.max_row:
                raise HTTPException(400, f"第 {row} 行不存在")

            _delete_row_shift_merges(ws, row)

            _backup_onceZMLM88()
            _save_wbZMLM88(wb)
            saved_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            meta = _bump_metaZMLM88(editor, saved_at)
            _auditZMLM88({"time": saved_at, "editor": editor, "action": "delete_row", "row": row})
            return {"ok": True, "revision": meta["revision"], "saved_at": saved_at,
                    "row": row}
        finally:
            try:
                wb.close()
            except Exception:
                pass


def _used_chipsZMLM88() -> list[str]:
    """表里已经填过的芯片型号（去重、按出现先后）。新品类没有候选表时拿它顶上。"""
    out: list[str] = []
    seen: set[str] = set()
    try:
        with LOCK:
            wb = _open_wbZMLM88()
            try:
                ws = _pick_sheetZMLM88(wb)
                for g in _parse_groupsZMLM88(ws):
                    col = next((c for c in g.get("columns") or [] if c.get("key") == "mcu"), None)
                    if not col:
                        continue
                    for r in g.get("rows") or []:
                        v = str((r.get("values") or {}).get(col["letter"]) or "").strip()
                        if v and v.lower() not in seen:
                            seen.add(v.lower())
                            out.append(v)
                            if len(out) >= 200:
                                return out
            finally:
                try:
                    wb.close()
                except Exception:
                    pass
    except Exception:
        pass
    return out


@app.get("/api/chip-list")
def api_chip_listZMLM88(kind: str = "hs"):
    r"""芯片候选（网页「芯片」格的下拉用）。

    kind=hs：华为海思 BurnTool 自己的芯片表（读 sdk\BurnTool\configure\config_all_chip_type.ini，
    老装法的 sdk\BurnTool_26.03.3 也认，不写死），顺便报一下工具上次用过的那颗，前端可以高亮。
    """
    if kind == "hs":
        from . import hisilicon
        try:
            chips = hisilicon.chip_optionsZMLM88()
        except Exception:
            chips = []
        try:
            currentZMLM88 = hisilicon.current_chipZMLM88()
        except Exception:
            currentZMLM88 = ""
        return {"ok": True, "kind": "hs", "chips": chips, "current": currentZMLM88,
                "tool": str(hisilicon.exe_path())}
    # esp / stm / gen：把表里已经用过的型号给出去。新建的品类（gen）没有自己的候选表，
    # 至少能从「别处用过的型号」里挑；格子本来就允许直接敲型号，这里只是省打字。
    return {"ok": True, "kind": kind, "chips": _used_chipsZMLM88(), "current": ""}


@app.get("/api/jlink/devices")
def api_jlink_devicesZMLM88(q: str = "", limit: int = 80):
    r"""J-Link 设备库里的芯片型号（网页「芯片」格的下拉候选）。

    表格「芯片」列的候选原先只来自「本段用过的型号」，新建品类（普冉 PY32 这种）第一次
    用就没得选，装了设备支持包也体现不出来。这里把 J-Link 自己的设备库（含装进
    `JLinkDevices` 的厂商支持包）按前缀捞出来；q 留空时不倒上万条，只给各品类登记里
    存过的 -Device。
    """
    from . import jlink as jlink_mod
    exe = jlink_mod.exe_path()
    lim = max(1, min(int(limit or 80), 300))
    key = str(q or "").strip()
    low = key.lower()
    chips: list[str] = []
    try:
        if key:
            chips = jlink_mod.device_list(exe, prefix=key, limit=lim)
    except Exception:
        chips = []
    # 自己填过、已经存进登记表的型号永远排前面（哪怕设备库里查不到）
    saved: list[str] = []
    try:
        for t in toolsdb.list_tools():
            if str(t.get("driver") or "").lower() != "jlink":
                continue
            dev = str((t.get("opts") or {}).get("device") or "").strip()
            if dev and low and low not in dev.lower():
                continue
            if dev and dev.lower() not in [s.lower() for s in saved]:
                saved.append(dev)
    except Exception:
        pass
    names = chips + [s for s in saved if s.lower() not in [c.lower() for c in chips]]
    supported = None
    if key:
        try:
            # 只有整串正好是库里的一条才算「认识」，前缀（PY32）不算，免得误报
            supported = True if jlink_mod.device_known(exe, key) else None
        except Exception:
            supported = None
    return {"ok": True, "q": key, "chips": names, "count": len(names),
            "device_supported": supported}


# ---------------------------------------------------------------- 烧录程序登记（SQLite）
# 表格（xlsx）是记录的主源，这里只存「哪个品类用哪个本地 exe」。库文件 data\tools.db。
# 上传的 exe 落在 tools\<品类>\ 下；解析顺序：本表登记 → 环境变量 → 代码里的默认路径。

def _vendorNamesZMLM88() -> list[str]:
    """表里出现过的品类名（配置页的候选、状态表的键）。"""
    out: list[str] = []
    seen: set[str] = set()
    try:
        with LOCK:
            wb = _open_wbZMLM88()
            try:
                ws = _pick_sheetZMLM88(wb)
                for g in _parse_groupsZMLM88(ws):
                    name = str(g.get("name") or "").strip()
                    if name and name.lower() not in seen:
                        seen.add(name.lower())
                        out.append(name)
            finally:
                try:
                    wb.close()
                except Exception:
                    pass
    except Exception:
        pass
    return out


def _toolStatusZMLM88(vendor: str = "") -> dict:
    """这个品类的注入到底有没有可用的本地 exe —— 网页选行/点注入时靠它决定要不要弹出配置页。

    ready 为真有两种情况：登记过而且文件还在；或者内置通道（esp / hs / stm32）自己找得到工具。
    登记的通道是 generic 时只认「登记过且文件在」—— 这类通道只负责带着固件路径启动程序。
    jlink 另外多一道：文件在还不够，-Device（芯片型号）也填了才算就绪，否则 J-Link 选不了
    flash 算法，点了也是白跑。
    """
    vendor = str(vendor or "").strip()
    hit = toolsdb.get(vendor) if vendor else None
    driver = str((hit or {}).get("driver") or toolsdb.guess_driver(vendor))
    opts = dict((hit or {}).get("opts") or {})
    out = {
        "vendor": vendor,
        "driver": driver,
        "automation": driver in ("esp", "hs", "stm32", "jlink"),
        "registered": bool(hit),
        "exists": bool(hit and hit.get("exists")),
        "path": str((hit or {}).get("abs_path") or ""),
        "name": str((hit or {}).get("display_name") or ""),
        "builtin": False,
        "default_path": "",
        "ready": False,
        "opts": opts,
        "configured": True,
    }
    if driver == "jlink":
        out["configured"] = bool(str(opts.get("device") or "").strip())
    if out["exists"]:
        # J-Link 那种「文件在但参数没填」的情况不算就绪
        out["ready"] = bool(out["configured"])
        return out
    if not out["automation"]:
        return out
    if driver == "jlink":
        try:
            from . import jlink
            p = jlink.exe_path()
            out["builtin"] = p.is_file()
            out["default_path"] = str(p)
            out["ready"] = bool(out["builtin"] and out["configured"])
        except Exception:
            pass
        return out
    try:
        if driver == "esp":
            p = espflash.exe_path()
        elif driver == "hs":
            from . import hisilicon
            p = hisilicon.exe_path()
        else:
            from . import stcubeprog
            p = stcubeprog.exe_path()
        out["builtin"] = True
        out["default_path"] = str(p)
        out["ready"] = True
    except Exception:
        pass
    return out


@app.get("/api/tools/status")
def api_tools_statusZMLM88(vendor: str = ""):
    """烧录程序的就绪状态：给了 vendor 只回这一条，不给就回表里所有品类 + 已登记的品类。"""
    if vendor:
        return {"ok": True, "status": _toolStatusZMLM88(vendor)}
    names = _vendorNamesZMLM88()
    seen = {n.lower() for n in names}
    for t in toolsdb.list_tools():
        v = str(t.get("vendor") or "").strip()
        if v and v.lower() not in seen:
            seen.add(v.lower())
            names.append(v)
    return {"ok": True, "vendors": [_toolStatusZMLM88(n) for n in names]}


@app.get("/api/tools")
def api_tools_listZMLM88():
    """本地烧录程序清单：谁登记了、路径还在不在、sha256 是多少。"""
    try:
        toolsdb.init()
    except Exception as exc:
        raise HTTPException(500, f"打不开登记表（{toolsdb.db_path()}）：{exc}")
    return {"ok": True, "db": str(toolsdb.db_path()), "dir": str(toolsdb.exe_dir()),
            "drivers": list(toolsdb.DRIVERS), "tools": toolsdb.list_tools()}


@app.post("/api/tools")
async def api_tools_uploadZMLM88(request: Request, vendor: str = "", driver: str = "",
                                 name: str = "", editor: str = ""):
    """上传一个烧录程序，登记进 data\\tools.db（只存路径 + sha256，不碰表格）。

    原始字节当请求体，跟附件上传一样免装 python-multipart：
        POST /api/tools?vendor=XuanYuan&driver=generic&name=loader.exe   body=exe 内容

    注意：登记的是「会被启动的本地程序」。服务默认只监听 127.0.0.1，
    网页上会显示 sha256，自己核对是不是同一份文件。
    """
    fname = name or request.query_params.get("filename") or ""
    raw = await request.body()
    if len(raw) > 512 * 1024 * 1024:
        raise HTTPException(400, "文件超过 512MB")
    try:
        item = toolsdb.save_exe(vendor, fname, raw, driver=driver, editor=editor)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except OSError as exc:
        raise HTTPException(500, f"写不进 tools 目录：{exc}")
    _auditZMLM88({"action": "tools_upload", "vendor": vendor, "driver": item.get("driver"),
                  "path": item.get("exe_path"), "sha256": item.get("sha256"),
                  "size": item.get("size_bytes"), "editor": editor or None,
                  "ip": request.client.host if request.client else None})
    return {"ok": True, "tool": item}


@app.post("/api/tools/register")
async def api_tools_registerZMLM88(request: Request):
    """登记一个已经在本机的 exe（不复制文件），比如已经装在 sdk\\ 下的那套厂商工具。

        {"vendor": "XuanYuan", "driver": "generic", "exe_path": "D:\\x\\loader.exe"}
    """
    body = await request.json()
    try:
        item = toolsdb.register_path(body.get("vendor") or "", body.get("exe_path") or "",
                                     driver=body.get("driver") or "",
                                     source="manual", editor=str(body.get("editor") or ""))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    _auditZMLM88({"action": "tools_register", "vendor": item.get("vendor"),
                  "driver": item.get("driver"), "path": item.get("exe_path"),
                  "sha256": item.get("sha256"), "editor": body.get("editor") or None,
                  "ip": request.client.host if request.client else None})
    return {"ok": True, "tool": item}


@app.get("/api/tools/options")
def api_tools_optionsZMLM88(vendor: str = "", driver: str = ""):
    """某个品类的运行参数（目前只有 J-Link 用：-Device / -If / -Speed / AutoConnect / ExitOnError）。

    网页「烧录程序」里那条 jlink 记录上的「配置」按钮就是这个接口：
    返回当前值 + 默认值 + 会真正执行的那条命令行，填完再 POST 回来。
    """
    vendor = str(vendor or "").strip()
    hit = toolsdb.get(vendor, driver) if vendor else None
    drv = str((hit or {}).get("driver") or driver or toolsdb.guess_driver(vendor))
    opts = dict(toolsdb.parse_opts(drv, (hit or {}).get("opts")))
    preview = ""
    device_supported = None
    if drv == "jlink":
        try:
            from . import jlink
            # 先查设备库（顺带把型号缓存点起来），预览里才能显示库里的原拼写
            device_supported = jlink.device_known(jlink.exe_path(), opts.get("device"))
            preview = jlink.describe(opts)
        except Exception:
            preview = ""
            device_supported = None
    return {"ok": True, "vendor": vendor, "driver": drv, "registered": bool(hit),
            "exe_path": str((hit or {}).get("exe_path") or ""),
            "opts": opts, "defaults": dict(toolsdb.JLINK_DEFAULTS),
            "configured": bool(str(opts.get("device") or "").strip()) or drv != "jlink",
            "interfaces": ["SWD", "JTAG", "FINE", "ICSP", "SPI"],
            "device_supported": device_supported,
            "preview": preview}


@app.post("/api/tools/options")
async def api_tools_options_saveZMLM88(request: Request):
    """保存参数：{"vendor": "XuanYuan", "opts": {"device": "PY32F030x4", "usb": "0", ...}}"""
    body = await request.json()
    vendor = str(body.get("vendor") or "").strip()
    try:
        item = toolsdb.set_opts(vendor, body.get("opts") or {}, driver=str(body.get("driver") or ""),
                                editor=str(body.get("editor") or ""))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    _auditZMLM88({"action": "tools_options", "vendor": vendor, "driver": item.get("driver"),
                  "opts": item.get("opts"), "editor": body.get("editor") or None,
                  "ip": request.client.host if request.client else None})
    return {"ok": True, "tool": item, "status": _toolStatusZMLM88(vendor)}


@app.delete("/api/tools")
def api_tools_deleteZMLM88(vendor: str = "", driver: str = "", editor: str = ""):
    """取消登记。只删表里的记录，不删 exe 文件（免得误伤 sdk\\ 下的原装工具）。"""
    if not toolsdb.remove(vendor, driver):
        raise HTTPException(404, "没有这条登记")
    _auditZMLM88({"action": "tools_delete", "vendor": vendor, "driver": driver or None,
                  "editor": editor or None})
    return {"ok": True}


@app.get("/api/groups")
def api_groupsZMLM88():
    """当前表里的品类分组（网页「分组视图」用）。"""
    with LOCK:
        wb = _open_wbZMLM88()
        try:
            ws = _pick_sheetZMLM88(wb)
            groups = _parse_groupsZMLM88(ws)
            return {"ok": True, "sheet": ws.title, "groups": groups,
                    "footer": _footer_rowsZMLM88(ws, groups)}
        finally:
            try:
                wb.close()
            except Exception:
                pass


def _group_by_name(ws, name: str) -> dict:
    groups = _parse_groupsZMLM88(ws)
    for g in groups:
        if g["name"] == name:
            return g
    names = "、".join(g["name"] for g in groups) or "（表里还没有品类）"
    raise HTTPException(404, f"没有这个品类：{name}。现在有：{names}")


@app.post("/api/groups/add-row")
async def api_group_add_rowZMLM88(request: Request):
    """在某个品类下加一条记录（插在它最后一行，品类标签的合并区跟着长一行）。"""
    body = await request.json()
    name = str(body.get("group") or "").strip()
    editor = str(body.get("editor") or "未署名")[:40]
    values = body.get("values") if isinstance(body.get("values"), dict) else {}
    if not name:
        raise HTTPException(400, "没说加在哪个品类下")

    with LOCK:
        wb = _open_wbZMLM88()
        try:
            ws = _pick_sheetZMLM88(wb)
            g = _group_by_name(ws, name)
            idx = g["last_row"] + 1
            _insert_row_shift_merges(
                ws, idx, extend=[(g["label_row"], g["label_col"], g["last_row"], g["label_col"])])

            # 有「时间」列就顺手填今天，其它列留空等人填（也可以在 body.values 里直接带值）
            for col in g["columns"]:
                v = values.get(col["letter"])
                if v in (None, "") and col["key"] == "time":
                    cell = ws.cell(idx, col["c"])
                    cell.value = dt.datetime.now().replace(microsecond=0)   # 精确到秒
                    if _norm_txtZMLM88(cell.number_format).lower() in ("", "general"):
                        cell.number_format = "yyyy-mm-dd hh:mm:ss"
                    continue
                if v not in (None, ""):
                    ws.cell(idx, col["c"]).value = v

            _label_merge(ws, g["label_col"], g["first_row"], idx)   # 品类名的竖排合并跟着长一行
            _ensure_spacers(ws)             # 加记录不该动隔离行，顺手对齐一次，防止越界吃掉

            # 加完再认一次：这一行必须真的被认成这个品类的记录，否则宁可报错也别静悄悄丢掉
            g2 = next((x for x in _parse_groupsZMLM88(ws) if x["name"] == name), None)
            if not g2 or g2["last_row"] < idx:
                raise HTTPException(
                    500, f"加完记录后这一行没被认成「{name}」的记录："
                         f"品类名那一列（{get_column_letter(g['label_col'])} 列）的竖排合并没建起来")

            _backup_onceZMLM88()
            _save_wbZMLM88(wb)
            saved_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            meta = _bump_metaZMLM88(editor, saved_at)
            _auditZMLM88({"time": saved_at, "editor": editor, "action": "group_add_row",
                    "group": name, "row": idx})
            return {"ok": True, "row": idx, "revision": meta["revision"], "saved_at": saved_at,
                    "groups": _parse_groupsZMLM88(ws)}
        finally:
            try:
                wb.close()
            except Exception:
                pass


@app.post("/api/groups/reorder")
async def api_group_reorderZMLM88(request: Request):
    """把某一段品类拖到指定位置（to = 落位后的序号，0 开始）。
    实现上就是一次次整段对调，跟手工把这段挪上去一步一样，合并区不会散。"""
    body = await request.json()
    name = str(body.get("group") or "").strip()
    editor = str(body.get("editor") or "未署名")[:40]
    try:
        to = int(body.get("to"))
    except Exception:
        raise HTTPException(400, "to 必须是数字（落位后的序号，0 开始）")

    with LOCK:
        wb = _open_wbZMLM88()
        try:
            ws = _pick_sheetZMLM88(wb)
            groups = _parse_groupsZMLM88(ws)
            idx = next((i for i, g in enumerate(groups) if g["name"] == name), -1)
            if idx < 0:
                raise HTTPException(404, f"表里没找到品类「{name}」")
            to = max(0, min(to, len(groups) - 1))
            start_idx, steps = idx, 0
            while idx != to:
                step = -1 if to < idx else 1
                _move_group(ws, groups, idx, step)
                idx += step
                groups = _parse_groupsZMLM88(ws)      # 每挪一步行号都变了，重新认一遍
                steps += 1
            if not steps:
                return {"ok": True, "moved": 0, "groups": groups}

            _ensure_spacers(ws)             # 挪完把段间隔离行收回 3 行
            _backup_onceZMLM88()
            _save_wbZMLM88(wb)
            saved_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            meta = _bump_metaZMLM88(editor, saved_at)
            _auditZMLM88({"time": saved_at, "editor": editor, "action": "group_reorder",
                    "group": name, "from": start_idx, "to": to})
            return {"ok": True, "moved": steps, "revision": meta["revision"],
                    "saved_at": saved_at, "groups": _parse_groupsZMLM88(ws)}
        finally:
            try:
                wb.close()
            except Exception:
                pass


@app.post("/api/groups/delete-row")
async def api_group_delete_rowZMLM88(request: Request):
    """删掉品类里的一条记录；该品类最后一行不给删（否则标签合并区会塌掉）。"""
    body = await request.json()
    row = int(body.get("row") or 0)
    editor = str(body.get("editor") or "未署名")[:40]

    with LOCK:
        wb = _open_wbZMLM88()
        try:
            ws = _pick_sheetZMLM88(wb)
            g = None
            for item in _parse_groupsZMLM88(ws):
                if item["first_row"] <= row <= item["last_row"]:
                    g = item
                    break
            if g is None:
                raise HTTPException(400, f"第 {row} 行不属于任何品类（表头/空行不能这样删）")
            if g["last_row"] - g["first_row"] < 1:
                raise HTTPException(400, f"「{g['name']}」只剩这一行了，删掉会让品类标签的合并区没有落脚点；"
                                         f"清空内容即可")

            _delete_row_shift_merges(ws, row)
            _ensure_spacers(ws)             # 删一行会把下面的整段上移，段间隔离行跟着补回 3 行
            _backup_onceZMLM88()
            _save_wbZMLM88(wb)
            saved_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            meta = _bump_metaZMLM88(editor, saved_at)
            _auditZMLM88({"time": saved_at, "editor": editor, "action": "group_delete_row",
                    "group": g["name"], "row": row})
            return {"ok": True, "row": row, "revision": meta["revision"], "saved_at": saved_at,
                    "groups": _parse_groupsZMLM88(ws)}
        finally:
            try:
                wb.close()
            except Exception:
                pass


@app.post("/api/groups/delete")
async def api_group_deleteZMLM88(request: Request):
    """删掉一整个品类（表头 + 全部记录 + 品类名），不是删一条。"""
    body = await request.json()
    name = str(body.get("group") or "").strip()
    editor = str(body.get("editor") or "未署名")[:40]
    if not name:
        raise HTTPException(400, "没说删哪个品类")

    with LOCK:
        wb = _open_wbZMLM88()
        try:
            ws = _pick_sheetZMLM88(wb)
            g = _group_by_name(ws, name)
            _delete_group_block(ws, g)
            _ensure_spacers(ws)
            _backup_onceZMLM88()
            _save_wbZMLM88(wb)
            saved_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            meta = _bump_metaZMLM88(editor, saved_at)
            _auditZMLM88({"time": saved_at, "editor": editor, "action": "group_delete",
                    "group": name, "header_row": g["header_row"], "last_row": g["last_row"]})
            # 品类没了，登记表里那一行也该没了 —— 否则 data\tools.db 里留一条查不到的孤儿记录，
            # 下次新加同名品类还会莫名其妙带着上次的配置。上传的副本一并清掉，外部路径不动。
            gone = False
            try:
                gone = toolsdb.remove(name, purge_files=True)
            except Exception:
                gone = False
            return {"ok": True, "group": name, "revision": meta["revision"], "saved_at": saved_at,
                    "tool_removed": gone, "groups": _parse_groupsZMLM88(ws)}
        finally:
            try:
                wb.close()
            except Exception:
                pass


@app.post("/api/groups/delete-rows")
async def api_group_delete_rowsZMLM88(request: Request):
    """批量删记录。一次给一串行号；某个品类被删空时，整段（含表头、品类名）一起删掉。"""
    body = await request.json()
    raw = body.get("rows") or []
    editor = str(body.get("editor") or "未署名")[:40]
    try:
        rows = sorted({int(x) for x in raw})
    except Exception:
        raise HTTPException(400, "rows 必须是行号数组")
    if not rows:
        raise HTTPException(400, "没勾选要删的行")

    with LOCK:
        wb = _open_wbZMLM88()
        try:
            ws = _pick_sheetZMLM88(wb)
            groups = _parse_groupsZMLM88(ws)
            todo = {}
            for r in rows:
                g = _group_at_row(groups, r)
                if g is None:
                    continue
                todo.setdefault(g["name"], {"g": g, "rows": []})["rows"].append(r)
            if not todo:
                raise HTTPException(400, "勾选的行都不属于任何品类")

            killed, removed = [], []
            for name, item in sorted(todo.items(), key=lambda kv: kv[1]["g"]["last_row"], reverse=True):
                g = item["g"]
                span = list(range(g["first_row"], g["last_row"] + 1))
                if len(item["rows"]) >= len(span):          # 整段都删 → 连品类一起去掉
                    _delete_group_block(ws, g)
                    killed.append(name)
                    removed.extend(item["rows"])
                else:
                    for r in sorted(item["rows"], reverse=True):
                        _delete_row_shift_merges(ws, r)
                        removed.append(r)

            _ensure_spacers(ws)                     # 批量删完，段间隔离行收回 3 行
            _backup_onceZMLM88()
            _save_wbZMLM88(wb)
            saved_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            meta = _bump_metaZMLM88(editor, saved_at)
            _auditZMLM88({"time": saved_at, "editor": editor, "action": "group_delete_rows",
                    "rows": removed, "groups_removed": killed})
            # 整段被删空的品类，登记表里那行也一并清掉（跟「删品类」一个口径）
            for name in killed:
                try:
                    toolsdb.remove(name, purge_files=True)
                except Exception:
                    pass
            return {"ok": True, "rows": removed, "groups_removed": killed,
                    "revision": meta["revision"], "saved_at": saved_at,
                    "groups": _parse_groupsZMLM88(ws)}
        finally:
            try:
                wb.close()
            except Exception:
                pass


@app.post("/api/groups/add")
async def api_group_addZMLM88(request: Request):
    """在表尾加一个新品类（照最后一个品类的样式：空行分隔 + 表头 + 若干记录行）。"""
    body = await request.json()
    name = str(body.get("name") or "").strip()
    editor = str(body.get("editor") or "未署名")[:40]
    try:
        rows = int(body.get("rows") or 1)       # 新品类默认就一行，需要更多按「+ Record」加
    except Exception:
        rows = 1
    rows = max(1, min(rows, 50))
    if not name:
        raise HTTPException(400, "给新品类起个名字")
    if len(name) > 40:
        name = name[:40]

    with LOCK:
        wb = _open_wbZMLM88()
        try:
            ws = _pick_sheetZMLM88(wb)
            groups = _parse_groupsZMLM88(ws)
            if not groups:
                raise HTTPException(400, "表里还没有任何品类块，先手工建一段"
                                         "（最左列竖排合并写品类名 + 上一行写「芯片」表头），之后就能在这里加了")
            if any(g["name"] == name for g in groups):
                raise HTTPException(400, f"已经有「{name}」这个品类了")

            _append_group(ws, groups, name, rows)
            _ensure_spacers(ws)             # 新品类前后都按 3 行隔离
            _backup_onceZMLM88()
            _save_wbZMLM88(wb)
            saved_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            meta = _bump_metaZMLM88(editor, saved_at)
            _auditZMLM88({"time": saved_at, "editor": editor, "action": "group_add",
                    "group": name, "rows": rows})
            return {"ok": True, "name": name, "rows": rows,
                    "revision": meta["revision"], "saved_at": saved_at,
                    "groups": _parse_groupsZMLM88(ws)}
        finally:
            try:
                wb.close()
            except Exception:
                pass


@app.post("/api/groups/fix-spacers")
async def api_group_fix_spacersZMLM88(request: Request):
    """把段与段之间的隔离空行统一补/收到 3 行（历史数据被删乱了就用这个修一下）。"""
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    editor = str(body.get("editor") or "未署名")[:40]

    with LOCK:
        wb = _open_wbZMLM88()
        try:
            ws = _pick_sheetZMLM88(wb)
            fixed, merged = _ensure_spacers(ws)
            if fixed or merged:
                _backup_onceZMLM88()
                _save_wbZMLM88(wb)
                saved_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                meta = _bump_metaZMLM88(editor, saved_at)
                _auditZMLM88({"time": saved_at, "editor": editor, "action": "fix_spacers",
                        "rows": fixed, "bands": merged})
            else:
                meta = _state_meta()
                saved_at = meta.get("saved_at") or ""
            return {"ok": True, "fixed": fixed, "bands": merged, "revision": meta.get("revision"),
                    "saved_at": saved_at, "groups": _parse_groupsZMLM88(ws)}
        finally:
            try:
                wb.close()
            except Exception:
                pass


@app.get("/api/backups")
def api_backupsZMLM88():
    if not BACKUP_DIR.exists():
        return {"items": []}
    items = []
    for p in sorted(BACKUP_DIR.glob("*.xlsx"), key=lambda x: x.stat().st_mtime, reverse=True)[:60]:
        st = p.stat()
        items.append({
            "name": p.name,
            "size": st.st_size,
            "time": dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        })
    return {"items": items}


@app.post("/api/restore")
async def api_restoreZMLM88(request: Request):
    body = await request.json()
    name = Path(str(body.get("name", ""))).name
    src = BACKUP_DIR / name
    if not src.exists() or src.suffix.lower() != ".xlsx":
        raise HTTPException(404, "备份不存在")
    editor = str(body.get("editor") or "未署名")[:40]
    with LOCK:
        _backup_onceZMLM88()
        shutil.copy2(src, XLSX)
        saved_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        meta = _bump_metaZMLM88(editor, saved_at)
        _auditZMLM88({"time": saved_at, "editor": editor, "action": "restore", "from": name})
        return {"ok": True, "revision": meta["revision"], "saved_at": saved_at}


@app.get("/api/download")
def api_downloadZMLM88():
    if not XLSX.exists():
        raise HTTPException(404, "文件不存在")
    return FileResponse(str(XLSX), filename=XLSX.name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---------------------------------------------------------------- 烧录任务（本机直接操作编程器）
#
# 单机模式：网页、任务、编程器软件都在这台机器上，所以任务不再进队列等 Agent 来取，
# 建完就直接在后台线程里调 app.flasher 干活（开软件 → 进品类页 → 选芯片 → 载入附件 →
# 填镜像号/注释），网页这边轮询任务状态看结果。
#
# 边界没变：这里绝不允许「临时拼参数」——镜像数据与所有烧录参数都在配置文件里，
# 网页只传镜像号、注释和附件，注入这一步仍然要人在厂商工具里点。

def _jobs_load() -> dict:
    if JOBS_FILE.exists():
        try:
            data = json.loads(JOBS_FILE.read_text("utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                return data
        except Exception:
            pass
    return {"items": []}


def _jobs_save(data: dict) -> None:
    data["items"] = data.get("items", [])[-JOBS_KEEP:]
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = JOBS_FILE.with_name(JOBS_FILE.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, JOBS_FILE)


def _job_find(data: dict, job_id: str) -> dict | None:
    for it in data.get("items", []):
        if it.get("id") == job_id:
            return it
    return None


def _new_job_id() -> str:
    return "J" + dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + os.urandom(2).hex()


def _now() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _reap_on_boot() -> int:
    """上次没跑完的任务（软件崩溃/断电）标成失败，免得页面上永远挂着「注入中」。

    单机模式下任务就在本进程里跑，进程一停任务就一定没在继续，不需要按时间猜超时。
    """
    with LOCK:
        data = _jobs_load()
        n = 0
        for it in data.get("items", []):
            if it.get("status") in ("pending", "running"):
                it["status"] = "failed"
                it["finished_at"] = _now()
                it["message"] = "程序重启过，这条任务已经中断，请重新点一次「注入到编程器」"
                n += 1
        if n:
            _jobs_save(data)
        return n


def _boot_sign() -> None:
    """启动时打一行作者指纹、并记一条 boot 审计。

    「谁在跑、跑的是哪份构建」从启动那一刻就有据可查：同一份源码重编指纹不变，
    换了代码指纹必变，所以这行也是核对来源最省事的入口。
    """
    print(f"[zmlm88] ModuleChipFirmwareVersionFlashingAssistant v{APP_VERSION} "
          f"build {build_id()} sig {signature()}", flush=True)
    _auditZMLM88({"time": _now(), "action": "boot", "app_version": APP_VERSION,
            "build": build_id(), "owner_sig": signature()})


_boot_sign()
_reap_on_boot()


def _job_update(job_id: str, **fields) -> dict | None:
    with LOCK:
        data = _jobs_load()
        job = _job_find(data, job_id)
        if not job:
            return None
        job.update(fields)
        _jobs_save(data)
        return dict(job)


def _run_job(job: dict) -> None:
    """后台线程：真的去开烧录软件、填配置，再把结果写回任务。"""
    job_id = job["id"]
    # 提示跟着界面语言走：英文界面上不该冒出中文（以前这里固定写中文）
    _job_update(job_id, status="running", started_at=_now(),
                message="Opening the programmer tool…" if str(job.get("lang") or "").startswith("en")
                else "正在打开烧录软件…")
    try:
        res = flasher.runZMLM88(job)
    except Exception as exc:                      # flasher 自己会兜异常，这里只是最后一道
        # 兜底层：把出错行也留下来，不然只有一句 TypeError 没法查（以前这儿 tail 是空的）
        import traceback
        frames = traceback.extract_tb(exc.__traceback__)
        where = ""
        if frames:
            f = frames[-1]
            where = f"{Path(f.filename).name}:{f.lineno} {f.name}()  {f.line or ''}".strip()
        res = {"status": "failed", "elapsed": 0.0,
               "message": f"{type(exc).__name__}: {exc}", "tail": where}

    with LOCK:
        data = _jobs_load()
        cur = _job_find(data, job_id)
        if not cur:
            return
        if cur.get("status") == "canceled":       # 人已经强制结束了，别把状态改回去
            _jobs_save(data)
            return
        cur["status"] = "ok" if res.get("status") == "ok" else "failed"
        cur["finished_at"] = _now()
        cur["elapsed"] = round(float(res.get("elapsed") or 0), 1)
        cur["message"] = str(res.get("message") or "")[:400]
        cur["log_tail"] = str(res.get("tail") or "")[-4000:]
        _jobs_save(data)
        done = dict(cur)

    _auditZMLM88({"time": done["finished_at"], "action": "flash_done", "job": job_id,
            "status": done["status"], "elapsed": done.get("elapsed"),
            "message": done.get("message")})


def _proc_pids(image_name: str) -> set[int]:
    """按 exe 名字取进程号（tasklist /FO CSV，比解析表格稳）。"""
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq %s" % image_name, "/FO", "CSV", "/NH"],
                             capture_output=True, text=True, timeout=8).stdout or ""
    except Exception:
        return set()
    pids: set[int] = set()
    for line in out.splitlines():
        cells = [c.strip().strip('"') for c in line.split('","')]
        if len(cells) > 1 and cells[1].isdigit():
            pids.add(int(cells[1]))
    return pids


def _proc_running(image_name: str) -> bool:
    """任务管理器口径：这个 exe 现在有没有进程在跑（只看名字）。"""
    return bool(_proc_pids(image_name))


def _windows_of(pids: set[int], only_class: str = "", min_side: int = 200,
                visible_only: bool = True) -> list[int]:
    """这些进程的「真窗口」句柄。

    scomm 每个进程除了主窗口（class=SCOMM）还有一个 0×0 的幽灵顶层窗（class=TApplication），
    名字和主窗口一模一样。以前把它一起拉成 900×700，就变成盖在主窗口上的黑窗——看着像「开了两个」，
    而且点它的 X 没反应。所以这里按 class 过滤，并且丢掉太小（0×0 / 几十像素）的窗。
    visible_only=False：我们故意先把它藏起来摆位置时，也要能找到这扇窗。
    """
    import ctypes
    from ctypes import wintypes
    u = espflash._u()
    out: list[int] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lp):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in pids or u.GetWindowTextLengthW(hwnd) <= 0:
            return True
        if visible_only and not u.IsWindowVisible(hwnd):
            return True
        if only_class:
            c = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(hwnd, c, 64)
            if c.value != only_class:
                return True
        r = wintypes.RECT()
        # 注意：最小化后的主窗 rect 只有两三百像素（Win 会记成任务栏那块），不能拿尺寸把它筛掉，
        # 否则「最小化后点按钮」就永远找不到窗口、也就还原不了。尺寸过滤只对非最小化的窗生效。
        if not u.IsIconic(hwnd) and u.GetWindowRect(hwnd, ctypes.byref(r)):
            if (r.right - r.left) < min_side or (r.bottom - r.top) < min_side:
                return True
        out.append(int(hwnd))
        return True

    u.EnumWindows(proc(_cb), 0)
    return out


def _serial_live_pidsZMLM88(pids: set[int], cls: str = "") -> set[int]:
    """这些进程里「手里真有一扇可见窗口」的那部分。

    进程活着 ≠ 工具开着：scomm 被关掉窗之后有时会留一个没有窗的空壳进程，这种要是也算
    「已经开着」，点按钮就只会回一句「已经开着」，而屏幕上什么都没有——所以这里按窗口认。
    """
    import ctypes
    from ctypes import wintypes
    u = espflash._u()
    out: set[int] = set()
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lp):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and u.IsWindowVisible(hwnd):
            if cls:
                c = ctypes.create_unicode_buffer(64)
                u.GetClassNameW(hwnd, c, 64)
                if c.value != cls:
                    return True
            out.add(int(pid.value))
        return True

    u.EnumWindows(proc(_cb), 0)
    return out


def _serial_main_windowsZMLM88(pids: set[int], scomm: bool = False,
                               visible_only: bool = True) -> list[int]:
    """这套串口工具的「主窗口」句柄（别把那些工具条/提示框/对话框算进来）。

    scomm 的主窗 class 是 SCOMM；hterm（wxWidgets）的主窗 class 是 wxWindowNR。
    hterm 还挂着 tooltips、1×1 的辅助窗、Autosend 对话框等一堆顶层窗，按 class + 尺寸筛掉。
    """
    if scomm:
        return _windows_of(pids, "SCOMM", visible_only=visible_only)
    hs = _windows_of(pids, "wxWindowNR", visible_only=visible_only, min_side=300)
    if hs:
        return hs
    return _windows_of(pids, "", visible_only=visible_only, min_side=400)


def _serial_hide_phantomZMLM88(pids: set[int]) -> None:
    """把 scomm 那个 0×0 的 TApplication 幽灵窗藏起来，别让它有机会被摆成一个大黑框。"""
    import ctypes
    from ctypes import wintypes
    u = espflash._u()
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lp):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and u.IsWindowVisible(hwnd):
            c = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(hwnd, c, 64)
            if c.value == "TApplication":
                try:
                    u.ShowWindow(hwnd, 0)          # SW_HIDE
                except Exception:
                    pass
        return True

    u.EnumWindows(proc(_cb), 0)


def _raise_above(h: int) -> bool:
    """把这扇窗提到最前面，返回有没有真拿到焦点。"""
    return _serial_frontZMLM88(h)


def _serial_frontZMLM88(h: int) -> bool:
    """把窗口弄到最前面并尽量抢到焦点，返回有没有真拿到焦点。

    分两档，先轻后重：
    1. 只抢焦点（BringWindowToTop + SetForegroundWindow，抢不到再接前台线程的输入队列抢一次）。
       这一档窗口不会闪、不会跳到所有窗口之上，成功了就到此为止。
    2. 抢不到才短暂置顶兜底——置顶会让它「闪一下浮到最上面」，所以只在必要时用，0.7 秒后撤掉。
    """
    import ctypes
    from ctypes import wintypes
    u = espflash._u()
    try:
        if not u.IsWindowVisible(h):
            u.ShowWindow(h, 5)                                 # 被藏着（我们摆位置时/HIDE 过）：亮出来
            time.sleep(0.2)
        if u.IsIconic(h):
            u.ShowWindow(h, 9)                                 # 最小化过：先还原
            time.sleep(0.25)
        r = wintypes.RECT()
        if u.GetWindowRect(h, ctypes.byref(r)):
            wa = wintypes.RECT()
            u.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
            u.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0)    # SPI_GETWORKAREA
            w, hh = r.right - r.left, r.bottom - r.top
            if wa.right and (r.right <= wa.left or r.left >= wa.right
                             or r.bottom <= wa.top or r.top >= wa.bottom):
                # 窗口整个跑到屏幕外面了（换过显示器/分辨率）：先拉回来，不然提上来也看不见
                u.SetWindowPos(h, None, wa.left + 24, wa.top + 16, w, hh, 0x0004 | 0x0010)
        # ---- 第一档：只抢焦点，不动层级 ----
        u.BringWindowToTop(h)
        u.SetForegroundWindow(h)
        if u.GetForegroundWindow() != h:
            fg = u.GetForegroundWindow()
            t_fg = u.GetWindowThreadProcessId(fg, None) if fg else 0
            t_me = ctypes.WinDLL("kernel32", use_last_error=True).GetCurrentThreadId()
            attached = False
            try:
                if t_fg and t_fg != t_me:
                    attached = bool(u.AttachThreadInput(t_me, t_fg, True))
            except Exception:
                attached = False
            try:
                u.BringWindowToTop(h)
                u.SetForegroundWindow(h)
                try:
                    u.SwitchToThisWindow(h, True)              # 老 API，有时比 SetForegroundWindow 好使
                except Exception:
                    pass
            finally:
                if attached:
                    try:
                        u.AttachThreadInput(t_me, t_fg, False)
                    except Exception:
                        pass
        if u.GetForegroundWindow() == h:
            return True
        # ---- 第二档：短暂置顶兜底（会闪一下，尽量少走） ----
        u.SetWindowPos(h, -1, 0, 0, 0, 0, 0x0001 | 0x0002)     # HWND_TOPMOST
        u.BringWindowToTop(h)
        u.SetForegroundWindow(h)
        time.sleep(0.7)
        u.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0001 | 0x0002)     # HWND_NOTOPMOST，仍排在最上面
        return u.GetForegroundWindow() == h
    except Exception:
        try:
            espflash._u().SetWindowPos(h, -2, 0, 0, 0, 0, 0x0001 | 0x0002)
        except Exception:
            pass
        return False


def _fit_serial_windowZMLM88(h: int, scomm: bool = False, pos: tuple[int, int] | None = None) -> None:
    """把串口工具的窗口摆好（中英文同一套）。

    900×700（工作区不够就按工作区收），落在工作区左上 +24,+16，顺手取消最大化。这个尺寸下
    scomm 左栏「串口设置 / 接收设置 / 发送设置」、右边整条「数据日志」摆得开，hterm 也不憋屈。
    pos：双击开的第二个实例的落点。
    """
    import ctypes
    from ctypes import wintypes
    u = espflash._u()
    try:
        u.IsZoomed.argtypes = [wintypes.HWND]
        u.IsZoomed.restype = wintypes.BOOL
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.GetWindowRect.restype = wintypes.BOOL
        u.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
        u.SystemParametersInfoW.restype = wintypes.BOOL
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.SetWindowPos.restype = wintypes.BOOL

        rect0 = wintypes.RECT()
        iconic = bool(u.IsIconic(h))
        if not iconic and u.GetWindowRect(h, ctypes.byref(rect0)):
            if (rect0.right - rect0.left) < 200 or (rect0.bottom - rect0.top) < 200:
                return                                # 0×0 的幽灵窗，别去动它
        if iconic:
            u.ShowWindow(h, 9)                        # 上次被最小化了：先还原再摆
            time.sleep(0.35)
        was_zoomed = bool(u.IsZoomed(h))
        if was_zoomed:
            u.ShowWindow(h, 9)                        # SW_RESTORE
            time.sleep(0.25)

        wa = wintypes.RECT()
        if not u.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0):    # SPI_GETWORKAREA
            return
        aw, ah = wa.right - wa.left, wa.bottom - wa.top
        if aw <= 0 or ah <= 0:
            return

        # 中英文两套串口工具用同一套窗口规矩：不最大化，落在工作区左上（第二个实例按 pos 错开）
        # 宽度按软件自身排版给：scomm 900 就够，hterm 那排复选框要到 1000 才基本摆得开
        base_w = 900 if scomm else 1000
        want_w = base_w if aw >= base_w + 60 else int(aw * 0.92)
        want_h = 700 if ah >= 780 else int(ah * 0.88)
        want_w = min(want_w, aw)
        want_h = min(want_h, ah)
        if pos:                                   # 双击开的第二个：往右下错开，别和第一个完全叠住
            px = max(wa.left, min(int(pos[0]), wa.right - want_w))
            py = max(wa.top, min(int(pos[1]), wa.bottom - want_h))
        else:
            px, py = wa.left + 24, wa.top + 16
        u.SetWindowPos(h, None, px, py, want_w, want_h, 0x0004 | 0x0010)
    except Exception:
        pass


def _pick_serial_pageZMLM88(h: int) -> None:
    """点一下 scomm 左上角那个「串口设置」页签。

    scomm 默认停在「网络设置」页，右边会挂一整块 JT808「终端信息 / 基本指令」，调串口用不上还占地方；
    切到「串口设置」页（COM5 / 115200 那组），这块整个不出现，窗口只剩
    串口设置 / 数据日志 / 串口发送 三块，布局才顺。
    """
    import ctypes
    from ctypes import wintypes
    u = espflash._u()
    try:
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.GetWindowRect.restype = wintypes.BOOL
        u.SetForegroundWindow(h)
        time.sleep(0.35)
        rect = wintypes.RECT()
        if not u.GetWindowRect(h, ctypes.byref(rect)):
            return
        u.SetCursorPos(rect.left + 60, rect.top + 46)      # 页签在左上角，位置固定
        time.sleep(0.2)
        u.mouse_event(0x0002, 0, 0, 0, 0)                  # 左键按下
        time.sleep(0.06)
        u.mouse_event(0x0004, 0, 0, 0, 0)                  # 松开
        time.sleep(0.3)
    except Exception:
        pass


def _serial_bring_front(pids: set[int], timeout: float = 15.0, scomm: bool = False,
                        pick_page: bool = False, resize: bool = True,
                        pos: tuple[int, int] | None = None) -> bool:
    """等窗口出来（进程刚起时窗口还没建好），先摆好尺寸，再提到浏览器前面。

    scomm 起来后会按自己记的尺寸再摆一次，所以隔一秒补一刀，不然尺寸又弹回去。
    resize=False（工具本来就开着）：不动它的尺寸和页签，只把它叫到前面。
    pos：窗口落点，None 用默认左上角，双击开的第二个实例传一个错开的坐标。
    """
    end = time.time() + timeout
    while time.time() < end:
        if scomm:
            _serial_hide_phantomZMLM88(pids)
        hs = _serial_main_windowsZMLM88(pids, scomm, visible_only=not resize)
        # 新开的实例是我们用 SW_HIDE 起的（hterm 会老老实实一直藏着，直到我们亮它），所以找窗时不能只看可见的
        if hs:
            if not resize:
                time.sleep(0.3)                   # 等浏览器把这次点击的焦点处理完，别被它当场抢回去
                got = False
                for h in hs:
                    got = _raise_above(h) or got
                if not got:                       # 只有真没抢到才补一次，抢到了就别再折腾（不然窗口会闪）
                    time.sleep(0.6)
                    for h in hs:
                        _raise_above(h)
                return True
            u = espflash._u()
            # 新开的窗口别让它在别处先闪一下再跳过来（scomm 会自己摆到屏幕正中，hterm 会先落在 50,50）：
            # 先藏起来，等它自己那套启动摆位跑完，摆好位置和尺寸，撤掉「一显示就藏」的钩子，再亮出来。
            hs = _serial_main_windowsZMLM88(pids, scomm, visible_only=False) or hs
            for h in hs:
                try:
                    u.ShowWindow(h, 0)            # SW_HIDE
                except Exception:
                    pass
            time.sleep(0.5)
            for h in hs:
                _fit_serial_windowZMLM88(h, scomm, pos)
            _serial_stop_show_guardZMLM88(pids)
            for h in hs:
                try:
                    u.ShowWindow(h, 5)            # SW_SHOW：一露面就在位置上
                except Exception:
                    pass
            time.sleep(0.15)
            if scomm:
                _serial_hide_phantomZMLM88(pids)
            for h in hs:
                _fit_serial_windowZMLM88(h, scomm, pos)    # 已经对了就完全不动，不会有二次跳动
                if pick_page:
                    _pick_serial_pageZMLM88(h)
                _raise_above(h)
            return True
        time.sleep(0.08)                      # 窗口一建出来就抓，越快越好，别让它先在别处亮一下
    return False


def _serial_window_deadZMLM88(pid: int) -> bool:
    """scomm 起第二个实例时可能甩出「Options」模态框，把主窗口置为 disabled —— 这扇窗点 X 没反应。
    判据：这个 pid 的主窗口存在但不可用。"""
    hs = _windows_of({pid}, "SCOMM")
    if not hs:
        return False
    u = espflash._u()
    try:
        return any(not u.IsWindowEnabled(h) for h in hs)
    except Exception:
        return False


def _serial_kill_pidZMLM88(pid: int) -> None:
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=8)
    except Exception:
        pass


_SERIAL_SHOW_GUARD: dict[int, tuple[threading.Event, threading.Event, threading.Thread]] = {}
_SERIAL_SHOW_GUARD_LOCK = threading.Lock()


def _serial_guard_showZMLM88(pid: int, stop: threading.Event, ready: threading.Event) -> None:
    """盯住这个进程的「窗口要被显示」这件事，一显示就立刻按回去，别让它先闪一下。

    scomm 启动时不管我们怎么藏，都非要自己 Show 一次（还会顺手把自己摆到屏幕正中）。
    轮询藏得太慢（实测会露出 70 毫秒左右的一闪），所以这里挂一个 WinEvent 钩子，
    窗口一 Show 就当场 SW_HIDE，等我们摆好位置再亮出来。
    """
    import ctypes
    from ctypes import wintypes
    u = espflash._u()
    EV_OBJECT_SHOW = 0x8002
    WINEVENT_OUTOFCONTEXT = 0x0000
    CALLBACK = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
                                  wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)

    def _cb(_hook, _ev, hwnd, _obj, _child, _thid, _time):
        try:
            p = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            if p.value != pid:
                return
            c = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(hwnd, c, 64)
            if c.value in ("SCOMM", "wxWindowNR") and not u.GetParent(hwnd):
                # 两个都上：SW_HIDE 要等它自己的 UI 线程处理（scomm 启动时线程正忙着画界面，
                # 会晚几十毫秒），SetWindowPos 的 SWP_HIDEWINDOW 由窗口管理器直接生效，快得多。
                u.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0097)     # SWP_HIDEWINDOW|NOMOVE|NOSIZE|NOZORDER|NOACTIVATE
                u.ShowWindow(hwnd, 0)              # SW_HIDE
        except Exception:
            pass

    hook = 0
    try:
        u.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, CALLBACK,
                                      wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
        u.SetWinEventHook.restype = wintypes.HANDLE
        u.UnhookWinEvent.argtypes = [wintypes.HANDLE]
        holder = CALLBACK(_cb)                     # 得留个引用，不然回调会被回收
        hook = u.SetWinEventHook(EV_OBJECT_SHOW, EV_OBJECT_SHOW, None, holder, pid, 0,
                                 WINEVENT_OUTOFCONTEXT)
    except Exception:
        hook = 0
    ready.set()
    msg = wintypes.MSG()
    try:
        u.MsgWaitForMultipleObjectsEx.argtypes = [wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                                  wintypes.DWORD, wintypes.DWORD]
        u.MsgWaitForMultipleObjectsEx.restype = wintypes.DWORD
    except Exception:
        pass
    # 等消息而不是轮询：窗口一 Show，回调立刻就把它们按回去（轮询 10 毫秒会露出小半秒的一闪）
    while not stop.is_set():
        try:
            u.MsgWaitForMultipleObjectsEx(0, None, 50, 0x04FF, 0)          # QS_ALLINPUT
            while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):        # PM_REMOVE
                u.TranslateMessage(ctypes.byref(msg))
                u.DispatchMessageW(ctypes.byref(msg))
                if stop.is_set():
                    break
        except Exception:
            time.sleep(0.01)
    if hook:
        try:
            u.UnhookWinEvent(hook)
        except Exception:
            pass


def _serial_start_show_guardZMLM88(pid: int) -> None:
    stop, ready = threading.Event(), threading.Event()
    th = threading.Thread(target=_serial_guard_showZMLM88, args=(pid, stop, ready), daemon=True)
    with _SERIAL_SHOW_GUARD_LOCK:
        _SERIAL_SHOW_GUARD[pid] = (stop, ready, th)
    th.start()
    ready.wait(1.0)


def _serial_stop_show_guardZMLM88(pids: set[int]) -> None:
    """摆好位置了：把钩子撤掉，之后才允许窗口亮出来。"""
    with _SERIAL_SHOW_GUARD_LOCK:
        items = [(p, _SERIAL_SHOW_GUARD.pop(p)) for p in list(_SERIAL_SHOW_GUARD) if p in pids]
    for _p, (stop, _ready, th) in items:
        stop.set()
        th.join(0.5)


def _serial_kidsZMLM88(u, h: int) -> list[tuple[int, str, str]]:
    """递归枚举子控件（scomm 是 Delphi：那堆单选框挂在 TViewAppClose 上，不在 TForm 直下）。"""
    import ctypes
    out: list[tuple[int, str, str]] = []
    child = u.GetWindow(h, 5)                      # GW_CHILD
    while child:
        c = ctypes.create_unicode_buffer(64)
        t = ctypes.create_unicode_buffer(128)
        u.GetClassNameW(child, c, 64)
        u.GetWindowTextW(child, t, 128)
        out.append((int(child), c.value, t.value))
        out.extend(_serial_kidsZMLM88(u, child))
        child = u.GetWindow(child, 2)              # GW_HWNDNEXT
    return out


def _serial_answer_close_promptZMLM88(pid: int) -> bool:
    """scomm 点 X 时不是关窗，而是弹一个「关闭按钮默认操作」框（最小化 / 退出系统），顺手把主窗口
    禁用——于是窗口看着关不掉。这里替人把它答了：勾「下次不再提醒」+ 选「退出系统」+ OK。
    选完它会把这个偏好记进自己的配置，之后点 X 就直接关。返回这次有没有答过。"""
    import ctypes
    from ctypes import wintypes
    u = espflash._u()
    BM_CLICK = 0x00F5
    boxes: list[int] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lp):
        p = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value != pid:
            return True
        c = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(hwnd, c, 64)
        if c.value == "TForm" and u.IsWindowVisible(hwnd):
            boxes.append(int(hwnd))                # 不认标题，一会儿按里面有没有「关闭按钮默认操作」判
        return True

    u.EnumWindows(proc(_cb), 0)
    done = False
    for box in boxes:
        kids = _serial_kidsZMLM88(u, box)
        if not any(t == "关闭按钮默认操作" for _h, _c, t in kids):
            continue                              # 不是「关闭按钮默认操作」那个框，别碰
        for h, _c, t in kids:
            if t == "下次不再提醒":
                u.SendMessageW(h, BM_CLICK, 0, 0)      # SendMessage：Delphi 的按钮认这个，PostMessage 有时不灵
        time.sleep(0.2)
        for h, _c, t in kids:
            if t == "退出系统":
                u.SendMessageW(h, BM_CLICK, 0, 0)
        time.sleep(0.2)
        for h, _c, t in kids:
            if t == "OK":
                u.SendMessageW(h, BM_CLICK, 0, 0)
        done = True
    return done


_SERIAL_WATCHED = {"on": False}
_SERIAL_WATCH_LOCK = threading.Lock()


def _serial_prompt_watcherZMLM88() -> None:
    """常驻看门：scomm 什么时候点 X 都可能弹那个「关闭按钮默认操作」框（不是只在刚打开时），
    一见到就替人答「下次不再提醒 + 退出系统」，窗口就真关了。

    [ZMLM88 独有实现 #3] 服务级看门线程：不管串口窗口是谁开的、什么时候开，
    那个「点了 X 却关不掉」的弹框都会被自动答掉；连带处理 0×0 幽灵窗。
    """
    while True:
        try:
            pids = _proc_pids("scomm.exe")
            if pids:
                _serial_hide_phantomZMLM88(pids)      # 别让那个 0×0 的幽灵窗被撑成大黑框
            for pid in pids:
                if _serial_answer_close_promptZMLM88(pid):
                    threading.Thread(target=_serial_ensure_closedZMLM88, args=(pid,),
                                     daemon=True).start()
        except Exception:
            pass
        time.sleep(0.7)


def _serial_ensure_closedZMLM88(pid: int) -> None:
    """答完「退出系统」还没退（老版本偶尔会这样），直接把这个实例收掉，不留一扇点不动的窗。"""
    time.sleep(3.0)
    if pid in _proc_pids("scomm.exe"):
        _serial_kill_pidZMLM88(pid)


def _serial_start_watcherZMLM88() -> None:
    with _SERIAL_WATCH_LOCK:
        if _SERIAL_WATCHED["on"]:
            return
        _SERIAL_WATCHED["on"] = True
    threading.Thread(target=_serial_prompt_watcherZMLM88, daemon=True).start()


def _serial_guardZMLM88(pid: int, want_zh: bool) -> None:
    """新起的实例要是被 scomm 自己的模态框锁住，替他把框答掉就行，**绝不主动结束进程**
    （以前这里会 kill，结果是双击刚开出来的第二个窗口「自己消失了」）。"""
    time.sleep(3.2)
    if _serial_window_deadZMLM88(pid):
        _serial_answer_close_promptZMLM88(pid)


@app.post("/api/tool/serial")
def api_open_serialZMLM88(lang: str = "", new: int = 0):
    """网页点「串口工具」：中文界面开 sdk\\scomm\\scomm.exe，英文界面开 sdk\\hterm088-windows\\hterm.exe，
    起来之后把窗口压到浏览器前面。scomm 没装就退回 hterm，不让按钮点了没反应。

    单击：没进程就起一个，已经开着就把那扇窗叫到前面（中英文各数各的进程）。
    双击（new=1）：不管开没开都再起一个，落点往右下错开 48 像素，两个窗口不会完全叠住，
    各自点 X 都能单独关；万一新实例被 scomm 自己的「Options」模态框锁死，后台会把它清掉，
    不会留一扇关不掉的窗。
    """
    want_zh = str(lang or "").lower().startswith("zh")
    rel = SERIAL_REL_ZH if (want_zh and SERIAL_ZH_MODE != "hterm") else SERIAL_REL
    exe = ROOT / rel
    fell_back = False
    if not exe.is_file() and want_zh:                 # 中文界面但没放 scomm：先用 hterm 顶上
        alt = ROOT / SERIAL_REL
        if alt.is_file():
            exe = alt
            fell_back = True
    if not exe.is_file():
        raise HTTPException(404, ("没找到串口工具：%s（把这个文件放到该目录）" % rel.as_posix()) if want_zh
                            else ("Serial tool not found: %s (put it there)" % rel.as_posix()))
    want_new = bool(new)
    is_scomm = exe.name.lower() == "scomm.exe"
    cls = "SCOMM" if is_scomm else ""
    existing = _proc_pids(exe.name)
    live = _serial_live_pidsZMLM88(set(existing), cls)
    if existing and not live:
        # 进程在、窗口没了：给它两秒把窗口建出来（可能是正在启动），还不行就是空壳，清掉重开
        end = time.time() + 2.0
        while time.time() < end and not live:
            time.sleep(0.3)
            live = _serial_live_pidsZMLM88(set(existing), cls)
        if not live:
            for _z in existing:
                if _z == _SERIAL_LAST_LAUNCH["pid"] and time.time() - _SERIAL_LAST_LAUNCH["t"] < 10:
                    continue                 # 刚起的那位还在建窗口，别动它
                _serial_kill_pidZMLM88(_z)
            existing = []
    pids = set(live)
    already = bool(live)                     # 已经开着（有窗）就不再开第二个，直接把它叫到前面
    blocked = False                          # 双击但间隔太近，当误触
    if not already or want_new:
        with _SERIAL_LOCK:                   # 两次请求撞到一起时，只让一个人起进程
            exist_now = _proc_pids(exe.name)
            live_now = _serial_live_pidsZMLM88(set(exist_now), cls) if exist_now else set()
            for _z in exist_now:
                if _z not in live_now:
                    if _z == _SERIAL_LAST_LAUNCH["pid"] and time.time() - _SERIAL_LAST_LAUNCH["t"] < 10:
                        continue
                    _serial_kill_pidZMLM88(_z)
            existing = [p for p in exist_now if p in live_now]
            if existing and not want_new:
                already = True
                pids = set(existing)
            elif want_new and time.time() - _SERIAL_LAST_LAUNCH["t"] < _SERIAL_LAUNCH_GAP:
                blocked = True               # 500ms 内连着来两次「新开」，只认一次
                if existing:
                    already = True
                    pids = set(existing)
            else:
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = 0                        # 先藏着起（等下摆好位置再亮），省得先闪一下
                try:
                    proc = subprocess.Popen([str(exe)], cwd=str(exe.parent), close_fds=True,
                                            startupinfo=si)
                except Exception as exc:
                    raise HTTPException(500, ("串口工具打不开：%s" % exc) if want_zh
                                        else ("Could not start the serial tool: %s" % exc))
                pids = {proc.pid}
                already = False
                _SERIAL_LAST_LAUNCH["t"] = time.time()
                _SERIAL_LAST_LAUNCH["pid"] = proc.pid
                # 先挂「一显示就藏起来」的钩子，再让它有机会 Show（顺序反了就会先闪一下）。中英文都要
                try:
                    _serial_start_show_guardZMLM88(proc.pid)
                except Exception:
                    pass
                if is_scomm:
                    threading.Thread(target=_serial_guardZMLM88, args=(proc.pid, want_zh),
                                     daemon=True).start()
    if is_scomm:
        _serial_start_watcherZMLM88()      # 常驻：谁点 X 都替他把那个框答掉
    # 双击新开的那个：从现有窗口往右下错开，两扇窗各自能点 X
    pos = None
    if want_new and not already:
        pos = _serial_cascade_posZMLM88(set(existing) - set(pids), exe.name)
    # 窗口是进程起来之后才建的：放到后台线程等它出来再摆尺寸、切页、提上来，接口马上返回
    # 已经开着的窗口就别再摆布了（人可能自己调过），只把它叫到前面
    threading.Thread(target=_serial_bring_front, args=(set(pids),),
                     kwargs={"scomm": is_scomm,
                             "pick_page": (not already) and is_scomm,
                             "resize": not already,
                             "pos": pos},
                     daemon=True).start()
    return {"ok": True, "already": already, "new": (not already), "blocked": blocked,
            "exe": str(exe), "fallback": fell_back}


def _serial_cascade_posZMLM88(old_pids: set[int], image: str) -> tuple[int, int] | None:
    """给双击新开的那扇窗算落点：优先摆到现有窗口右边（并排，互不遮挡），放不下再往右下错开 120。"""
    import ctypes
    from ctypes import wintypes
    u = espflash._u()
    scomm = image.lower() == "scomm.exe"
    try:
        hs = (_serial_main_windowsZMLM88(_proc_pids(image), scomm)
              or _serial_main_windowsZMLM88(old_pids, scomm))
        if not hs:
            return None
        r = wintypes.RECT()
        if not u.GetWindowRect(hs[0], ctypes.byref(r)):
            return None
        wa = wintypes.RECT()
        u.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0)      # SPI_GETWORKAREA
        w = r.right - r.left
        side = r.right + 16                                          # 右边并排
        if wa.right and side + w <= wa.right:
            return (side, r.top)
        return (r.left + 120, r.top + 120)                           # 放不下就错开一大步
    except Exception:
        return None


@app.post("/api/tool/serial/close")
def api_close_serialZMLM88(lang: str = ""):
    """一键关掉这种串口工具的所有窗口（网页上右键「串口工具」按钮用）。

    scomm 有时候就是不顺着关（点 X 只弹个框），给一个不依赖它配合的出口：直接结束进程。
    """
    want_zh = str(lang or "").lower().startswith("zh")
    name = "scomm.exe" if (want_zh and SERIAL_ZH_MODE != "hterm") else "hterm.exe"
    pids = _proc_pids(name)
    for pid in pids:
        _serial_kill_pidZMLM88(pid)
    return {"ok": True, "closed": len(pids), "exe": name}


@app.get("/api/flash/jobs")
def api_flash_jobsZMLM88(limit: int = 20, job_id: str = ""):
    with LOCK:
        items = list(reversed(_jobs_load().get("items", [])))
        if job_id:
            items = [it for it in items if it.get("id") == job_id]
        return {"items": items[:max(1, min(limit, 200))]}


@app.post("/api/flash/jobs")
async def api_flash_createZMLM88(request: Request):
    """建一条烧录任务：本机立刻开始干活（同一时间只允许一条）。"""
    body = await request.json()
    mode = str(body.get("mode") or "prepare").strip().lower()
    if mode not in ("prepare", "inject"):
        raise HTTPException(400, "mode 只能是 prepare（只唤出并填好）或 inject（真的注入）")

    editor = str(body.get("editor") or "未署名")[:40]

    file_rel = str(body.get("file") or "").strip().replace("\\", "/").lstrip("/")
    if file_rel:
        if not file_rel.startswith("hex/"):
            raise HTTPException(400, "file 必须是 hex/ 下的文件")
        target = (HEX_DIR / file_rel[4:]).resolve()
        try:
            target.relative_to(HEX_DIR.resolve())
        except Exception:
            raise HTTPException(400, "附件路径不合法")
        if not target.is_file():
            raise HTTPException(404, "附件不在 hex 目录里，先上传")

    channel = str(body.get("channel") or "A").upper()[:1]
    if channel not in ("A", "B"):
        raise HTTPException(400, "通道只能是 A 或 B")
    raw_no = body.get("image_no")
    if raw_no is None or str(raw_no).strip() == "":
        image_no = None            # 这一类没有镜像号（比如乐鑫段的表头里就没有这一列）
    else:
        try:
            image_no = int(raw_no)
        except Exception:
            raise HTTPException(400, "镜像号必须是数字")
        if not (0 <= image_no <= 9999):
            raise HTTPException(400, "镜像号范围 0–9999")

    job = {
        "id": _new_job_id(),
        "status": "pending",
        "mode": mode,
        "created_at": _now(),
        "editor": editor,
        "lang": "en" if str(body.get("lang") or "").lower().startswith("en") else "zh",
        "row": int(body.get("row") or 0),
        "ref": str(body.get("ref") or "").upper()[:10],
        "product": str(body.get("product") or "")[:80],
        "version": str(body.get("version") or "")[:40],
        "mcu": str(body.get("mcu") or "")[:40],
        "group": str(body.get("group") or "")[:60],
        "note": str(body.get("note") or "")[:200],
        "config": str(body.get("config") or "")[:600],
        "file": file_rel,
        "image_no": image_no,
        "channel": channel,
        "started_at": None,
        "finished_at": None,
        "elapsed": None,
        "message": "",
        "log_tail": "",
    }

    with LOCK:
        data = _jobs_load()
        busy = [it for it in data["items"] if it.get("status") in ("pending", "running")]
        if busy:
            b = busy[0]
            raise HTTPException(409, f"还有一条任务没结束（{b['id']} · {b['status']}），等它跑完再提交；"
                                     f"确认它已经不会结束时，点「任务详情」里的「强制结束」")
        data["items"].append(job)
        _jobs_save(data)

    _auditZMLM88({"time": job["created_at"], "editor": editor, "action": "flash_job", "job": job["id"],
            "mode": mode, "image_no": image_no, "channel": channel,
            "version": job["version"], "mcu": job["mcu"], "file": job["file"],
            "ip": request.client.host if request.client else None})

    threading.Thread(target=_run_job, args=(job,), name=f"flash-{job['id']}", daemon=True).start()
    return {"ok": True, "job": job}


@app.post("/api/flash/jobs/{job_id}/cancel")
def api_flash_cancelZMLM88(job_id: str):
    with LOCK:
        data = _jobs_load()
        job = _job_find(data, job_id)
        if not job:
            raise HTTPException(404, "任务不存在")
        if job["status"] not in ("pending", "running"):
            raise HTTPException(400, f"任务已经是 {job['status']}，不需要取消")
        job["status"] = "canceled"
        job["finished_at"] = _now()
        job["message"] = "已人工强制结束（烧录软件那边要自己看住）"
        _jobs_save(data)
        return {"ok": True, "job": job}


@app.get("/api/flash/hex")
def api_flash_hex_listZMLM88(note: str = "", chip: str = "", time: str = ""):
    """「附件」列用的清单（firmware 目录里已有的文件）。

    带 note/chip/time 时只回这一行对得上的文件：按「芯片_文件_时间」的前缀匹配，
    时间不参与比对（同一行重传会换时间戳），老名字（只按文件那格起名）也照样能对上。
    """
    prefix = _hex_prefixZMLM88(note, chip) if (note or chip) else ""
    items = []
    if HEX_DIR.exists():
        for p in sorted(HEX_DIR.rglob("*")):
            try:
                if not p.is_file():
                    continue
                rel = p.relative_to(HEX_DIR).as_posix()
                st = p.stat()
            except Exception:
                continue
            if prefix and not p.stem.lower().startswith(prefix.lower()):
                continue
            items.append({
                "path": "hex/" + rel,
                "name": p.name,
                "size": st.st_size,
                "mtime": dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            })
            if len(items) >= 500:
                break
    return {"ok": True, "dir": str(HEX_DIR), "prefix": prefix, "items": items}


@app.post("/api/flash/hex")
async def api_flash_hex_uploadZMLM88(request: Request, name: str = "", note: str = "",
                               chip: str = "", time: str = ""):
    """上传一个附件，直接落进 firmware 目录（单机模式：不用再推送到别的机器）。

    原始字节当请求体，免装 python-multipart：
        POST /api/flash/hex?name=a.fwpkg&chip=WS63&note=xf_at&time=2026-12-08 07:30:45  body=文件内容
    名字 = 芯片_编译烧录文件_时间 + 原后缀；芯片或时间没给就退回只按文件那格起名。
    """
    fname = Path(str(name or request.query_params.get("filename") or "")).name
    if not fname:
        raise HTTPException(400, "缺少文件名参数 name")
    if Path(fname).suffix.lower() not in HEX_SUFFIX:
        raise HTTPException(400, f"不支持的附件类型：{Path(fname).suffix or '（无扩展名）'}")

    raw = await request.body()
    if not raw:
        raise HTTPException(400, "文件是空的")
    if len(raw) > 128 * 1024 * 1024:
        raise HTTPException(400, "文件超过 128MB")

    HEX_DIR.mkdir(parents=True, exist_ok=True)
    want = _hex_name_forZMLM88(note, fname, chip, time)
    target = (HEX_DIR / want).resolve()
    try:
        target.relative_to(HEX_DIR.resolve())
    except Exception:
        raise HTTPException(400, "必须放在 hex 目录内")
    if target.exists():
        bak = target.with_name(target.name + "." + dt.datetime.now().strftime("%Y%m%d-%H%M%S") + ".bak")
        shutil.copy2(target, bak)
    target.write_bytes(raw)
    _auditZMLM88({"action": "flash_hex_upload", "path": "hex/" + target.name, "size": len(raw),
            "ip": request.client.host if request.client else None})
    return {"ok": True, "path": "hex/" + target.name, "name": target.name, "size": len(raw)}


@app.get("/api/flash/file")
def api_flash_fileZMLM88(path: str = ""):
    """下载 hex 目录里的附件（网页「hex下载」列用），或固件库里的配置文件。"""
    rel = str(path or "").replace("\\", "/").lstrip("/")
    if rel.startswith("hex/"):
        base, rel = HEX_DIR, rel[4:]
    else:
        base = Path(flasher.DEFAULT_FIRMWARE_DIR)
        rel = rel[4:] if rel.startswith("lib/") else rel
    target = (base / rel).resolve()
    try:
        target.relative_to(base.resolve())
    except Exception:
        raise HTTPException(400, "路径不合法")
    if not target.is_file():
        raise HTTPException(404, "文件不存在")
    return FileResponse(str(target), filename=target.name, media_type="application/octet-stream")


app.mount("/static", StaticFiles(directory=str(ROOT / "app" / "static")), name="static")


@app.middleware("http")
async def _no_cache_front(request: Request, call_next):
    """前端三件套（html/css/js）一律不让浏览器存缓存：改完刷新就是新的，避免吃到旧的 app.js。"""
    resp = await call_next(request)
    p = request.url.path
    if p == "/" or p.endswith((".html", ".js", ".css")):
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
    return resp


@app.get("/")
def index():
    return FileResponse(str(ROOT / "app" / "static" / "index.html"))