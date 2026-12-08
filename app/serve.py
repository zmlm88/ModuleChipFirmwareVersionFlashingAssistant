# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/serve.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
# ---------------------------------------------------------------------------
# -*- coding: utf-8 -*-
"""单机启动器：一个 Python 进程就把网页服务跑起来（不需要 nginx，也没有额外的 Agent）。

    http://127.0.0.1:9494/          本机浏览器
    http://<本机局域网 IP>:9494/     同一网段的其他电脑（防火墙要放行入站）

端口、密码、表格文件都读项目根的 .env（没有该文件就用默认值）。

用法：
    start.bat                              # 双击，最省事
    .venv\\Scripts\\python.exe -m app.serve  # 等价
    ... -m app.serve --port 8088            # 换个端口
    ... -m app.serve --host 127.0.0.1       # 只允许本机访问
    ... -m app.serve --no-browser           # 不自动开浏览器
"""
from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path

from .env import ROOT


def lan_ipsZMLM88() -> list[str]:
    ips: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                ips.add(ip)
    except Exception:
        pass
    try:                                     # 兜底：UDP 探一下出口网卡地址（不发包）
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    return sorted(ips)


def port_freeZMLM88(host: str, port: int) -> bool:
    s = socket.socket()
    try:
        s.bind((host if host not in ("0.0.0.0", "") else "0.0.0.0", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="ZMLM88 软件记录：本机直接跑（单机模式）")
    ap.add_argument("--host", default=os.getenv("ZMLM88_HOST", ""), help="监听地址，默认 0.0.0.0（局域网可访问）")
    ap.add_argument("--port", type=int, default=0, help="端口，默认取 .env 的 ZMLM88_PUBLIC_PORT，再默认 9494")
    ap.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    ap.add_argument("--reload", action="store_true", help="改代码自动重载（调试用）")
    args = ap.parse_args()

    host = args.host or "0.0.0.0"
    port = args.port or int(os.getenv("ZMLM88_PUBLIC_PORT") or 9494)

    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))

    if not port_freeZMLM88(host, port):
        print(f"[错误] {host}:{port} 已被占用。换端口：start.bat --port 8088")
        print(f"       查占用：netstat -ano | findstr :{port}")
        return 2

    import uvicorn                      # 延迟导入，报错更友好
    from . import adslot, flasher
    from .env import build_id, signature
    from .main import app as fastapi_app, XLSX, PASSWORD, HEX_DIR

    bar = "=" * 62
    print(bar)
    print(" ZMLM88 软件记录 · 单机版（xlsx 编辑 + 烧录，全部在本机）")
    print(" 作者     : zmlm88 <zmlm88@126.com>   许可见 LICENSE")
    print(" 构建指纹 : %s   （源码改动即变，用于核对来源）" % f"zmlm88:{build_id()}  sig {signature()}")
    print(bar)
    print(" 表格文件 : %s  %s" % (XLSX, "存在" if Path(XLSX).is_file() else "【还没放进去！】"))
    print(" 数据目录 : %s" % (ROOT / "data"))
    print(" 附件目录 : %s  %s" % (HEX_DIR, "存在" if Path(HEX_DIR).is_dir() else "【不存在，上传时会自动建】"))
    print(" 访问密码 : %s" % ("已设置（浏览器会弹账号密码框）" if PASSWORD else "未设置"))
    cfg_ad = adslot._settings()
    if not cfg_ad["enabled"]:
        ad_txt = "关"
    elif cfg_ad["refresh"] > 0:
        ad_txt = "启动时已拉取，之后每 %d 秒重拉" % cfg_ad["refresh"]
    else:
        ad_txt = "启动时已拉取（本次不再重拉）"
    print(" 广告位   : %s" % ad_txt)
    print(" 监听地址 : %s:%d" % (host, port))
    print(" 本机访问 : http://127.0.0.1:%d/" % port)
    if host in ("0.0.0.0", "::"):
        for ip in lan_ipsZMLM88():
            print(" 局域网   : http://%s:%d/   （防火墙要放行 %d 入站）" % (ip, port, port))
    print(bar)
    print(" Ctrl+C 停止服务。日志就是本窗口输出。")
    print()

    if not Path(XLSX).is_file():
        print("[提醒] data 目录里没有 xlsx：页面能打开但读不到表。把表格放到 %s 再刷新。" % (ROOT / "data"))

    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:%d/" % port)).start()

    adslot.startZMLM88()                  # 广告位后台线程：每 N 秒拉一次远端 txt
    try:
        from . import main as _m
        _m._serial_start_watcherZMLM88()  # 常驻看门：scomm 点 X 弹「关闭按钮默认操作」时替人答掉
    except Exception:
        pass

    if args.reload:
        uvicorn.run("app.main:app", host=host, port=port, reload=True, app_dir=str(ROOT), log_level="info")
    else:
        uvicorn.run(fastapi_app, host=host, port=port, workers=1, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())