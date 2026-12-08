# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/check.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   Free for personal / non-commercial use; commercial use or redistribution
#   needs written permission; do not remove the copyright notice or build fingerprint.
# ---------------------------------------------------------------------------
# -*- coding: utf-8 -*-
"""Local self-check: reports in one pass whether everything is installed, whether
it can run, and what to do next.

Called automatically at the end of install.bat, and can be run at any time:
    .venv\\Scripts\\python.exe -m app.check
Exit code 0 = ready to go, 1 = something still needs attention (listed below).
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
    print(" ZMLM88 firmware record table - single-PC self-check")
    print("=" * 62)
    print(" %-11s: %s" % ("Project", ROOT))
    print(" %-11s: %s" % ("Python", sys.version.split()[0]))

    try:
        import fastapi, uvicorn, openpyxl          # noqa: F401
        print(" %-11s: fastapi / uvicorn / openpyxl OK" % "Web deps")
    except Exception as exc:
        print(" %-11s: MISSING (%s)" % ("Web deps", exc))
        problems.append("web dependencies are incomplete - run install.bat again")

    try:
        import pywinauto                            # noqa: F401
        print(" %-11s: pywinauto installed" % "Flash deps")
    except Exception as exc:
        print(" %-11s: MISSING (%s)" % ("Flash deps", exc))
        problems.append("pywinauto is missing - run install.bat again")

    for name, p in (("data", data), ("logs", ROOT / "logs")):
        print(" %-11s: %s  %s" % ("Dir " + name, p, "exists" if p.is_dir() else "[MISSING]"))
        if not p.is_dir():
            problems.append("%s directory does not exist" % name)
            p.mkdir(parents=True, exist_ok=True)

    xlsx = os.getenv("ZMLM88_XLSX") or ""
    if xlsx:
        target = Path(xlsx)
        ok = target.is_file()
        print(" %-11s: %s  %s (from .env)" % ("Workbook", target, "exists" if ok else "[NOT FOUND]"))
        if not ok:
            problems.append("the file ZMLM88_XLSX points to does not exist")
    else:
        cands = sorted(p for p in data.glob("*.xlsx") if not p.name.startswith("~$"))
        if len(cands) == 1:
            print(" %-11s: %s  exists" % ("Workbook", cands[0]))
        elif not cands:
            print(" %-11s: no .xlsx under data  [MISSING]" % "Workbook")
            problems.append("copy an .xlsx into %s" % data)
        else:
            print(" %-11s: %d .xlsx files under data  [CANNOT TELL WHICH ONE]" % ("Workbook", len(cands)))
            for c in cands:
                print("              - %s" % c.name)
            problems.append("more than one .xlsx under data - set ZMLM88_XLSX=<full path> in .env")

    from . import flasher
    from . import stm32prog
    from . import stcubeprog

    hexdir = Path(flasher.DEFAULT_HEX_DIR)
    # .gitkeep 之类的占位不算附件，只有真正上传的固件才计数
    n_hex = len([p for p in hexdir.glob("*")
                 if p.is_file() and not p.name.startswith(".")]) if hexdir.is_dir() else 0
    print(" %-11s: %s  %s (%d files)" % ("Firmware", hexdir,
                                        "exists" if hexdir.is_dir() else "[MISSING]", n_hex))
    if not hexdir.is_dir():
        notes.append("firmware folder is missing: uploading from the web UI creates it, "
                     "but the flashers may not find it until then")

    serial = ROOT / "sdk" / "hterm088-windows" / "hterm.exe"
    serial_zh = ROOT / "sdk" / "scomm" / "scomm.exe"
    zh_mode = (os.getenv("ZMLM88_SERIAL_ZH", "scomm") or "scomm").strip().lower()
    print(" %-11s: %s  %s (English UI)" % ("Serial", serial,
                                          "exists" if serial.is_file() else "[NOT FOUND]"))
    print(" %-11s: %s  %s (Chinese UI, .env ZMLM88_SERIAL_ZH=%s, falls back to hterm)"
          % ("Serial", serial_zh,
             "exists" if serial_zh.is_file() else "[NOT FOUND]", zh_mode))
    if not serial.is_file() and not (zh_mode != "hterm" and serial_zh.is_file()):
        notes.append("no serial tool found: the Serial tool button needs "
                     "sdk\\hterm088-windows\\hterm.exe (English UI) and, for the Chinese UI, "
                     "sdk\\scomm\\scomm.exe (or set ZMLM88_SERIAL_ZH=hterm in .env)")

    stm = stm32prog.cli_pathZMLM88()
    try:
        gui = stcubeprog.exe_path()
    except Exception:
        gui = None
    if gui is not None:
        jre = "JRE complete" if stcubeprog.jre_okZMLM88() else "JRE incomplete [run tools\\fix-st-jre.ps1]"
        print(" %-11s: %s  exists (%s)" % ("STM32 tool", gui, jre))
        if not stcubeprog.jre_okZMLM88():
            problems.append("STM32CubeProgrammer's bundled JRE is incomplete, the GUI will not start: "
                            "run tools\\fix-st-jre.ps1")
    elif stm is not None:
        print(" %-11s: %s  exists (CLI only; STM32CubeProgrammer.exe is missing)"
              % ("STM32 tool", stm))
        notes.append("STM32 injection opens the GUI: make sure STM32CubeProgrammer.exe sits in %s"
                     % stcubeprog.TOOL_DIR.as_posix())
    else:
        print(" %-11s: [NOT INSTALLED] (optional - only needed for STM32)" % "STM32 tool")
        notes.append("to flash STM32 with ST's official tool, install SetupSTM32CubeProgrammer_*.exe "
                     "into %s (relative to the project root), or set ZMLM88_STM32_GUI=<full path> in .env"
                     % stcubeprog.TOOL_DIR.as_posix())

    print(" %-11s: %d  %s" % ("Port", port, "[ALREADY IN USE]" if port_busyZMLM88(port) else "free"))
    if port_busyZMLM88(port):
        notes.append("port %d is in use: run stop.bat first, or start.bat --port 8088" % port)

    pwd = os.getenv("ZMLM88_PASSWORD") or ""
    print(" %-11s: %s" % ("Password", "set" if pwd else "not set (fine for local use only)"))

    print("-" * 62)
    for n in notes:
        print(" - note: " + n)
    if problems:
        for p in problems:
            print(" x TODO: " + p)
        print("-" * 62)
        print(" %d item(s) still need attention. Fix them and run this check again." % len(problems))
        return 1

    print(" All good. Start   : start.bat")
    print(" Open in browser   : http://127.0.0.1:%d/" % port)
    print("=" * 62)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())