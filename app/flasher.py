# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/flasher.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
# 作者：zmlm88 <zmlm88@126.com>
# ---------------------------------------------------------------------------
"""烧录任务分派 —— 网页点「注入到编程器」时，由 app.main 在同一个进程里直接调用。

单机模式：网页服务、烧录任务、厂商烧录工具全在同一台 Windows 上，没有服务器、没有轮询、没有网络中转。

按芯片自动分流，每条分支只做一件事：把 文件 + 参数 填进对应工具，**写不写由人点**。

    乐鑫 ESP32 / ESP8266   → app.espflash    (Flash Download Tool)
    华为海思               → app.hisilicon   (BurnTool)
    STM32                  → app.stcubeprog  (STM32CubeProgrammer)
    J-Link（JLink.exe）     → app.jlink       (命令行 + 现生成的 CommanderScript，真写入)
    其它芯片               → 先查本地登记表（data\tools.db）有没有它的 exe，再给对应的话术

工具路径不再只靠代码里的默认值：网页「烧录程序」登记过的 exe 优先，其次环境变量，
最后才用内置的 sdk\\ 相对路径（见 app/toolsdb.py）。

明确不做（也不应该有）的事情：擦除镜像、改 OptionBytes、改写保护、改次数限制。

    from app import flasher
    flasher.runZMLM88({"mode": "prepare", "mcu": "ESP32", "file": "hex/xxx.bin"})

返回 {"status": "ok"|"failed", "elapsed": 秒, "message": 说明, "tail": 日志尾部}
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from .env import ROOT, AUTHOR_MAIL
from . import espflash
from . import hisilicon
from . import stcubeprog
from . import stm32prog

# 面向使用者的兜底话术：不点名具体 exe，统一让联系作者；按界面语言二选一
CONTACT_ZH = f"请联系作者获取更多支持：{AUTHOR_MAIL}"
CONTACT_EN = f"Please contact the author for further support: {AUTHOR_MAIL}"


def want_enZMLM88(job: dict) -> bool:
    """这条任务要不要英文（网页在英文界面下建任务时会带 lang=en）。"""
    return str(job.get("lang") or "").lower().startswith("en")


def M(job: dict, zh: str, en: str) -> str:
    """按任务语言挑一条文案：英文界面只出英文，中文界面只出中文。"""
    return en if want_enZMLM88(job) else zh


def _abs_path(val: str, base: Path = ROOT) -> Path:
    """相对路径一律按项目根（放 start.bat 的那层）算，绝对路径原样用。"""
    p = Path(str(val)).expanduser()
    return p if p.is_absolute() else (base / p)


# 网页「附件」列上传的固件落在这里：默认 data\firmware（跟表格、备份放一起），整包搬走也还能用
HEX_DIR = _abs_path(os.getenv("ZMLM88_HEX_DIR") or "data/firmware")
DEFAULT_HEX_DIR = HEX_DIR            # 旧名字，别处还在引用

# 固件库目录：仅用于 /api/flash/file 读取 lib/ 开头的文件
DEFAULT_FIRMWARE_DIR = _abs_path(os.getenv("ZMLM88_FIRMWARE_DIR") or "data/firmware")


def log(msg: str) -> None:
    print(time.strftime("[%H:%M:%S] ") + msg, flush=True)


def resolve_hexZMLM88(job: dict, hex_dir: Path) -> Path:
    """任务里的附件在本机的真实路径：就是 hex 目录里的那个文件（单机模式不需要下载）。"""
    rel = str(job.get("file") or "").replace("\\", "/").lstrip("/")
    if not rel.startswith("hex/") or not rel[4:]:
        raise RuntimeError(M(job, f"任务里的附件路径不对：{rel or '（空）'}",
                             f"Bad firmware path in this job: {rel or '(empty)'}"))
    dest = (hex_dir / Path(rel[4:]).name)
    if not dest.is_file() or dest.stat().st_size == 0:
        raise RuntimeError(M(job, f"hex 目录里没有 {dest.name}，先在网页「附件」列上传",
                             f"{dest.name} is not in the firmware folder — upload it in the File column first"))
    return dest


# ------------------------------------------------------------------ 对外接口

def runZMLM88(job: dict) -> dict:
    """执行一条烧录任务（网页后端直接调用，阻塞到结束）。

    job 里用到的字段：
        mode      prepare（只开软件、填好参数）/ inject（真的注入）
        mcu       芯片型号，如 ESP32 / WS63 / STM32F030C8T6
        group     表格里的品类名，用来兜底判厂商
        image_no  镜像号（有的工具没有这一列）
        note      镜像的注释
        file      hex/<文件名>，网页「附件」列上传的那个

    返回 {"status": "ok"|"failed", "elapsed": 秒, "message": 说明, "tail": 日志尾部}
    """
    mode = str(job.get("mode") or "prepare").strip().lower()

    # 乐鑫（ESP）走 Flash Download Tool
    if espflash.is_esp(str(job.get("mcu") or ""), str(job.get("group") or "")):
        if job.get("file"):
            try:
                esp_hex = resolve_hexZMLM88(job, HEX_DIR)
            except Exception as exc:
                return {"status": "failed", "elapsed": 0.0, "message": str(exc), "tail": ""}
        else:
            esp_hex = None
        log(f"任务 {job.get('id') or '-'}：乐鑫品类 / {job.get('mcu') or '?'}")
        if esp_hex is None:
            return {"status": "failed", "elapsed": 0.0,
                    "message": M(job,
                                "乐鑫这一行还没上传烧录文件（「附件」列），先在网页上传再点注入",
                                "No firmware file for this ESP row — upload one in the File column, then press Inject"),
                    "tail": ""}
        return espflash.runZMLM88(job, esp_hex, timeout=int(os.getenv("ZMLM88_ESP_TIMEOUT", "90")))

    # 华为海思走 BurnTool（Qt，UIA）
    if hisilicon.is_hs(str(job.get("mcu") or ""), str(job.get("group") or "")):
        if not job.get("file"):
            return {"status": "failed", "elapsed": 0.0,
                    "message": M(job,
                                "华为海思这一行还没上传烧录文件（「附件」列），先在网页上传再点注入",
                                "No firmware file for this HiSilicon row — upload one in the File column, then press Inject"),
                    "tail": ""}
        try:
            hs_file = resolve_hexZMLM88(job, HEX_DIR)
        except Exception as exc:
            return {"status": "failed", "elapsed": 0.0, "message": str(exc), "tail": ""}
        log(f"任务 {job.get('id') or '-'}：华为海思品类 / {job.get('mcu') or '芯片未填'}")
        return hisilicon.runZMLM88(job, hs_file,
                                   timeout=int(os.getenv("ZMLM88_HS_TIMEOUT", "120")))

    # STM32 走 ST 官方的 CubeProgrammer 图形界面：只把 hex 填进「文件路径」，不选芯片、不点开始烧录
    if stm32prog.is_stm32ZMLM88(str(job.get("mcu") or ""), str(job.get("group") or "")):
        if not job.get("file"):
            return {"status": "failed", "elapsed": 0.0,
                    "message": M(job,
                                "STM32 这一行还没上传烧录文件（「附件」列），先在网页上传再点注入",
                                "No firmware file for this STM32 row — upload one in the File column, then press Inject"),
                    "tail": ""}
        try:
            st_file = resolve_hexZMLM88(job, HEX_DIR)
        except Exception as exc:
            return {"status": "failed", "elapsed": 0.0, "message": str(exc), "tail": ""}
        log(f"任务 {job.get('id') or '-'}：STM32 / {job.get('mcu') or '芯片未填'} / {mode}")
        return stcubeprog.runZMLM88(job, st_file, mode=mode,
                                    timeout=int(os.getenv("ZMLM88_STM32_TIMEOUT", "120")))

    mcu = str(job.get("mcu") or "").strip()
    vendor = str(job.get("group") or "").strip()

    # 兜底前先问一下登记表（data\tools.db）：这个品类到底有没有登记过本地 exe？
    # 有登记和没登记，该做的事完全不同 —— 别一律丢一句「没有通道」了事。
    try:
        from . import toolsdb
        hit = toolsdb.get(vendor) if vendor else None
    except Exception:
        hit = None
    if hit and not hit.get("exists"):
        return {"status": "failed", "elapsed": 0.0, "tail": "",
                "message": M(job,
                            f"「{vendor}」登记的烧录程序不在了：{hit.get('exe_path')}\n"
                            f"在网页「烧录程序」里重新传一次。",
                            f"The tool registered for \"{vendor}\" is gone: {hit.get('exe_path')}\n"
                            f"Upload it again under Tools in the web UI.")}

    # J-Link：命令行通道，登记的就是 JLink.exe（网页上传时按文件名自动认出来的）
    if hit and str(hit.get("driver") or "") == "jlink":
        from . import jlink
        if not job.get("file"):
            return {"status": "failed", "elapsed": 0.0, "tail": "",
                    "message": M(job,
                                "这一行还没上传烧录文件（「附件」列），先在网页上传再点注入",
                                "No firmware file for this row — upload one in the File column, then press Inject")}
        try:
            jl_file = resolve_hexZMLM88(job, HEX_DIR)
        except Exception as exc:
            return {"status": "failed", "elapsed": 0.0, "message": str(exc), "tail": ""}
        log(f"任务 {job.get('id') or '-'}：J-Link / {hit.get('display_name') or 'JLink.exe'} / {mode}")
        return jlink.runZMLM88(job, jl_file, hit.get("opts") or {},
                               timeout=int(os.getenv("ZMLM88_JLINK_TIMEOUT", "120")))
    if hit:
        name = Path(str(hit.get("exe_path") or "")).name
        return {"status": "failed", "elapsed": 0.0, "tail": "",
                "message": M(job,
                            f"「{vendor}」的烧录程序已经登记了（{name}），但这个品类还没有自动化通道，"
                            f"注入得你在工具里自己选文件。{CONTACT_ZH}",
                            f"\"{vendor}\" already has a tool registered ({name}), but this category has no "
                            f"automation driver yet — pick the file inside the tool yourself. {CONTACT_EN}")}
    name_hint = vendor or "这个品类"
    return {"status": "failed", "elapsed": 0.0, "tail": "",
            "message": M(job,
                        f"这颗芯片没有对应的烧录通道（{mcu or '芯片未填'}）。\n"
                        f"先在网页「更多 → 烧录程序」里给「{name_hint}」登记它的本地 exe，再点注入。{CONTACT_ZH}",
                        f"No flashing channel for this chip ({mcu or 'chip not filled in'}).\n"
                        f"Register the local exe for \"{name_hint}\" under More → Tools in the web UI, then press "
                        f"Inject again. {CONTACT_EN}")}