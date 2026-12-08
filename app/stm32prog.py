# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/stm32prog.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
# ---------------------------------------------------------------------------
"""STM32CubeProgrammer（ST 官方）—— 只回答「装在哪」，不负责调用。

注：网页上点「注入」现在走的是 app\\stcubeprog.py（CubeProgrammer 图形界面，只填文件路径），
这个模块留着给 `python -m app.stm32prog --probe / --connect` 体检用，也顺便记着 ST 的安装位置。

为什么单独一个模块：这颗工具是 ST 用 InstallAnywhere 打的安装包，**没有绿色版**，
装到哪由安装程序决定，所以代码不能写死一个绝对路径，得有个统一的「找」的规矩。

查找顺序（先到先得，全部按相对路径优先）：
  1. .env 的 ZMLM88_STM32_CLI —— 写什么用什么（相对值按本目录算，也就是放 start.bat 那一层）
  2. sdk\\stm32cubeprog\\bin\\STM32_Programmer_CLI.exe —— 推荐就装这儿，整包搬机器不用改配置
  3. ST 安装器的默认位置：%ProgramFiles%\\STMicroelectronics\\STM32Cube\\STM32CubeProgrammer\\bin\\（盘符不写死，跟着系统环境变量走）
  4. PATH 里的 STM32_Programmer_CLI.exe（装的时候勾了「加入 PATH」才会有）

装到 sdk\\stm32cubeprog 的办法（二选一，装之前先解掉 sdk 里那个 zip）：
  · 图形界面：双击 SetupSTM32CubeProgrammer_*.exe，安装目录直接填 <项目根>\\sdk\\stm32cubeprog
  · 命令行（要管理员）：SetupSTM32CubeProgrammer_*.exe -i silent -DUSER_INSTALL_DIR="<项目根>\\sdk\\stm32cubeprog"
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

from .env import ROOT

CLI_NAME = "STM32_Programmer_CLI.exe"
DEFAULT_REL = Path("sdk") / "stm32cubeprog" / "bin" / CLI_NAME


def _st_install_dirs() -> list[Path]:
    """ST 安装器的默认落点。盘符不写死，跟着 %ProgramFiles% / %ProgramFiles(x86)% / %LOCALAPPDATA% 走。"""
    sub = Path("STMicroelectronics") / "STM32Cube" / "STM32CubeProgrammer" / "bin"
    roots: list[Path] = []
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        if os.getenv(env):
            roots.append(Path(os.environ[env]) / sub)
    if os.getenv("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "Programs" / sub)
    return roots

# 芯片名写成这些就算 STM32（品类名里带 STM32 / ST 也算）
STM32_WORDS = ("STM32",)

# 只烧 .bin 时没有地址信息，ST 的 CLI 必须补一个起始地址（内部 Flash 默认 0x08000000）
DEFAULT_BIN_ADDR = "0x08000000"

STEPS: list[str] = []


def _abs(value: str) -> Path:
    """相对路径按项目根（放 start.bat 的那一层）解析，绝对路径原样返回。"""
    p = Path(value).expanduser()
    return p if p.is_absolute() else (ROOT / p)


def is_stm32ZMLM88(mcu: str = "", group: str = "") -> bool:
    """这一行是不是 STM32。芯片写着 STM32… 就算；品类名里有 STM32 也算。"""
    key = (mcu or "").strip().upper()
    if any(w in key for w in STM32_WORDS):
        return True
    return "STM32" in (group or "").upper()


def _log(msg: str) -> None:
    STEPS.append(str(msg))


def candidates() -> list[Path]:
    out: list[Path] = []

    def add(p: Path) -> None:
        if p not in out:          # .env 里写的常常就是默认值，别重复找
            out.append(p)

    env = (os.getenv("ZMLM88_STM32_CLI") or "").strip()
    if env:
        add(_abs(env))
    add(ROOT / DEFAULT_REL)
    for d in _st_install_dirs():
        add(d / CLI_NAME)
    for d in (os.getenv("PATH") or "").split(os.pathsep):
        if d and (Path(d) / CLI_NAME).is_file():
            add(Path(d) / CLI_NAME)
    return out


def cli_pathZMLM88() -> Path | None:
    """找到就返回完整路径，找不到返回 None（不抛异常，调用方自己决定是提示还是跳过）。"""
    for p in candidates():
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    return None


def cli_versionZMLM88(timeout: int = 20) -> str:
    """跑一下 --version 取版本号；起不来就返回空字符串。"""
    p = cli_pathZMLM88()
    if p is None:
        return ""
    try:
        r = subprocess.run([str(p), "--version"], capture_output=True, text=True,
                           timeout=timeout, cwd=str(p.parent))
        text = (r.stdout or "") + (r.stderr or "")
        for line in text.splitlines():
            if line.strip().startswith("STM32CubeProgrammer"):
                return line.strip()
    except Exception:
        pass
    return ""


# ------------------------------------------------------------------ 执行

def _decode(raw: bytes | None) -> str:
    """CLI 在中文 Windows 上按 GBK 输出，直接 UTF-8 解会乱码。"""
    if not raw:
        return ""
    for enc in ("utf-8", "gbk", "cp936", "latin-1"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return str(raw)


def _base_addr(job: dict) -> str:
    """.bin 没有地址信息，得给它一个起始地址；.hex/.elf 自带地址，不用补。"""
    v = str(job.get("base_addr") or os.getenv("ZMLM88_STM32_ADDR") or "").strip()
    return v or DEFAULT_BIN_ADDR


def build_argsZMLM88(job: dict, hex_path: Path, mode: str) -> list[str]:
    port = (os.getenv("ZMLM88_STM32_PORT") or "SWD").strip() or "SWD"
    freq = (os.getenv("ZMLM88_STM32_FREQ") or "4000").strip() or "4000"
    args = ["-c", f"port={port} freq={freq}"]
    if mode != "inject":
        # prepare：只连板子、读出芯片信息，一个字节都不写
        args += ["-q"]
        return args
    ext = hex_path.suffix.lower()
    if ext == ".bin":
        args += ["-w", str(hex_path), _base_addr(job)]
    else:
        args += ["-w", str(hex_path)]
    args += ["-v"]
    reset = (os.getenv("ZMLM88_STM32_RESET") or "HWrst").strip()
    if reset.lower() not in ("0", "no", "none", "false"):
        args += ["-rst"]
    return args


def runZMLM88(job: dict, hex_path: Path, mode: str = "inject", timeout: int = 180) -> dict:
    """STM32 这一行：调官方 CLI 连 SWD → 写文件 → 校验 → 复位。

    mode=inject  真的写（-w [-v] [-rst]）
    mode=prepare 只连一下、读芯片信息（-c … -q），不写；用来确认探针、接线、芯片认没认到
    """
    STEPS.clear()
    t0 = time.time()
    try:
        cli = cli_pathZMLM88()
        if cli is None:
            raise RuntimeError(
                "没找到 STM32_Programmer_CLI.exe：把 ST 官方 STM32CubeProgrammer 装到 "
                f"{DEFAULT_REL.as_posix()}（相对项目根），或在 .env 写 ZMLM88_STM32_CLI=完整路径")
        args = build_argsZMLM88(job, Path(hex_path), mode)
        _log(f"{cli.name} {' '.join(args)}")
        r = subprocess.run([str(cli), *args], capture_output=True, timeout=timeout,
                           cwd=str(cli.parent))
        out = _decode(r.stdout) + _decode(r.stderr)
        for line in out.splitlines():
            s = line.rstrip()
            if s:
                STEPS.append(s)
        ok = r.returncode == 0 and "Error" not in out
        if mode != "inject":
            ok = r.returncode == 0
        if ok:
            msg = (f"STM32 已写入并用 SWD 校验通过：{Path(hex_path).name}"
                   if mode == "inject" else
                   f"已连上 STM32（只读取，没写）：{Path(hex_path).name}")
        else:
            msg = f"STM32 编程器返回 {r.returncode}：{_last_error(out)}"
        return {"status": "ok" if ok else "failed", "elapsed": time.time() - t0,
                "message": msg, "tail": "\n".join(STEPS[-60:])}
    except subprocess.TimeoutExpired:
        return {"status": "failed", "elapsed": time.time() - t0,
                "message": f"STM32 编程器 {timeout}s 没结束，已放弃（板子还连着就再点一次）",
                "tail": "\n".join(STEPS[-60:])}
    except Exception as exc:
        where = ""
        import traceback
        frames = traceback.extract_tb(exc.__traceback__)
        if frames:
            f = frames[-1]
            where = f"{Path(f.filename).name}:{f.lineno} {f.name}()"
        if where:
            STEPS.append("出错位置：" + where)
        return {"status": "failed", "elapsed": time.time() - t0,
                "message": f"{type(exc).__name__}: {exc}",
                "tail": "\n".join(STEPS[-60:])}


def _last_error(out: str) -> str:
    """从 CLI 输出里挑最像原因的一行，别把整屏都塞进任务说明。"""
    keys = ("Error", "error", "No ST-LINK", "No device", "Cannot", "Warning", "not ")
    for line in reversed(out.splitlines()):
        s = line.strip()
        if s and any(k in s for k in keys):
            return s[:300]
    tail = [l.strip() for l in out.splitlines() if l.strip()]
    return (tail[-1][:300] if tail else "没有输出")


def _cli() -> int:
    import argparse
    ap = argparse.ArgumentParser(description="STM32CubeProgrammer（ST 官方 CLI）体检")
    ap.add_argument("--probe", action="store_true", help="只找路径 + 版本，不连板子")
    ap.add_argument("--connect", action="store_true", help="连一下 SWD，读出芯片信息（不写）")
    a = ap.parse_args()
    p = cli_pathZMLM88()
    print("CLI：", p or "【没找到】")
    if p is not None:
        print("版本：", cli_versionZMLM88() or "（读不出来）")
    if a.connect and p is not None:
        r = subprocess.run([str(p), "-c", f"port={os.getenv('ZMLM88_STM32_PORT') or 'SWD'}", "-q"],
                           capture_output=True, timeout=120, cwd=str(p.parent))
        print(_decode(r.stdout) + _decode(r.stderr))
        print("退出码：", r.returncode)
    return 0 if p is not None else 2


if __name__ == "__main__":
    raise SystemExit(_cli())