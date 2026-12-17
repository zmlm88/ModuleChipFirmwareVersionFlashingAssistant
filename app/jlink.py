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

    JLink.exe -Device PY32F030x4 -If SWD -Speed auto \\
              -AutoConnect 1 -ExitOnError 1 -CommanderScript <临时 .jlink>

注意：**不传 -USB 和 -NoGui**。手上这份 J-Link Commander（V6.32g，DLL V7.84f）
把这两个当未知参数，直接 "Unknown command line option -USB." 退出（退出码 1），
连连接都走不到。命令行接受的是 -Device / -If / -Speed / -AutoConnect /
-ExitOnError / -CommanderScript 这几个。

临时 .jlink 文件由本模块按固件路径现写，跑完就删，不需要人准备：

    r
    h
    loadfile "D:\\...\\data\\firmware\\xxx.hex"
    r
    g
    q

参数（-Device / -If / -Speed / -AutoConnect / -ExitOnError）不写死在代码里，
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


# --------------------------------------------------------------- 两份缓存探测
# 手上两份 JLink.exe 脾气不一样：装好的 V7.84f 认 -NoGui（能在没插调试器时压住
# 「要不要改用 TCP/IP」那个图形框），22 MB 老包里的 V6.32g 不认，一传就
# "Unknown command line option -NoGui." 直接退出。所以这两个能力都靠实测，不写死。

_NOGUI_OK: dict[str, bool] = {}
# 文件名 → (缓存文件路径, 小写名集合, 小写名 → 设备库里的原拼写)
_DEVICE_NAMES: dict[str, tuple[Path, set[str], dict[str, str]]] = {}
_DEVICE_LIST_TTL = 7 * 24 * 3600          # 设备库缓存一周，J-Link 不常换
_LAST_REFRESH = 0.0                       # 上一次重新导出的时刻（unix 秒）
_REFRESH_MIN_GAP = 600                    # 查不到型号时最多每 10 分钟重导一次


def _run_script(exe, lines, extra_args=(), timeout=30) -> tuple[int, str]:
    """写一个临时 .jlink 跑一遍，回 (退出码, 输出)。探测用，不碰芯片。"""
    exe = Path(exe)
    fd = None
    path = None
    try:
        fd, path = tempfile.mkstemp(prefix="zmlm88_probe_", suffix=".jlink")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fd = None
            fh.write("\n".join(list(lines) + ["q"]) + "\n")
        cmd = [str(exe), *extra_args, "-CommanderScript", str(path)]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                             cwd=str(exe.parent))
        return res.returncode, (res.stdout or "") + ("\n" + res.stderr if res.stderr else "")
    except Exception as exc:
        return 1, f"{exc}"
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except Exception:
                pass
        if path is not None:
            try:
                Path(path).unlink()
            except Exception:
                pass


def nogui_ok(exe) -> bool:
    """这份 Commander 认不认 -NoGui 1。认就加上，没插调试器时不会弹图形选择框。"""
    key = str(Path(exe))
    if key in _NOGUI_OK:
        return _NOGUI_OK[key]
    code, out = _run_script(exe, [], extra_args=("-NoGui", "1", "-ExitOnError", "1"), timeout=20)
    ok = code == 0 and "Unknown command line option" not in out
    _NOGUI_OK[key] = ok
    return ok


def device_names(exe, force: bool = False) -> set[str]:
    """J-Link 自己那份设备库（`ExpDevList` 导出）。不需要连调试器，导出一次缓存一周。

    这是判断「-Device 填的型号 J-Link 到底认不认识」的唯一可靠办法：不认识就没有
    flash 算法，loadfile 到 flash 必然失败，跟命令行写得对不对无关。
    装完 `JLinkDevices`（普冉 PY32 这类不在官方库里的片子）后调 force=True 立刻重导。
    """
    global _LAST_REFRESH
    exe = Path(exe)
    key = str(exe)
    cached = _DEVICE_NAMES.get(key)
    if (not force) and cached and cached[0].is_file() \
            and time.time() - cached[0].stat().st_mtime < _DEVICE_LIST_TTL:
        return cached[1]
    out_path = ROOT / "data" / ".jlink-devices.txt"
    fresh = out_path.is_file() and time.time() - out_path.stat().st_mtime < _DEVICE_LIST_TTL
    if force or not fresh:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        args = ["-ExitOnError", "1"]
        if nogui_ok(exe):
            args = ["-NoGui", "1"] + args
        code, _ = _run_script(exe, [f'ExpDevList "{out_path}"'], extra_args=tuple(args))
        _LAST_REFRESH = time.time()
        if code != 0 or not out_path.is_file():
            return set()
    names: set[str] = set()
    canon: dict[str, str] = {}
    try:
        for line in out_path.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = [p.strip().strip('"') for p in line.split(",")]
            if len(parts) >= 2:
                names.add(parts[1].lower())
                canon.setdefault(parts[1].lower(), parts[1])
    except Exception:
        return set()
    _DEVICE_NAMES[key] = (out_path, names, canon)
    return names


def device_known(exe, device) -> bool | None:
    """-Device 在 J-Link 设备库里吗：True 认识 / False 不认识 / None 清单拿不到（别拦）。"""
    device = str(device or "").strip()
    if not device:
        return None
    names = device_names(exe)
    if not names:
        return None
    if _lookup_device(names, device):
        return True
    # 刚装了 JLinkDevices 支持包的情况：重导一次再看，别让人以为白装
    if time.time() - _LAST_REFRESH > _REFRESH_MIN_GAP:
        names = device_names(exe, force=True)
        if names and _lookup_device(names, device):
            return True
    return False


def _lookup_device(names: set[str], device: str) -> bool:
    low = str(device).strip().lower()
    if not low:
        return False
    if low in names:
        return True
    # "(allow opt. bytes)" 这类后缀的条目也算认识同一个片子
    return any(n.split(" (")[0] == low for n in names)


def canonical_device(exe, device) -> str:
    """把型号换成设备库里的原拼写（PY32F030x4 → PY32F030X4），免得大小写踩坑。"""
    device = str(device or "").strip()
    if not device:
        return ""
    cached = _DEVICE_NAMES.get(str(Path(exe)))
    if not cached:
        return device
    return cached[2].get(device.lower(), device)


def device_list(exe, prefix: str = "", limit: int = 80) -> list[str]:
    """设备库里的型号清单（原拼写），网页「芯片」格的下拉当候选用。

    上万条全塞给前端不现实，只按前缀捞：填 PY32F030x4 就给它 PY32 家族的几个片子。
    同一个型号可能带 "(allow opt. bytes)" 之类后缀，去重后只留第一次出现的拼写。
    """
    names = device_names(exe)
    if not names:
        return []
    cached = _DEVICE_NAMES.get(str(Path(exe)))
    canon = cached[2] if cached else {}
    low = str(prefix or "").strip().lower()
    out: list[str] = []
    seen: set[str] = set()
    for key in sorted(names):
        base = key.split(" (")[0]
        if low and not base.startswith(low):
            continue
        if base in seen:
            continue
        seen.add(base)
        out.append(canon.get(key, key))
        if limit and len(out) >= max(1, int(limit)):
            break
    return out


def build_args(exe, firmware, opts: dict, script_path: Path) -> list[str]:
    """拼命令行。空值的开关就不传，别把 -Device "" 喂给 J-Link。"""
    opts = opts or {}
    args = [str(exe)]
    device = str(opts.get("device") or "").strip()
    if device:
        # 用设备库里的原拼写：PY32F030x4 → PY32F030X4，省得大小写不合 J-Link 的胃口
        args += ["-Device", canonical_device(exe, device)]
    # opts 里的 usb / nogui 是老版本留下的键，这里不用：-USB 和 -NoGui 这份 Commander 不认。
    iface = str(opts.get("interface") or "").strip()
    if iface:
        args += ["-If", iface]
    speed = str(opts.get("speed") or "").strip()
    if speed:
        args += ["-Speed", speed]
    if str(opts.get("autoconnect", 1)) not in ("0", "", "false", "False"):
        args += ["-AutoConnect", "1"]
    # -NoGui 视 exe 而定：新 Commander 认（还能压住无调试器时那个「改用 TCP/IP」选择框），
    # 老 V6.32g 不认，塞进去反而整条命令报未知参数退出。
    if str(opts.get("nogui", 1)) not in ("0", "", "false", "False") and nogui_ok(exe):
        args += ["-NoGui", "1"]
    if str(opts.get("exitonerror", 1)) not in ("0", "", "false", "False"):
        args += ["-ExitOnError", "1"]
    args += ["-CommanderScript", str(script_path)]
    return args


def describe(opts: dict, firmware="") -> str:
    """给人看的一行命令（网页上预览用，不带临时脚本名）。

    型号照设备库的原拼写显示（PY32F030x4 → PY32F030X4），跟真下发的命令行一致，
    免得预览和实际不一致让人以为填错了。
    """
    o = opts or {}
    dev = str(o.get("device") or "").strip()
    if dev:
        dev = canonical_device(exe_path(), dev)
    bits = [f"-Device {dev or '?'}"]
    if o.get("interface"):
        bits.append(f"-If {o['interface']}")
    if o.get("speed"):
        bits.append(f"-Speed {o['speed']}")
    for key, flag in (("autoconnect", "-AutoConnect"), ("exitonerror", "-ExitOnError")):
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
    if device_known(exe, device) is False:
        # 设备库里没有这个型号 → 选不到 flash 算法，连上去也写不进 flash。
        # 这种错早说比让 J-Link 跑一趟再吐一行天书强。
        return {"status": "failed", "elapsed": 0.0, "tail": "",
                "message": M(job,
                            f"J-Link 的设备库里没有「{device}」：命令行烧不了这一片。\n"
                            f"J-Link 认不出型号就选不到 flash 算法，loadfile 到 flash 一定失败。"
                            f"（Keil 能烧是它用芯片厂 pack 里的 FLM 算法，J-Link 只当探针。）\n"
                            f"两条路：换用认这个片子的工具；或用 SEGGER DSK 给 J-Link 补一份设备描述。",
                            f"J-Link does not know \"{device}\", so this chip cannot be flashed from the "
                            f"command line: without a known device there is no flash algorithm and "
                            f"loadfile into flash always fails. (Keil works because it uses the vendor "
                            f"pack's FLM algorithm and J-Link only acts as the probe.)\n"
                            f"Either use a tool that knows the part, or add a device entry via SEGGER DSK.")}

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
