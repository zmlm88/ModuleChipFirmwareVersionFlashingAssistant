#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""给记录表加一列「所属项目」（xlsx 文件级改动）。

为什么要这个脚本：网页的保存接口只写“值”，写不了样式和合并区。
在网页里录项目名没问题，但新加的那一列会丢边框、列宽还是默认的、
上面几条整行横幅（标题、段间空行、表底联系方式）也只铺到原来那一列为止，
Excel 里打开就是右边缺一块。所以列的“结构”交给这个脚本一次性做好。

做的事（每一步都幂等，跑两遍不会重复加列、不会重复合并）：

  1. 复制最后一列（现在的时间列）的字体、边框、对齐、数字格式到新列；
  2. 新列列宽设成 18；
  3. 结束在最后一列的整行横幅合并区，一并延伸到新列
     （标题、段与段之间的空行、表底那行联系方式）；
  4. 每个表头行的新列写上「所属项目」。

什么时候需要跑：表里还没有「所属项目」列的时候跑一次。
表里已经有这一列了就直接退出，不动文件。

用法（在项目根目录）：

    .venv\\Scripts\\python.exe scripts\\add-project-column.py
    .venv\\Scripts\\python.exe scripts\\add-project-column.py --dry-run
    .venv\\Scripts\\python.exe scripts\\add-project-column.py D:\\path\\to\\表.xlsx

跑之前把 Excel 关掉（文件被占着写不进去），脚本会先把原文件备份到
data\\backups\\，备份名带时间戳。
"""

from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
from copy import copy
from pathlib import Path

try:
    import openpyxl
    from openpyxl.cell.cell import MergedCell
    from openpyxl.utils import get_column_letter
except Exception:                                     # pragma: no cover
    sys.exit("需要 openpyxl：先跑 install.bat，或 pip install openpyxl")

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_XLSX = ROOT / "data" / "zmlm88-software-records.xlsx"
BACKUP_DIR = ROOT / "data" / "backups"

HEADER_TEXT = "所属项目"
HEADER_WIDTH = 18

# 表头认词：跟 app/main.py 里的 HEADER_KEYS 是同一套写法（空格去掉、忽略大小写）
MCU_WORDS = {"芯片", "chip", "chips", "mcu", "芯片型号", "芯片/模组", "模组", "device"}
OTHER_WORDS = {
    "固件文件", "编译烧录文件", "烧录文件", "程序文件", "文件",
    "firmwarefile", "firmware", "file", "binfile", "hexfile",
    "备注", "注释", "说明", "版本说明", "镜像注释", "镜像的注释",
    "note", "notes", "remark", "remarks", "comment", "comments", "description",
    "时间", "日期", "更新时间", "time", "date", "datetime",
    "镜像号", "镜像编号", "版本号", "imageno", "image", "version",
    "烧入渠道", "烧录渠道", "烧入通道", "烧录通道", "通道", "channel", "port",
}
PROJECT_WORDS = {"所属项目", "所属项目名称", "项目", "项目名称", "project", "projects"}


def norm(v) -> str:
    return "".join(str(v or "").split()).lower()


def peek(ws, r: int, c: int):
    cell = ws._cells.get((r, c))
    return None if cell is None else cell.value


def header_rows_of(ws) -> list[int]:
    """哪些行是表头行：一行里既有「芯片」类表头、又有别的表头词。

    只看文字，不依赖合并区 —— 表里加一段新品类也照样认出来。
    """
    out: list[int] = []
    for r in range(1, (ws.max_row or 1) + 1):
        has_mcu = has_other = has_proj = False
        for c in range(1, (ws.max_column or 1) + 1):
            t = norm(peek(ws, r, c))
            if not t:
                continue
            if t in MCU_WORDS:
                has_mcu = True
            elif t in PROJECT_WORDS:
                has_proj = True
            elif t in OTHER_WORDS:
                has_other = True
        if has_mcu and (has_other or has_proj):
            out.append(r)
    return out


def last_data_col_of(ws, header_rows: list[int]) -> int | None:
    """表头最右边那一列（现在的时间列）。认不出表头就返回 None。"""
    last = None
    for r in header_rows:
        for c in range(1, (ws.max_column or 1) + 1):
            t = norm(peek(ws, r, c))
            if t and (t in MCU_WORDS or t in OTHER_WORDS or t in PROJECT_WORDS):
                last = c if last is None else max(last, c)
    return last


def unmerge_tolerant(ws, r1: int, c1: int, r2: int, c2: int) -> None:
    """解开一个合并区，怎么做都不抛错（openpyxl 原生的 unmerge 遇到残缺的占位格会 KeyError）。"""
    for m in list(ws.merged_cells.ranges):
        if (m.min_row, m.min_col, m.max_row, m.max_col) == (r1, c1, r2, c2):
            try:
                ws.merged_cells.remove(m)
            except Exception:
                pass
            break
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            if (r, c) == (r1, c1):
                continue                          # 左上角那格是真数据，留着
            ws._cells.pop((r, c), None)


def ensure_blank_cell(ws, r: int, c: int):
    """新列上要能写：原来没有这格就先造一个空格子出来。"""
    cur = ws._cells.get((r, c))
    if cur is None:
        return ws.cell(row=r, column=c)
    if isinstance(cur, MergedCell):
        return None                               # 落在合并区里，不碰
    return cur


def migrate_sheet(ws, dry_run: bool) -> tuple[bool, list[str]]:
    log: list[str] = []
    heads = header_rows_of(ws)
    if not heads:
        return False, ["没认出表头行（需要「芯片」+ 至少一个别的表头词），跳过这张表"]

    last = last_data_col_of(ws, heads)
    if last is None:
        return False, ["没认出最右边的数据列，跳过"]

    # 已经加过了？
    for r in heads:
        for c in range(last, last + 2):
            if norm(peek(ws, r, c)) in PROJECT_WORDS:
                return False, [f"第 {r} 行第 {get_column_letter(c)} 列已经是「{HEADER_TEXT}」，这张表不用改"]

    new_col = last + 1
    src_letter, dst_letter = get_column_letter(last), get_column_letter(new_col)
    log.append(f"表头行 {heads}，最后一列 {src_letter} → 新列 {dst_letter}")

    # 1) 样式：把最后一列的字体/边框/对齐/数字格式整套搬过来
    copied = 0
    for r in range(1, (ws.max_row or 1) + 1):
        src = ws._cells.get((r, last))
        if src is None or isinstance(src, MergedCell):
            continue
        dst = ensure_blank_cell(ws, r, new_col)
        if dst is None or isinstance(dst, MergedCell):
            continue
        if src.has_style:
            dst._style = copy(src._style)
        dst.number_format = src.number_format
        copied += 1
    log.append(f"样式从上往下搬了 {copied} 格")

    # 2) 表头文字
    for r in heads:
        if dry_run:
            continue
        cell = ensure_blank_cell(ws, r, new_col)
        if cell is not None and not isinstance(cell, MergedCell):
            cell.value = HEADER_TEXT
    log.append(f"{len(heads)} 个表头行写上「{HEADER_TEXT}」")

    # 3) 结束在最后一列的整行横幅，延伸到新列（标题 / 段间空行 / 表底那行）
    ext = [(m.min_row, m.min_col, m.max_row, m.max_col)
           for m in list(ws.merged_cells.ranges) if m.max_col == last]
    for (r1, c1, r2, c2) in ext:
        log.append(f"合并区 {get_column_letter(c1)}{r1}:{get_column_letter(c2)}{r2}"
                   f" → {get_column_letter(c1)}{r1}:{dst_letter}{r2}")
        if dry_run:
            continue
        unmerge_tolerant(ws, r1, c1, r2, c2)
        ws.merge_cells(start_row=r1, start_column=c1, end_row=r2, end_column=new_col)

    # 4) 列宽。视觉上跟「时间」那种短列差不多，够放下项目名
    if not dry_run:
        dim = ws.column_dimensions[dst_letter]
        log.append(f"列宽 {dst_letter} = {HEADER_WIDTH}（原来是 {dim.width or '默认'}）")
        dim.width = HEADER_WIDTH

    return True, log


def main() -> int:
    ap = argparse.ArgumentParser(description="给记录表加一列「所属项目」（幂等）")
    ap.add_argument("xlsx", nargs="?", default=str(DEFAULT_XLSX), help="xlsx 路径，默认 data/zmlm88-software-records.xlsx")
    ap.add_argument("--dry-run", action="store_true", help="只打印要改什么，不落盘")
    args = ap.parse_args()

    path = Path(args.xlsx).expanduser().resolve()
    if not path.exists():
        print(f"找不到文件：{path}")
        return 2

    wb = openpyxl.load_workbook(path)
    changed = False
    for ws in wb.worksheets:
        print(f"== 工作表 {ws.title}")
        ok, log = migrate_sheet(ws, args.dry_run)
        for one in log:
            print("   " + one)
        changed = changed or ok

    if not changed:
        print("没有需要改的，文件没动。")
        wb.close()
        return 0

    if args.dry_run:
        print("--dry-run：只看了结构，没有写盘。")
        wb.close()
        return 0

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = BACKUP_DIR / f"{path.stem}-{stamp}{path.suffix}"
    shutil.copy2(path, backup)
    print(f"已备份：{backup}")

    try:
        wb.save(path)
    except PermissionError:
        print("写不进去：文件可能正被 Excel 打开着，关掉再跑一次。")
        wb.close()
        return 3
    finally:
        wb.close()
    print(f"已保存：{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())