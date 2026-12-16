# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/jlink.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
# 作者：zmlm88 <zmlm88@126.com>
# ---------------------------------------------------------------------------
"""SEGGER J-Link 命令行通道 —— JLink.exe + 现生成的 CommanderScript。

跟另外三条通道（乐鑫 / 海思 / ST 的图形界面自动化）不一样：J-Link 本来就是命令行的，
所以这里不需要窗口、不需要 UIA，直接把参数拼成一次 subprocess 调用：

    JLink.exe -Device PY32F030x4 -USB 0 -If SWD -Speed auto -AutoConnect 1 \\
              -NoGui 1 -ExitOnError 1 -CommanderScript <临时 .jlink>

临时 .jlink 文件由本模块按固件路径现写，跑完就删，不需要人准备：

    r
    h
    loadfile "D:\\...\\data\\firmware\\xxx.hex"
    r
    g
    q

参数（-Device / -USB / -If / -Speed / -AutoConnect / -NoGui / -ExitOnError）不写死在代码里，
存在 data\\tools.db 的 flasher_tool.opts 里，网页「烧录程序 → 配置」改的就是它。
-Device 必填：J-Link 不知道芯片型号就选不了 flash 算法，所以只有填了才算就绪。

    from app import jlink
    jlink.exe_path()
    jlink.runZMLM88(job, Path("...hex"), opts, timeout=120)

返回 {"status": "ok"|"failed", "elapsed": 秒, "message": 说明, "tail": 日志尾部}
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
from pathlib import Path

from .env import ROOT

# 用户没登记、环境变量也没给时，按这些位置找（windows 上 J-Link 的默认装法）
DEFAULT_PATHS = (
    r"C:\Program Files\SEGGER\JLink\JLink.exe",
    r"C:\Program Files (x86)\SEGGER\JLink\JLink.exe",
)


def want_enZMLM88(job: dict) -> bool:
    return str(job.get("lang") or "").lower().startswith("en")


def M(job: dict, zh: str, en: str) -> str:
    return en if want_enZMLM88(job) else zh


def exe_path() -> Path:
    """JLink.exe 的解析顺序：登记表 → ZMLM88_JLINK_EXE → sdk\\JLink → 默认安装位置。

    登记表里有的那条是这个品类自己登记的；没有就按通道查，最后才落到默认路径。
    """
    try:
        from . import toolsdb
        p = toolsdb.resolve_path(driver="jlink")
        if p:
            return p
    except Exception:
        pass
    env = str(os.getenv("ZMLM88_JLINK_EXE") or "").strip()
    if env:
        return Path(env)
    bundled = ROOT / "sdk" / "JLink" / "JLink.exe"
    if bundled.is_file():
        return bundled
    for raw in DEFAULT_PATHS:
        p = Path(raw)
        if p.is_file():
            return p
    return Path(DEFAULT_PATHS[0])


def script_text(firmware) -> str:
    """CommanderScript 的内容：复位 → 停住 → 载入固件 → 复位 → 跑 → 退出。

    r    复位并停住
    h    halt
    loadfile "<固件>"     hex/elf/bin（bin 需要另给地址，这里不管）
    r / g  复位后运行
    q    退出
    """
    return 'r\nh\nloadfile "{}"\nr\ng\nq\n'.format(str(firmware))


def build_args(exe, firmware, opts: dict, script_path: Path) -> list[str]:
    """拼命令行。空值的开关就不传，别把 -Device "" 喂给 J-Link。"""
    opts = opts or {}
    args = [str(exe)]
    device = str(opts.get("device") or "").strip()
    if device:
        args += ["-Device", device]
    usb = str(opts.get("usb") or "").strip()
    if usb:
        args += ["-USB", usb]
    iface = str(opts.get("interface") or "").strip()
    if iface:
        args += ["-If", iface]
    speed = str(opts.get("speed") or "").strip()
    if speed:
        args += ["-Speed", speed]
    if str(opts.get("autoconnect", 1)) not in ("0", "", "false", "False"):
        args += ["-AutoConnect", "1"]
    if str(opts.get("nogui", 1)) not in ("0", "", "false", "False"):
        args += ["-NoGui", "1"]
    if str(opts.get("exitonerror", 1)) not in ("0", "", "false", "False"):
        args += ["-ExitOnError", "1"]
    args += ["-CommanderScript", str(script_path)]
    return args


def describe(opts: dict, firmware="") -> str:
    """给人看的一行命令（网页上预览用，不带临时脚本名）。"""
    o = opts or {}
    bits = [f"-Device {o.get('device') or '?'}"]
    if o.get("usb"):
        bits.append(f"-USB {o['usb']}")
    if o.get("interface"):
        bits.append(f"-If {o['interface']}")
    if o.get("speed"):
        bits.append(f"-Speed {o['speed']}")
    for key, flag in (("autoconnect", "-AutoConnect"), ("nogui", "-NoGui"), ("exitonerror", "-ExitOnError")):
        if str(o.get(key, 1)) not in ("0", "", "false", "False"):
            bits.append(f"{flag} 1")
    tail = f' -CommanderScript "<临时脚本>"'
    return "JLink.exe " + " ".join(bits) + tail


def runZMLM88(job: dict, firmware: Path, opts: dict, timeout: int = 120) -> dict:
    """真的烧一次：写临时脚本 → 起 JLink.exe → 等它退出 → 删脚本。

    注意这里跟图形界面那三条通道的区别：J-Link 命令行是自己动手写的，
    所以这是本项目里唯一一条「点了就真写」的通路。写之前页面会二次确认。
    """
    started = time.time()
    firmware = Path(firmware)
    if not firmware.is_file() or firmware.stat().st_size == 0:
        return {"status": "failed", "elapsed": 0.0, "tail": "",
                "message": M(job, f"固件不在：{firmware}", f"Firmware missing: {firmware}")}
    device = str((opts or {}).get("device") or "").strip()
    if not device:
        return {"status": "failed", "elapsed": 0.0, "tail": "",
                "message": M(job,
                            "J-Link 还没填芯片型号（-Device）：在「烧录程序 → 配置」里填好，"
                            "比如 PY32F030x4，再点注入。",
                            "J-Link has no -Device yet: set the chip model under Tools → Configure "
                            "(e.g. PY32F030x4), then press Inject again.")}
    exe = exe_path()
    if not exe.is_file():
        return {"status": "failed", "elapsed": 0.0, "tail": "",
                "message": M(job, f"没找到 JLink.exe：{exe}\n在「烧录程序」里传一次，或设 ZMLM88_JLINK_EXE。",
                            f"JLink.exe not found: {exe}\nUpload it under Tools, or set ZMLM88_JLINK_EXE.")}

    fd = None
    script_path = None
    try:
        fd, script_path = tempfile.mkstemp(prefix="zmlm88_", suffix=".jlink")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fd = None
            fh.write(script_text(firmware))
        script_path = Path(script_path)
        cmd = build_args(exe, firmware, opts, script_path)
        print("[jlink] " + subprocess.list2cmdline(cmd), flush=True)
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                             cwd=str(exe.parent))
        out = (res.stdout or "") + ("\n" + res.stderr if res.stderr else "")
        tail = "\n".join([ln for ln in out.strip().splitlines() if ln.strip()][-25:])
        ok = res.returncode == 0
        msg = M(job,
                f"J-Link 烧录完成：{firmware.name} → {device}（退出码 0）" if ok else
                f"J-Link 退出码 {res.returncode}：{firmware.name} → {device}\n看下面日志最后几行。",
                f"J-Link finished: {firmware.name} -> {device} (exit 0)" if ok else
                f"J-Link exited with {res.returncode}: {firmware.name} -> {device}\nSee the tail below.")
        return {"status": "ok" if ok else "failed",
                "elapsed": round(time.time() - started, 2),
                "message": msg, "tail": tail, "cmd": describe(opts)}
    except subprocess.TimeoutExpired:
        return {"status": "failed", "elapsed": round(time.time() - started, 2), "tail": "",
                "message": M(job, f"J-Link 超过 {timeout} 秒没结束，已放弃等待。",
                            f"J-Link did not finish within {timeout}s - stopped waiting.")}
    except Exception as exc:
        return {"status": "failed", "elapsed": round(time.time() - started, 2), "tail": "",
                "message": M(job, f"起 J-Link 失败：{exc}", f"Could not start J-Link: {exc}")}
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except Exception:
                pass
        if script_path is not None:
            try:
                Path(script_path).unlink()
            except Exception:
                pass
