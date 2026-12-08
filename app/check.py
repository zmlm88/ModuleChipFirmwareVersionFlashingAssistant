# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/check.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
# ---------------------------------------------------------------------------
# -*- coding: utf-8 -*-
"""本机自检：把「装好了没 / 能不能跑 / 下一步做什么」一次说清楚。

由 install.bat 结束时自动调用，也可以随时自己跑：
    .venv\\Scripts\\python.exe -m app.check
退出码 0 = 一切就绪，1 = 还有问题（看下面列出的项）。
"""
from __future__ import annotations

import os
import socket
import sys
from pathlib import Path

from .env import ROOT, load_envZMLM88


def port_busyZMLM88(port: int) -> bool:
    s = socket.socket()
    try:
        s.bind(("0.0.0.0", port))
        return False
    except OSError:
        return True
    finally:
        s.close()


def main() -> int:
    env = load_envZMLM88()
    port = int(env.get("ZMLM88_PUBLIC_PORT") or os.getenv("ZMLM88_PUBLIC_PORT") or 9494)
    data = ROOT / "data"
    problems: list[str] = []
    notes: list[str] = []

    print()
    print("=" * 62)
    print(" ZMLM88 软件记录 · 单机版自检")
    print("=" * 62)
    print(" 项目目录 : %s" % ROOT)
    print(" Python   : %s" % sys.version.split()[0])

    try:
        import fastapi, uvicorn, openpyxl          # noqa: F401
        print(" 网页依赖 : fastapi / uvicorn / openpyxl 齐全")
    except Exception as exc:
        print(" 网页依赖 : 缺失（%s）" % exc)
        problems.append("网页依赖没装齐，重跑 install.bat")

    try:
        import pywinauto                            # noqa: F401
        print(" 烧录依赖 : pywinauto 已装")
    except Exception as exc:
        print(" 烧录依赖 : 缺失（%s）" % exc)
        problems.append("烧录依赖没装（pywinauto），重跑 install.bat")

    for name, p in (("data", data), ("logs", ROOT / "logs")):
        print(" 目录 %-5s: %s  %s" % (name, p, "存在" if p.is_dir() else "【缺失】"))
        if not p.is_dir():
            problems.append("%s 目录不存在" % name)
            p.mkdir(parents=True, exist_ok=True)

    xlsx = os.getenv("ZMLM88_XLSX") or ""
    if xlsx:
        target = Path(xlsx)
        ok = target.is_file()
        print(" 表格文件 : %s  %s（.env 指定）" % (target, "存在" if ok else "【找不到】"))
        if not ok:
            problems.append("ZMLM88_XLSX 指向的文件不存在")
    else:
        cands = sorted(p for p in data.glob("*.xlsx") if not p.name.startswith("~$"))
        if len(cands) == 1:
            print(" 表格文件 : %s  存在" % cands[0])
        elif not cands:
            print(" 表格文件 : data 下没有 xlsx 【缺失】")
            problems.append("把 xlsx 复制到 %s" % data)
        else:
            print(" 表格文件 : data 下有 %d 份 xlsx 【无法确定用哪份】" % len(cands))
            for c in cands:
                print("            - %s" % c.name)
            problems.append("data 下有多份 xlsx，请在 .env 写 ZMLM88_XLSX=完整路径")

    from . import flasher
    from . import stm32prog
    from . import stcubeprog

    hexdir = Path(flasher.DEFAULT_HEX_DIR)
    n_hex = len([p for p in hexdir.glob("*") if p.is_file()]) if hexdir.is_dir() else 0
    print(" 附件目录 : %s  %s（%d 个文件）" % (hexdir, "存在" if hexdir.is_dir() else "【不存在】", n_hex))
    if not hexdir.is_dir():
        notes.append("附件目录不存在：网页「附件」列上传时会自动建，但烧录软件可能也读不到")

    serial = ROOT / "sdk" / "hterm088-windows" / "hterm.exe"
    serial_zh = ROOT / "sdk" / "scomm" / "scomm.exe"
    zh_mode = (os.getenv("ZMLM88_SERIAL_ZH", "scomm") or "scomm").strip().lower()
    print(" 串口工具 : %s  %s（英文界面用）" % (serial, "存在" if serial.is_file() else "【找不到】"))
    print(" 串口工具 : %s  %s（中文界面用，.env 的 ZMLM88_SERIAL_ZH=%s，缺了会退回 hterm）"
          % (serial_zh, "存在" if serial_zh.is_file() else "【找不到】", zh_mode))
    if not serial.is_file() and not (zh_mode != "hterm" and serial_zh.is_file()):
        notes.append("没有串口工具：网页「串口工具」按钮要 sdk\\hterm088-windows\\hterm.exe（英文），"
                     "中文界面默认还要 sdk\\scomm\\scomm.exe（或在 .env 里把 ZMLM88_SERIAL_ZH 设成 hterm）")

    stm = stm32prog.cli_pathZMLM88()
    try:
        gui = stcubeprog.exe_path()
    except Exception:
        gui = None
    if gui is not None:
        jre = "JRE 完整" if stcubeprog.jre_okZMLM88() else "JRE 缺件【跑 tools\\fix-st-jre.ps1】"
        print(" STM32 工具 : %s  存在（%s）" % (gui, jre))
        if not stcubeprog.jre_okZMLM88():
            problems.append("STM32CubeProgrammer 自带 JRE 不全，图形界面起不来：跑 tools\\fix-st-jre.ps1")
    elif stm is not None:
        print(" STM32 工具 : %s  存在（只找到 CLI；图形界面缺 STM32CubeProgrammer.exe）" % stm)
        notes.append("STM32 注入要开图形界面：确认 %s 这一层有 STM32CubeProgrammer.exe"
                     % stcubeprog.TOOL_DIR.as_posix())
    else:
        print(" STM32 工具 : 【没装】（可选，只烧 STM32 才要）")
        notes.append("想用 ST 官方工具烧 STM32：把 SetupSTM32CubeProgrammer_*.exe 装到 %s（相对项目根），"
                     "或在 .env 写 ZMLM88_STM32_GUI=完整路径" % stcubeprog.TOOL_DIR.as_posix())

    print(" 访问端口 : %d  %s" % (port, "【已被占用】" if port_busyZMLM88(port) else "空闲"))
    if port_busyZMLM88(port):
        notes.append("端口 %d 已被占用：先 stop.bat，或 start.bat --port 8088" % port)

    pwd = os.getenv("ZMLM88_PASSWORD") or ""
    print(" 访问密码 : %s" % ("已设置" if pwd else "未设置（本机自用可以不管）"))

    from . import adslot
    ad = adslot._settings()
    if not ad["enabled"]:
        print(" 广告位   : 已关闭（ZMLM88_AD_ENABLE=0）")
    else:
        print(" 广告位   : %s（每 %d 秒拉一次，不联网就自动留空）"
              % (adslot.raw_url(ad["url"]), ad["refresh"]))

    print("-" * 62)
    for n in notes:
        print(" · 提示：" + n)
    if problems:
        for p in problems:
            print(" × 待处理：" + p)
        print("-" * 62)
        print(" 还有 %d 项要处理，处理完重跑本脚本。" % len(problems))
        return 1

    print(" 一切就绪。启动：start.bat")
    print(" 浏览：http://127.0.0.1:%d/" % port)
    print("=" * 62)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())