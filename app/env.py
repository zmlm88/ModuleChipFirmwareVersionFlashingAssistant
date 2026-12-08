# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/env.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
# ---------------------------------------------------------------------------
"""项目根 .env 的极简读取：KEY=VALUE，# 开头是注释，已存在的环境变量不覆盖。

导入本模块就会读一次，所以 app.main / app.flasher / app.serve 谁先被导入都能拿到配置。

环境变量统一用 ZMLM88_ 前缀。
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"

PREFIX = "ZMLM88_"

# ---------------------------------------------------------------- 作者指纹
# 作品标识：随便抄走源码、改掉界面，这串指纹也对不上——它由源码内容本身算出来。
AUTHOR = "zmlm88"
AUTHOR_MAIL = "zmlm88@126.com"
PROJECT = "ModuleChipFirmwareVersionFlashingAssistant"
_SALT = "zmlm88/fwflash/1979-0826"      # 指纹盐，改动它会让所有构建指纹失效
_BUILD_CACHE: str | None = None


def build_id() -> str:
    """本份源码的构建指纹（12 位十六进制）。

    算法：把 app/ 下源码与静态资源按相对路径排序，逐个喂进 sha256，末尾再拌盐。
    改一个字节指纹就变，所以它能当「这份是不是原版」的证据：原版指纹记在
    作者本机的存档里，跟源码哈希一起存证。
    """
    global _BUILD_CACHE
    if _BUILD_CACHE:
        return _BUILD_CACHE
    h = hashlib.sha256()
    h.update(f"{PROJECT}|{_SALT}|".encode())
    targets: list[Path] = []
    for pattern in ("app/*.py", "app/static/*"):
        targets.extend(sorted(ROOT.glob(pattern)))
    for p in targets:
        if not p.is_file():
            continue
        h.update(p.relative_to(ROOT).as_posix().encode())
        h.update(hashlib.sha256(p.read_bytes()).digest())
    _BUILD_CACHE = h.hexdigest()[:12]
    return _BUILD_CACHE


def signature() -> str:
    """作者签章：由「作者 + 盐 + 构建指纹」再哈希一次，写进日志与审计链。"""
    return hashlib.sha256(f"{AUTHOR}|{_SALT}|{build_id()}".encode()).hexdigest()[:16]


def fingerprint() -> str:
    """一行能看懂的来源标记，例如 `zmlm88:9f3a1c0b7d24`。"""
    return f"{AUTHOR}:{build_id()}"


def load_envZMLM88(path: Path = ENV_FILE) -> dict:
    loaded: dict[str, str] = {}
    if not path.is_file():
        return loaded
    for raw in path.read_text("utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if not key:
            continue
        loaded[key] = val
        os.environ.setdefault(key, val)
    return loaded


load_envZMLM88()
